"""Index public EMBER tables whose headers satisfy the RAVE table contract."""

import csv
import datetime
import io

import dandi_cache_utils as dandi_cache

INDEX_OUTPUT = "rave_compatible_tables.jsonl"
INDEX_FORMAT = "ember-rave-compatible-tables"
SCHEMA_VERSION = 1
VALIDATOR_VERSION = 1
MAX_TABLE_BYTES = 20 * 1024 * 1024
REQUIRED_COLUMNS = ("Electrode", "MNI152_x", "MNI152_y", "MNI152_z", "Label")
TABLE_EXTENSIONS = (".csv", ".tsv")
WORKERS = 16


def is_table_path(path: str, /) -> bool:
    """Whether an archive path has one of the table extensions in the contract."""
    return path.lower().endswith(TABLE_EXTENSIONS)


def header_assessment(body: bytes, /) -> dict:
    """Assess the versioned RAVE header contract for one immutable blob."""
    checked_at = datetime.datetime.now(tz=datetime.UTC).date().isoformat()
    common = {"validatorVersion": VALIDATOR_VERSION, "checkedAt": checked_at}
    if len(body) > MAX_TABLE_BYTES:
        return {**common, "compatible": False, "reason": "too_large", "columns": []}

    text = body.decode("utf-8-sig", errors="replace")

    header_end = min((position for position in (text.find("\r"), text.find("\n")) if position >= 0), default=-1)
    first_line = text if header_end < 0 else text[:header_end]
    delimiter = "," if "\t" not in first_line and "," in first_line else "\t"
    try:
        rows = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
        columns = next((row for row in rows if any(field.strip() for field in row)), [])
    except csv.Error:
        return {**common, "compatible": False, "reason": "invalid_header", "columns": []}

    duplicates = sorted({column for column in columns if columns.count(column) > 1})
    if duplicates:
        return {
            **common,
            "compatible": False,
            "reason": "duplicate_columns",
            "columns": columns,
        }

    missing = [column for column in REQUIRED_COLUMNS if column not in columns]
    if missing:
        return {
            **common,
            "compatible": False,
            "reason": "missing_required_columns",
            "columns": columns,
        }
    return {**common, "compatible": True, "reason": None, "columns": columns}


def table_from_asset(asset: object, /) -> dict | None:
    """Read the stable browser-index fields from one public manifest asset."""
    if not isinstance(asset, dict):
        return None
    path = asset.get("path")
    size = asset.get("contentSize")
    urls = asset.get("contentUrl")
    if not isinstance(path, str) or not is_table_path(path):
        return None
    if isinstance(size, bool) or not isinstance(size, int) or size < 0 or size > MAX_TABLE_BYTES:
        return None
    if not isinstance(urls, list) or len(urls) < 2 or not all(isinstance(url, str) for url in urls):
        return None
    if "/blobs/" not in urls[1]:
        return None
    content_id = dandi_cache.s3.content_id_from_content_urls(urls)
    return {"contentId": content_id, "path": path, "size": size}


def public_dandisets() -> dict[str, str]:
    """The anonymous API's authoritative public Dandiset identifiers and draft titles."""
    client = dandi_cache.api.client()
    dandisets = list(client.get_dandisets(embargoed=False, empty=True))
    if not dandisets:
        raise RuntimeError("The public EMBER API returned no Dandisets; refusing to publish an empty index.")
    return {dandiset.identifier: dandiset.draft_version.name for dandiset in dandisets}


def current_tables(*, s3_client, names: dict[str, str]) -> dict[str, dict]:
    """Read the public draft manifests that are anonymously accessible."""

    def read_one(dandiset_id: str, /) -> tuple[str, list[dict]]:
        assets = dandi_cache.s3.dandiset_assets(s3_client, dandiset_id, version="draft")
        if assets is None:
            dandi_cache.logger.warning(
                "Draft manifest for Dandiset %s is unreadable; skipping it this run.", dandiset_id
            )
            return dandiset_id, []
        tables = [table for asset in assets if (table := table_from_asset(asset)) is not None]
        unique = {(table["contentId"], table["path"]): table for table in tables}
        return dandiset_id, sorted(unique.values(), key=lambda table: table["path"])

    records = dandi_cache.s3.concurrent_map(read_one, sorted(names), max_workers=WORKERS)
    return {
        dandiset_id: {"name": names[dandiset_id], "version": "draft", "tables": tables}
        for dandiset_id, tables in records
    }


def build_index(*, dandisets: dict[str, dict], assessments: dict[str, dict]) -> dict[str, dict]:
    """Build the compact current-state index consumed by the browser."""
    generated_at = datetime.datetime.now(tz=datetime.UTC).isoformat().replace("+00:00", "Z")
    index = {
        "$meta": {
            "format": INDEX_FORMAT,
            "schemaVersion": SCHEMA_VERSION,
            "validatorVersion": VALIDATOR_VERSION,
            "generatedAt": generated_at,
            "requiredColumns": list(REQUIRED_COLUMNS),
            "maxTableBytes": MAX_TABLE_BYTES,
        }
    }
    for dandiset_id in sorted(dandisets):
        dandiset = dandisets[dandiset_id]
        compatible = [
            table
            for table in dandiset["tables"]
            if assessments.get(table["contentId"], {}).get("compatible") is True
            and assessments[table["contentId"]].get("validatorVersion") == VALIDATOR_VERSION
        ]
        if compatible:
            index[dandiset_id] = {**dandiset, "tables": compatible}
    return index


def main() -> None:
    dataset, arguments = dandi_cache.open_dataset()
    s3_client = dandi_cache.s3.anonymous_client(max_pool_connections=WORKERS)
    dandisets = current_tables(s3_client=s3_client, names=public_dandisets())
    candidates = sorted({table["contentId"] for dandiset in dandisets.values() for table in dandiset["tables"]})

    recorded = {
        content_id: assessment
        for content_id, assessment in dataset.read_output_lookup().items()
        if isinstance(assessment, dict) and assessment.get("validatorVersion") == VALIDATOR_VERSION
    }

    def assess(content_id: str, item) -> dict:
        item.stage = "downloading the table"
        body = dandi_cache.s3.get_object_bytes(s3_client, dandi_cache.s3.blob_key(content_id))
        if body is None:
            raise FileNotFoundError(f"The EMBER blob for content ID {content_id} was not readable.")
        item.stage = "checking the header"
        return header_assessment(body)

    assessments, _ = dandi_cache.run_incremental_update(
        dataset,
        candidates=candidates,
        process=assess,
        limit=dataset.limit(arguments.limit),
        recorded=recorded,
        on_failure=dandi_cache.SKIP,
        stages={
            "downloading the table": "table_download_errors.txt",
            "checking the header": "table_header_errors.txt",
        },
        checkpoint_every=20,
        workers=WORKERS,
    )
    dataset.write_output_lookup(build_index(dandisets=dandisets, assessments=assessments), INDEX_OUTPUT)


if __name__ == "__main__":
    main()

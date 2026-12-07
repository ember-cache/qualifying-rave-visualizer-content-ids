# EMBER Cache: `qualifying-rave-visualizer-content-ids`

This cache identifies public EMBER `.csv` and `.tsv` electrode tables whose headers are compatible with the RAVE MNI152 viewer.
It refreshes every six hours and publishes a compact current-state index for the [EMBER RAVE Visualizer](https://github.com/brain-bbqs/ember-rave-visualizer).

## Compatibility contract

Contract version 1 accepts a public draft asset when all of these conditions hold:

- Its path ends in `.csv` or `.tsv`, case-insensitively.
- Its manifest declares a nonnegative size no greater than 20 MiB.
- Its bytes decode as UTF-8, with an optional leading byte-order mark.
- Its header uses the same tab-first, comma-fallback delimiter detection as the visualizer.
- Its header has no duplicate column names.
- Its header contains the exact column names `Electrode`, `MNI152_x`, `MNI152_y`, `MNI152_z`, and `Label`, in any order and with any additional columns allowed.

This is intentionally a header compatibility assessment.
The visualizer may apply more complete row validation when a selected table is opened.
`validatorVersion` is incremented whenever these rules change, causing content to be reassessed.

## Outputs

`rave_table_compatibility.jsonl` is the incremental assessment store keyed by immutable EMBER content ID.
It records compatible and incompatible results so invalid content is not downloaded on every update.

`rave_compatible_tables.jsonl` is rebuilt from the current public draft manifests after every update.
It contains a `$meta` record followed by one record per Dandiset that currently holds at least one compatible table:

```json
{"$meta":{"format":"ember-rave-compatible-tables","schemaVersion":1,"validatorVersion":1,"generatedAt":"2026-12-06T12:00:00Z","requiredColumns":["Electrode","MNI152_x","MNI152_y","MNI152_z","Label"],"maxTableBytes":20971520}}
{"000001":{"name":"Example","version":"draft","tables":[{"contentId":"01234567-89ab-cdef-0123-456789abcdef","path":"sub-01/ieeg/sub-01_electrodes.tsv","size":1234}]}}
```

Unknown content is omitted until it has been assessed.
Removed or renamed draft paths disappear on the next successful update, while compatibility assessments remain reusable by content ID.
The anonymous EMBER API defines the public Dandiset set, so embargoed metadata is never published.

## Read the browser index

For ordinary consumers, download the compacted gzip-compressed JSON Lines artifact from the `dist` branch:

```text
https://raw.githubusercontent.com/ember-cache/qualifying-rave-visualizer-content-ids/refs/heads/dist/derivatives/rave_compatible_tables.jsonl.gz
```

For repeated Python use:

```python
import gzip
import json
import urllib.request

url = "https://raw.githubusercontent.com/ember-cache/qualifying-rave-visualizer-content-ids/refs/heads/dist/derivatives/rave_compatible_tables.jsonl.gz"
with urllib.request.urlopen(url) as response:
    records = [json.loads(line) for line in gzip.decompress(response.read()).decode().splitlines() if line]
```

The `derivatives` branch retains the append-efficient Zarr stores and full run provenance.
The `dist` branch is the lightweight publication intended for applications.

# syntax=docker/dockerfile:1

# The pinned runtime environment for this cache.
#
# Everything shared comes from the base image: Debian, git-annex, the virtual environment, the
# `dandi_cache_utils` library that `code/update.py` imports, and the vendored `update_pipeline.sh`
# that CI extracts and runs on the runner. A cache's Dockerfile is therefore only the dependencies
# that are genuinely its own.
#
# The loose dependencies in `envs/pyproject.toml` are resolved fresh at build time and the resulting
# image (by digest) is the lock, so there is no lockfile in the repository to hold in sync. uv is
# intentionally not used inside the image; it stays an outside-the-container convenience for running
# locally while debugging.
#
# The image holds only the environment, not this cache's code. The code is mounted at run time, so
# a single image serves any revision of it.
#
FROM ghcr.io/dandi-cache/dandi-cache-utils:latest

# The source label associates the image on the GitHub Container Registry with this repository.
LABEL org.opencontainers.image.source="https://github.com/ember-cache/qualifying-rave-visualizer-content-ids"
LABEL org.opencontainers.image.description="The runtime environment for the EMBER RAVE-compatible table index."

# This cache's own processing dependencies, installed whether or not it has any. A cache that
# declares none resolves to an empty install, so keeping these lines costs one no-op layer, and
# nothing here has to be decided per cache.
#
# They used to be conditional -- "delete these two lines if this cache has no dependencies beyond
# the base image" -- which made the image's contents a judgement that had to stay in agreement with
# `envs/pyproject.toml`. It stopped agreeing exactly once: a cache kept the declaration, lost the
# install, and its `import` failed at the next scheduled update rather than at build time. An
# unconditional step cannot drift.
#
# pip cannot read [project.dependencies] without building the project, so install the (virtual)
# project from a throwaway build directory.
COPY envs/pyproject.toml /tmp/build/pyproject.toml
RUN pip install /tmp/build \
    && rm -rf /tmp/build

CMD ["python", "--version"]

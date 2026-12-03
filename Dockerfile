# Copyright 2025 Wei-Jia Huang
# SPDX-License-Identifier: MIT

# =================================================================
# Planner Stage: Prepare Rust dependency cache for cargo-chef
# =================================================================
FROM python:3.12-slim AS planner
WORKDIR /app

# Install rustup, cargo-chef, and required certificates
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl ca-certificates build-essential\
    && curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y
ENV PATH="/root/.cargo/bin:${PATH}"
RUN cargo install cargo-chef

COPY . .
WORKDIR /app/rust
RUN cargo chef prepare --recipe-path /app/recipe.json

# =================================================================
# Builder Stage: Build the Python wheel
# =================================================================
FROM python:3.12-slim AS builder
WORKDIR /app

# Install build dependencies, C headers, and Rust toolchain
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential git cmake libgmp-dev libmpfr-dev zlib1g-dev curl ca-certificates \
    pkg-config libssl-dev patchelf \
    && rm -rf /var/lib/apt/lists/* \
    && curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y
ENV PATH="/root/.cargo/bin:${PATH}"
RUN cargo install cargo-chef

# Utilize Docker layer caching to build Rust dependencies
COPY --from=planner /app/recipe.json /app/recipe.json

WORKDIR /app/rust
RUN cargo chef cook --release --recipe-path /app/recipe.json

WORKDIR /app
# The source build provisions independently versioned, checksum-pinned solvers.
# No nested source checkout or Git submodule initialization is required.
COPY . .

ARG SETUPTOOLS_SCM_PRETEND_VERSION
ENV SETUPTOOLS_SCM_PRETEND_VERSION=${SETUPTOOLS_SCM_PRETEND_VERSION}

# Build the Release wheel for the project (excluding dev dependencies)
RUN pip install --no-cache-dir maturin && \
    maturin build --release --out /wheels

# =================================================================
# Tester Stage: Production runtime and installed package smoke
# =================================================================
FROM python:3.12-slim AS tester
WORKDIR /app

# Install ONLY the required runtime system libraries
RUN apt-get update && apt-get install -y --no-install-recommends \
    zlib1g libssl3 ca-certificates \
    libgmp10 libmpfr6 libgmpxx4ldbl \
    && rm -rf /var/lib/apt/lists/*
    
ARG SETUPTOOLS_SCM_PRETEND_VERSION
ENV SETUPTOOLS_SCM_PRETEND_VERSION=${SETUPTOOLS_SCM_PRETEND_VERSION}

# Install the package (without development dependencies)
COPY --from=builder /wheels /wheels
RUN set -eu; \
    set -- /wheels/quprs-*.whl; \
    test "$#" -eq 1; \
    pip install --no-cache-dir "$1"; \
    rm -rf /wheels

# Use the existing installed archive smoke in the actual runtime environment.
# No development extras, source checkout, or test scripts remain in the image.
RUN --mount=type=bind,source=scripts/release_artifact_smoke.py,target=/tmp/quprs-smoke.py \
    --mount=type=bind,source=src/QuPRS/_version.py,target=/tmp/quprs-version.py \
    PYTHONDONTWRITEBYTECODE=1 python /tmp/quprs-smoke.py \
    --expected-version "$(python -c 'import runpy; print(runpy.run_path("/tmp/quprs-version.py")["__version__"])')"

# =================================================================
# Final Stage: Reuse the tested runtime, without a second installation
# =================================================================
FROM tester AS final

# Copy documentation and license files
COPY README.md LICENSE.md NOTICE.md /app/

# Set license information as a container label
LABEL org.opencontainers.image.licenses="MIT"

# Set the default command to run when the container starts
CMD ["/bin/bash"]
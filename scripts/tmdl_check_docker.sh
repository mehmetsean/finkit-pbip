#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
docker run --rm -v "$PWD":/src:ro mcr.microsoft.com/dotnet/sdk@sha256:1b955f179b02df4f0eb5fadedaa898cbe44d620a64aab52eec72c8e91d1355b5 \
  bash -c 'mkdir /w && cp -r /src/tools /src/model /src/scripts /w/ && cd /w && bash scripts/tmdl_check.sh'

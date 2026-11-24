#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
docker run --rm -v "$PWD":/src:ro mcr.microsoft.com/dotnet/sdk:8.0 \
  bash -c 'mkdir /w && cp -r /src/tools /src/model /src/scripts /w/ && cd /w && bash scripts/tmdl_check.sh'

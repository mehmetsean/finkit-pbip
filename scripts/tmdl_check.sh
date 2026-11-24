#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
model=model/FinKit.SemanticModel/definition
out=$(mktemp -d)
dotnet build tools/tmdlcheck -v q -o "$out/bin" > /dev/null
dotnet "$out/bin/tmdlcheck.dll" "$model" "$out/roundtrip"
diff -r "$model" "$out/roundtrip"
echo "tmdl: PASS"

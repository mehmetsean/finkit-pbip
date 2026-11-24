#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
model=model/FinKit.SemanticModel/definition
out=$(mktemp -d)
trap 'rm -r "$out"' EXIT
dotnet restore tools/tmdlcheck --locked-mode -v q > /dev/null
dotnet build tools/tmdlcheck --no-restore -v q -o "$out/bin" > /dev/null
dotnet "$out/bin/tmdlcheck.dll" "$model" "$out/roundtrip"
diff -r "$model" "$out/roundtrip"


bad="$out/bad"
mkdir "$bad"
cp -r "$model"/. "$bad"/
sed 's/dataType: int64/dataType int64 ???/' "$model/tables/FactGL.tmdl" > "$bad/tables/FactGL.tmdl"
if cmp -s "$model/tables/FactGL.tmdl" "$bad/tables/FactGL.tmdl"; then
  echo "tmdl: the broken copy was not changed"
  exit 1
fi
if dotnet "$out/bin/tmdlcheck.dll" "$bad" > /dev/null 2> "$out/bad.err"; then
  echo "tmdl: a broken line was accepted"
  exit 1
fi
if ! grep -q "tmdlcheck failed: .*TMDL Format Error" "$out/bad.err"; then
  echo "tmdl: the broken line failed for another reason"
  cat "$out/bad.err"
  exit 1
fi
drift="$out/drift"
mkdir "$drift"
cp -r "$model"/. "$drift"/
printf '\n' >> "$drift/tables/FactGL.tmdl"
if diff -r "$drift" "$out/roundtrip" > /dev/null; then
  echo "tmdl: formatting drift was accepted"
  exit 1
fi
echo "tmdl: negative cases PASS"
echo "tmdl: PASS"

# Spike: does the official TMDL serializer run on Linux

Question: can the Microsoft TMDL serializer restore and run on a Linux machine without Windows?

Result: yes, go.

What was run:
- Image mcr.microsoft.com/dotnet/sdk:8.0 (SDK 8.0.428), Linux aarch64, started with Docker on a Mac.
- NuGet package Microsoft.AnalysisServices.NetCore.retail.amd64 19.84.1 (a stable version, not a preview).
- tools/tmdlcheck calls `TmdlSerializer.DeserializeDatabaseFromFolder` and `SerializeDatabaseToFolder`.

Findings:
- The package restores and the program runs.
- A broken line in a table file fails with a `TmdlFormatException` and a non-zero exit code. Check: change `dataType: int64` to `dataType int64 ???` in model/FinKit.SemanticModel/definition/tables/FactGL.tmdl and run the script.
- The serializer rewrites property order and line endings. The committed model is stored in that written form, so the round trip diff is empty and formatting drift fails.

Not tested: Linux x64, which is what GitHub-hosted Linux runners use. The package is named amd64 and holds managed code, so it is expected to work. The first CI run on a public repo is the check.

# Spike: does the official TMDL serializer run on Linux

Question: can the Microsoft TMDL serializer restore and run on a Linux machine without Windows?

Result: yes, go.

What was run:
- Image mcr.microsoft.com/dotnet/sdk:8.0 (SDK 8.0.428), Linux aarch64, started with Docker on a Mac.
- NuGet package Microsoft.AnalysisServices.NetCore.retail.amd64 19.84.1 (a stable version, not a preview).
- tools/tmdlcheck calls `TmdlSerializer.DeserializeDatabaseFromFolder` and `SerializeDatabaseToFolder`.

Findings:
- The package restores and the program runs.
- A broken line in a table file fails with a `TmdlFormatException` and a non-zero exit code. The negative case in scripts/tmdl_check.sh covers it.
- The serializer rewrites property order and blank lines. The committed model is stored in that written form, so the round trip diff is empty. scripts/tmdl_check.sh also runs two negative cases (a broken line and a drifted file) and fails if either one passes.

Not tested: Linux x64. The run was on Linux aarch64 only.

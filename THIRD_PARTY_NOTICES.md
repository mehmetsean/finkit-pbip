# Third-party notices

All rights reserved applies to the code and files of this repo. Third-party parts keep their own licenses.

- Microsoft.AnalysisServices.NetCore.retail.amd64 (NuGet, version 19.84.1): used by tools/tmdlcheck. It is downloaded at check time and is not stored in this repo. The package has no license file inside it. Its nuspec names a license URL (https://go.microsoft.com/fwlink/?linkid=852989). Check: `unzip -p <package>.nupkg '*.nuspec' | grep -i licenseUrl`.
- .NET SDK container image mcr.microsoft.com/dotnet/sdk:8.0: used to run the check, not redistributed.
- Development tools (pytest, pytest-cov, hypothesis, ruff, mypy): installed from PyPI, not redistributed.

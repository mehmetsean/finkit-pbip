# Third-party notices

All rights reserved applies to the code and files of this repo. Third-party parts keep their own licenses.

- Microsoft.AnalysisServices.NetCore.retail.amd64 (NuGet, version 19.84.1): used by tools/tmdlcheck. It is downloaded at check time and is not stored in this repo. The package has no license file inside it. Its nuspec names a license URL (https://go.microsoft.com/fwlink/?linkid=852989). Redistribution terms were not checked, because the package is not redistributed here. Check: run `dotnet restore tools/tmdlcheck`, then `unzip -p ~/.nuget/packages/microsoft.analysisservices.netcore.retail.amd64/19.84.1/*.nupkg '*.nuspec' | grep -i licenseUrl`.
- .NET SDK container image mcr.microsoft.com/dotnet/sdk:8.0: used to run the check, not redistributed.
- .NET SDK 8 license: see https://dotnet.microsoft.com/. The SDK is installed by the user or comes with the container image.
- Development tools (pytest, pytest-cov, hypothesis, ruff, mypy): installed from PyPI, not redistributed.

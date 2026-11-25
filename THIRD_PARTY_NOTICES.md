# Third-party notices

All rights reserved applies to the code and files of this repo. Third-party parts keep their own licenses.

- Microsoft.AnalysisServices.NetCore.retail.amd64 (NuGet, version 19.84.1): used by tools/tmdlcheck. It is downloaded at check time and is not stored in this repo. The package has no license file inside it. Its nuspec names a license URL (https://go.microsoft.com/fwlink/?linkid=852989). Redistribution terms were not checked, because the package is not redistributed here. Check: run `dotnet restore tools/tmdlcheck`, then `unzip -p ~/.nuget/packages/microsoft.analysisservices.netcore.retail.amd64/19.84.1/*.nupkg '*.nuspec' | grep -i licenseUrl`.
- .NET SDK container image mcr.microsoft.com/dotnet/sdk:8.0: used to run the check, not redistributed.
- .NET SDK 8 license: see https://dotnet.microsoft.com/. The SDK is installed by the user or comes with the container image.
- duckdb 2.0.1 (PyPI, runtime dependency, installed from PyPI and not redistributed; its license classifier is MIT): runs the SQL reference in src/finkit/sqlref.py. License check: `python -c "from importlib.metadata import metadata; print([c for c in metadata('duckdb').get_all('Classifier') if c.startswith('License')])"` prints the classifier `License :: OSI Approved :: MIT License`.
- Development tools (pytest, pytest-cov, hypothesis, ruff, mypy): installed from PyPI, not redistributed.
- synthbiz v0.3.0 (development only, not redistributed): its sample generator makes the test data. All rights reserved by its author; its package metadata says LicenseRef-Proprietary. It is pinned in pyproject.toml to commit 5ce1ee1e0b555e52c168f271303bb99308a3eaa7. Checks: `gh release view v0.3.0 --repo mehmetsean/synthbiz` shows the tag, `gh api repos/mehmetsean/synthbiz/git/ref/tags/v0.3.0 -q .object.sha` prints the pinned commit, and `python -c "from importlib.metadata import metadata; print(metadata('synthbiz')['License-Expression'])"` prints the license field.

# finkit-pbip

A finance semantic model written as TMDL text, with a Python reference and checks. Status: version 0.0.1, a scaffold. The spec is in docs/spec.md. Most of it is planned and not built.

## What is built

- `finkit check <model folder>`: file rules for a model folder (UTF-8 without BOM, no PBIX or PBIT files, required files present, no symbolic links, .tmdl files up to 5 MB, and a clear line for every file or folder it cannot read).
- A one-table model in `model/FinKit.SemanticModel` (TMDL).
- `scripts/tmdl_check.sh`: a small .NET program reads the model with the Microsoft TMDL serializer, writes it back and compares the two folders, so a syntax error or formatting drift fails. The script also runs a broken line and a drifted file and fails if either passes.

## Check the results yourself

    python3 -m venv .venv && . .venv/bin/activate
    pip install -e ".[dev]"
    ruff check . && ruff format --check . && mypy --strict src && pytest
    finkit check model/FinKit.SemanticModel

The TMDL round trip needs the .NET 8 SDK. With Docker running, this runs it on Linux (the image is mcr.microsoft.com/dotnet/sdk:8.0):

    bash scripts/tmdl_check_docker.sh

The image is pinned by digest. The NuGet restore uses the lock file (`--locked-mode`). It prints `tmdl: PASS`. On a machine with .NET 8, run `bash scripts/tmdl_check.sh`. docs/spike.md has the result of the first run, including what was and was not tested.

## Checks run locally

ruff, mypy --strict, pytest with the coverage gate, `finkit check` and the TMDL round trip in Docker. The tmdl job in the workflow is skipped for a private repo, so the Docker run above is the check.

## Limits

- The model has one table and one measure. No DAX has been run on a real engine.
- The TMDL check ran on Linux aarch64 in Docker. It has not been run on Linux x64.
- Power BI Desktop was not used.

Decision support only. Not legal, tax, accounting or assurance advice. No guarantee of compliance. Synthetic data only.

## License

All rights reserved. You may view the code and run it to evaluate it. Commercial use needs a paid license from Mehmet Tuzunkan: https://www.linkedin.com/in/mstuzunkan

Third-party parts keep their own licenses, see THIRD_PARTY_NOTICES.md. Outside code contributions are not accepted. Bug reports by issue are fine.

# Contributing

This is a personal portfolio project. Outside code contributions are not accepted, but issues are welcome: a bug, a wrong number in the docs, or a check that passes when it should fail. For a security problem, see SECURITY.md.

## Run the checks

    python3 -m venv .venv && . .venv/bin/activate
    pip install -e ".[dev]"
    ruff check . && ruff format --check . && mypy --strict src && pytest
    finkit check model/FinKit.SemanticModel --contract contract

The TMDL round trip needs Docker: `bash scripts/tmdl_check_docker.sh`. The full list of checks is in the README table "How to check each claim". The data must stay synthetic.

## Branches and pull requests

- Work on a branch, never on `main`.
- Open a pull request into `main`. CI runs ruff, mypy, pytest with the coverage gate, `finkit site`, `finkit check` with the contract, and the TMDL round trip.
- Merge only when CI is green. A changed DAX expression or model line needs the contract updated in the same pull request.

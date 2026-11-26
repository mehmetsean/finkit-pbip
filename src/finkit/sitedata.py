"""Site data."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from finkit.jsonread import parse_json
from finkit.readfile import cut
from finkit.tmdlread import Model, read_model

SEEDS = (42, 101, 102)
DEFAULT_SEED = 42

FILE_NAMES = (
    "statements.csv",
    "cash_flow.csv",
    "aging_ar.csv",
    "aging_ap.csv",
    "budget_vs_actual.csv",
    "identities.csv",
    "as_of.csv",
)

MAX_BYTES = 5_000_000


@dataclass(frozen=True)
class Grid:
    header: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]


@dataclass(frozen=True)
class SiteData:
    seed: int
    months: int
    files: dict[str, Grid]
    model: Model
    mutations: dict[str, Any]


def repo_root() -> Path:
    root = Path(__file__).resolve().parents[2]
    if not (root / "pyproject.toml").is_file() or not (root / "model").is_dir():
        raise ValueError("the site needs a checkout of the repo (model/ is missing)")
    return root


def read_json(path: Path) -> Any:
    name = path.name
    try:
        raw = path.read_bytes()
        if len(raw) > MAX_BYTES:
            raise ValueError(f"{name}: file is larger than {MAX_BYTES} bytes")
        return parse_json(raw.decode("utf-8"), name)
    except UnicodeDecodeError:
        raise ValueError(f"{name}: not valid UTF-8") from None
    except OSError as e:
        raise ValueError(f"{name}: could not read the file ({e.strerror})") from None


def _text_list(value: Any, name: str, what: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
        raise ValueError(f"{name}: {what} must be a list of text")
    return tuple(value)


def _grid(value: Any, name: str, file: str) -> Grid:
    if not isinstance(value, dict):
        raise ValueError(f"{name}: {file} must be an object")
    header = _text_list(value.get("header"), name, f"{file} header")
    rows_raw = value.get("rows")
    if not isinstance(rows_raw, list):
        raise ValueError(f"{name}: {file} rows must be a list")
    rows = []
    for row in rows_raw:
        cells = _text_list(row, name, f"{file} row")
        if len(cells) != len(header):
            raise ValueError(f"{name}: {file} has a row with the wrong width")
        rows.append(cells)
    return Grid(header, tuple(rows))


def load_golden(path: Path) -> tuple[int, int, dict[str, Grid]]:
    data = read_json(path)
    name = path.name
    if not isinstance(data, dict):
        raise ValueError(f"{name}: top level must be an object")
    seed, months = data.get("seed"), data.get("months")
    if not isinstance(seed, int) or not isinstance(months, int):
        raise ValueError(f"{name}: seed and months must be numbers")
    files = data.get("files")
    if not isinstance(files, dict):
        raise ValueError(f"{name}: files must be an object")
    out: dict[str, Grid] = {}
    for file in FILE_NAMES:
        if file not in files:
            raise ValueError(f"{name}: missing file {file}")
        out[file] = _grid(files[file], name, file)
    return seed, months, out


def load_mutations(path: Path) -> dict[str, Any]:
    data = read_json(path)
    name = path.name
    if not isinstance(data, dict) or not isinstance(data.get("classes"), dict):
        raise ValueError(f"{name}: classes must be an object")
    for key in ("mutants", "baseline", "pipeline"):
        if not isinstance(data.get(key), int):
            raise ValueError(f"{name}: {key} must be a number")
    for label, row in data["classes"].items():
        ok = isinstance(row, dict) and isinstance(row.get("layers"), dict)
        if not ok or not all(
            isinstance(row.get(k), int) for k in ("total", "baseline", "pipeline")
        ):
            raise ValueError(f"{name}: class {ascii(cut(label))} has the wrong shape")
    result: dict[str, Any] = data
    return result


def load_site_data(root: Path, seed: int) -> SiteData:
    if seed not in SEEDS:
        raise ValueError(f"seed must be one of {', '.join(str(s) for s in SEEDS)}")
    got_seed, months, files = load_golden(
        root / "tests" / "golden" / f"seed-{seed}.json"
    )
    if got_seed != seed:
        raise ValueError(f"seed-{seed}.json: the file holds seed {got_seed}")
    model = read_model(root / "model" / "FinKit.SemanticModel" / "definition")
    mutations = load_mutations(root / "benchmarks" / "results" / "mutations.json")
    return SiteData(seed, months, files, model, mutations)

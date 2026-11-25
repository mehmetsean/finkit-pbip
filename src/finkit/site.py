"""Static site builder."""

import json
from pathlib import Path

from finkit.sitedata import SiteData, load_site_data, repo_root
from finkit.sitefmt import BANNER, page
from finkit.sitelocal import local_body, local_bundle
from finkit.sitepages import (
    NAV,
    aging_page,
    budget_page,
    cash_page,
    index_page,
    measures_page,
    model_page,
    statement_page,
)

ASSETS = Path(__file__).resolve().parent / "site_assets"
ASSET_FILES = ("style.css", "local.js")
BUNDLE = "finkit_bundle.json"


def build_pages(data: SiteData) -> dict[str, str]:
    banner = BANNER.format(seed=data.seed, months=data.months)
    bodies = {
        "index.html": ("Overview", index_page(data)),
        "pl.html": ("Profit and loss", statement_page(data, "PL")),
        "balance-sheet.html": ("Balance sheet", statement_page(data, "BS")),
        "cash-flow.html": ("Cash flow", cash_page(data)),
        "aging.html": ("Aging", aging_page(data)),
        "budget.html": ("Budget against actual", budget_page(data)),
        "measures.html": ("Measures", measures_page(data)),
        "model.html": ("Model", model_page(data)),
        "local.html": ("Check your ledger", local_body()),
    }
    return {
        name: page(title, NAV, name, body, banner, local=name == "local.html")
        for name, (title, body) in bodies.items()
    }


def build_files(data: SiteData, root: Path) -> dict[str, str]:
    files = build_pages(data)
    for name in ASSET_FILES:
        files[name] = (ASSETS / name).read_text(encoding="utf-8")
    files[BUNDLE] = json.dumps(local_bundle(root), indent=1, sort_keys=True) + "\n"
    return files


def check_out(out: Path, names: set[str]) -> None:
    if out.is_symlink():
        raise ValueError(f"{out.name}: the output folder is a link")
    if out.exists() and not out.is_dir():
        raise ValueError(f"{out.name}: the output path is not a folder")
    if not out.exists():
        return
    for item in out.iterdir():
        if item.name not in names:
            raise ValueError(
                f"{out.name}: the folder holds {ascii(item.name)}, "
                "which is not a site file"
            )
        if item.is_symlink() or not item.is_file():
            raise ValueError(f"{out.name}: {ascii(item.name)} is not a plain file")


def build_site(out: Path, seed: int, root: Path | None = None) -> list[str]:
    base = root or repo_root()
    data = load_site_data(base, seed)
    files = build_files(data, base)
    check_out(out, set(files))
    out.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (out / name).write_text(text, encoding="utf-8", newline="\n")
    return sorted(files)

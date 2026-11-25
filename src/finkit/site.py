"""Static site builder."""

import json
import os
import tempfile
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
MARKER = ".finkit-site"
MARKER_TEXT = "written by finkit site\n"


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


def _shown(out: Path) -> str:
    return Path(os.path.abspath(out)).name or str(os.path.abspath(out))


def check_out(out: Path, names: set[str]) -> None:
    shown = _shown(out)
    if out.is_symlink():
        raise ValueError(f"{shown}: the output folder is a link")
    if out.exists() and not out.is_dir():
        raise ValueError(f"{shown}: the output path is not a folder")
    if not out.exists():
        return
    items = list(out.iterdir())
    if not items:
        return
    for item in items:
        if item.name not in names:
            raise ValueError(
                f"{shown}: the folder holds {ascii(item.name)}, "
                "which is not a site file"
            )
        if item.is_symlink() or not item.is_file():
            raise ValueError(f"{shown}: {ascii(item.name)} is not a plain file")
    marker = out / MARKER
    if not marker.is_file() or marker.read_text(encoding="utf-8") != MARKER_TEXT:
        raise ValueError(
            f"{shown}: the folder has no {MARKER} file from finkit site, "
            "so it is not replaced"
        )


def _marker_first(files: dict[str, str]) -> list[str]:
    return [MARKER, *sorted(n for n in files if n != MARKER)]


def _stage(out: Path, files: dict[str, str]) -> Path:
    stage = Path(tempfile.mkdtemp(prefix=".finkit-site-", dir=out.parent))
    try:
        for name in _marker_first(files):
            (stage / name).write_text(files[name], encoding="utf-8", newline="\n")
    except BaseException:
        _remove(stage)
        raise
    return stage


def _remove(folder: Path) -> None:
    for item in folder.iterdir():
        item.unlink()
    folder.rmdir()


def build_site(out: Path, seed: int, root: Path | None = None) -> list[str]:
    base = root or repo_root()
    data = load_site_data(base, seed)
    files = build_files(data, base)
    files[MARKER] = MARKER_TEXT
    check_out(out, set(files))
    # not atomic
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        stage = _stage(out, files)
        try:
            out.mkdir(exist_ok=True)
            for name in _marker_first(files):
                os.replace(stage / name, out / name)
        finally:
            _remove(stage)
    except OSError as e:
        raise ValueError(
            f"{_shown(out)}: could not write the site "
            f"({e.strerror or 'unknown error'})"
        ) from None
    return sorted(files)

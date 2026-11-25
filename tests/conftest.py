from pathlib import Path

import pytest
from hypothesis import settings

from finkit.io import load_inputs, load_statement_map
from finkit.layout import Layout
from finkit.model import Inputs, MapRow
from helpers import MAP, small_layout, write_source

settings.register_profile("finkit", deadline=None)
settings.load_profile("finkit")


@pytest.fixture
def small(tmp_path: Path) -> tuple[Inputs, tuple[MapRow, ...], Layout]:
    inputs = load_inputs(write_source(tmp_path / "src"))
    path = tmp_path / "map.csv"
    path.write_text(MAP, encoding="utf-8")
    rows = load_statement_map(path)
    return inputs, rows, small_layout(rows)

import json
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tags: list[tuple[str, dict[str, str]]] = []
        self.ids: set[str] = set()
        self.tables: list[dict[str, object]] = []
        self.text: list[str] = []
        self._row: list[dict[str, object]] | None = None
        self._cell: dict[str, object] | None = None
        self._table: dict[str, object] | None = None
        self._caption = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k: (v or "") for k, v in attrs}
        self.tags.append((tag, a))
        if "id" in a:
            self.ids.add(a["id"])
        if tag == "table":
            self._table = {"caption": "", "head": [], "rows": []}
        elif tag == "caption":
            self._caption = True
        elif tag == "tr":
            self._row = []
        elif tag in ("th", "td") and self._row is not None:
            self._cell = {"tag": tag, "text": "", "attrs": a, "links": []}
        elif tag == "a" and self._cell is not None:
            links = self._cell["links"]
            assert isinstance(links, list)
            links.append(a)

    def handle_endtag(self, tag: str) -> None:
        if tag == "caption":
            self._caption = False
        elif tag in ("th", "td") and self._cell is not None and self._row is not None:
            self._row.append(self._cell)
            self._cell = None
        elif tag == "tr" and self._row is not None and self._table is not None:
            rows = self._table["rows"]
            assert isinstance(rows, list)
            rows.append(self._row)
            self._row = None
        elif tag == "table" and self._table is not None:
            self.tables.append(self._table)
            self._table = None

    def handle_data(self, data: str) -> None:
        self.text.append(data)
        if self._caption and self._table is not None:
            self._table["caption"] = str(self._table["caption"]) + data
        if self._cell is not None:
            self._cell["text"] = str(self._cell["text"]) + data


def parse(text: str) -> Page:
    page = Page()
    page.feed(text)
    page.close()
    return page


def data_rows(table: dict[str, object]) -> list[list[dict[str, object]]]:
    rows = table["rows"]
    assert isinstance(rows, list)
    return [r for r in rows if r and r[0]["tag"] == "th" and r[-1]["tag"] == "td"]


def golden(seed: int) -> dict[str, list[list[str]]]:
    path = ROOT / "tests" / "golden" / f"seed-{seed}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    return {k: v["rows"] for k, v in data["files"].items()}

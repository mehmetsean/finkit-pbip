"""Relationship diagram as SVG text."""

from finkit.sitefmt import esc
from finkit.tmdlread import Relationship, split_end

BOX_W = 170
BOX_H = 40
WIDTH = 960
HEIGHT = 560

BOXES = {
    "FactGL": (20, 40),
    "FactBudget": (20, 150),
    "FactAROpen": (20, 350),
    "FactAPOpen": (20, 460),
    "DimAccount": (350, 60),
    "DimDate": (350, 240),
    "DimCustomer": (350, 350),
    "DimVendor": (350, 460),
    "DimStatementLine": (700, 60),
    "BridgeStatementLine": (640, 230),
    "BridgeLeaf": (770, 380),
    "TimeCalc": (640, 470),
    "MetricSelector": (770, 515),
}


def _center(name: str) -> tuple[float, float]:
    x, y = BOXES[name]
    return x + BOX_W / 2, y + BOX_H / 2


def _edge(name: str, toward: tuple[float, float]) -> tuple[float, float]:
    cx, cy = _center(name)
    dx, dy = toward[0] - cx, toward[1] - cy
    scale = min(
        (BOX_W / 2) / abs(dx) if dx else float("inf"),
        (BOX_H / 2) / abs(dy) if dy else float("inf"),
    )
    return cx + dx * scale, cy + dy * scale


def _label(point: tuple[float, float], other: tuple[float, float], text: str) -> str:
    x = point[0] + (12 if other[0] >= point[0] else -12)
    y = point[1] + (14 if other[1] >= point[1] else -6)
    return (
        f'<text class="end" x="{x:.0f}" y="{y:.0f}" text-anchor="middle">{text}</text>'
    )


def relationship_svg(relationships: tuple[Relationship, ...], tables: list[str]) -> str:
    unknown = sorted(set(tables) - set(BOXES))
    if unknown:
        raise ValueError(f"the diagram has no place for table {ascii(unknown[0])}")
    parts = [
        f'<svg viewBox="0 0 {WIDTH} {HEIGHT}" role="img" '
        'aria-labelledby="diagram-title diagram-desc" class="diagram">',
        '<title id="diagram-title">Relationships between the model tables</title>',
        '<desc id="diagram-desc">Each line joins a table on the many side to a '
        "table on the one side. The same list is in the table below.</desc>",
    ]
    for rel in relationships:
        source = split_end(rel.from_column)[0]
        target = split_end(rel.to_column)[0]
        start = _edge(source, _center(target))
        end = _edge(target, _center(source))
        parts.append(
            f'<g class="rel" data-from="{esc(rel.from_column)}" '
            f'data-to="{esc(rel.to_column)}">'
            f"<title>{esc(rel.from_column)} to {esc(rel.to_column)}</title>"
            f'<line x1="{start[0]:.0f}" y1="{start[1]:.0f}" '
            f'x2="{end[0]:.0f}" y2="{end[1]:.0f}"/>'
            f"{_label(start, end, '*')}{_label(end, start, '1')}</g>"
        )
    for name, (x, y) in BOXES.items():
        kind = "fact" if name.startswith("Fact") else "dim"
        parts.append(
            f'<g class="box {kind}" data-table="{name}">'
            f'<rect x="{x}" y="{y}" width="{BOX_W}" height="{BOX_H}" rx="6"/>'
            f'<text x="{x + BOX_W // 2}" y="{y + 25}" '
            f'text-anchor="middle">{name}</text>'
            "</g>"
        )
    parts.append("</svg>")
    return "\n".join(parts)

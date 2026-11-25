"""HTML pieces for the static site."""

from html import escape

DISCLAIMER = (
    "Decision support only. Not legal, tax, accounting or assurance advice. "
    "No guarantee of compliance or that the statements are correct for your "
    "business. The statements are an analysis of a ledger, not audited, reviewed "
    "or compiled financial statements."
)
LICENSE_LINE = (
    "All rights reserved. You may view the code and run it to evaluate it. "
    "Commercial use needs a paid license from Mehmet Tuzunkan: "
    "https://www.linkedin.com/in/mstuzunkan"
)
BANNER = (
    "Synthetic data. The numbers on this page come from the synthbiz generator "
    "(seed {seed}, {months} months). They are not from a real company."
)

CSP = (
    "default-src 'none'; style-src 'self'; img-src 'self'; "
    "base-uri 'none'; form-action 'none'"
)
CSP_LOCAL = (
    "default-src 'none'; style-src 'self'; img-src 'self'; "
    "script-src 'self' https://cdn.jsdelivr.net 'wasm-unsafe-eval'; "
    "connect-src 'self' https://cdn.jsdelivr.net; "
    "base-uri 'none'; form-action 'none'"
)


def esc(text: str) -> str:
    return escape(text, quote=True)


def money(cents: str) -> str:
    try:
        value = int(cents)
    except ValueError:
        raise ValueError(f"not a whole number of cents: {ascii(cents[:40])}") from None
    sign = "-" if value < 0 else ""
    whole, part = divmod(abs(value), 100)
    return f"{sign}{whole:,}.{part:02d}"


def page(
    title: str,
    nav: tuple[tuple[str, str], ...],
    current: str,
    body: str,
    banner: str,
    local: bool = False,
) -> str:
    items = "\n".join(
        f'<li><a href="{esc(href)}"'
        + (' aria-current="page"' if href == current else "")
        + f">{esc(label)}</a></li>"
        for href, label in nav
    )
    scripts = '<script src="local.js" defer></script>\n' if local else ""
    policy = CSP_LOCAL if local else CSP
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="{esc(policy)}">
<title>{esc(title)} | finkit-pbip</title>
<link rel="stylesheet" href="style.css">
{scripts}</head>
<body>
<a class="skip" href="#main">Skip to the content</a>
<header class="top">
<p class="brand">finkit-pbip</p>
<nav aria-label="Pages">
<ul>
{items}
</ul>
</nav>
<p class="banner">{esc(banner)}</p>
</header>
<main id="main" tabindex="-1">
{body}
</main>
<footer>
<p>{esc(DISCLAIMER)}</p>
<p>{esc(LICENSE_LINE)}</p>
</footer>
</body>
</html>
"""


def table(
    caption: str,
    heads: list[str],
    rows: list[list[str]],
    label: str,
    numeric: int = -1,
) -> str:
    count = len(heads) - 1 if numeric < 0 else numeric
    head = "".join(f'<th scope="col">{esc(h)}</th>' for h in heads)
    lines = []
    for row in rows:
        cells = [f'<th scope="row">{row[0]}</th>']
        for i, cell in enumerate(row[1:], start=1):
            cls = ' class="num"' if i <= count else ""
            cells.append(f"<td{cls}>{cell}</td>")
        lines.append("<tr>" + "".join(cells) + "</tr>")
    body = "\n".join(lines)
    return (
        f'<div class="wrap" role="region" aria-label="{esc(label)}" tabindex="0">\n'
        f"<table>\n<caption>{esc(caption)}</caption>\n"
        f"<thead><tr>{head}</tr></thead>\n<tbody>\n{body}\n</tbody>\n</table>\n</div>"
    )


def number(text: str, key: str, attr: str = "data-cents") -> str:
    shown = money(text) if attr == "data-cents" else f"{int(text)}"
    return f'<a href="measures.html#e-{esc(key)}" {attr}="{esc(text)}">{shown}</a>'

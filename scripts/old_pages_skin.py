"""Give the pages made by the older templates the same look, header and way back as the new ones.

They come out of site/ in the grey and green design. Only the look changes: no number or sentence is touched
(one is added: how to print from a phone), and the print layout stays as it was.
"""
from __future__ import annotations

import html
import re
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

import sgv_i18n

SRC = Path(__file__).resolve().parent.parent / "site_src" / "sgv_city"
OLD_HEADER = re.compile(r'<header class="top">.*?</header>', re.S)
PRINT_TIP = "and “Save as PDF”."
# short phone labels for the compare table's columns, in column order (None: the cell speaks for itself)
COMPARE = [None, None, "Killed or seriously hurt per 10k residents / yr", "Killed or seriously hurt, 2017-2025", "Killed",
           "Walking or biking", "Injury crashes / yr", "Highest-risk corner", None]


def header() -> str:
    env = Environment(loader=FileSystemLoader(SRC), autoescape=True)
    env.globals.update(sgv_i18n.english().globals())        # these pages exist in English only
    nav = env.get_template("_nav.html.j2").module
    return str(nav.head()).replace("<header>", '<header class="site">', 1)


def css() -> str:
    s = re.sub(r"/\*.*?\*/", "", (SRC / "old_pages.css").read_text(encoding="utf-8"), flags=re.S)
    return re.sub(r"\n+", "\n", s).strip()


def label_compare(s: str) -> str:
    """Phones show each city as a card, which drops the table look, so say what each number is and keep the table roles."""
    def row(m: re.Match) -> str:
        cells = iter(COMPARE)
        return re.sub(r"<td\b", lambda _: "<td role=\"cell\"" + (f' data-l="{x}"' if (x := next(cells)) else ""), m.group(0))

    a, b = s.index('<div class="scroll">'), s.index("</table>")
    t = s[a:b].replace("<table ", '<table role="table" ', 1)
    t = re.sub(r"<tr>.*?</tr>", lambda m: row(m) if "<td" in m.group(0) else m.group(0), t, flags=re.S)
    t = t.replace("<tr>", '<tr role="row">').replace('<th scope="col"', '<th role="columnheader" scope="col"')
    return s[:a] + t + s[b:]


def skin(s: str, head: str, style: str, city: tuple[str, str] | None = None, ranked: bool = False) -> str:
    """city = (slug, name) adds the way back to its map; ranked = this IS the ranked list, so don't link to it."""
    crumb = ""
    if city:
        slug, name = city[0], html.escape(city[1])
        crumb = f'<nav class="crumb" aria-label="{name}"><a href="/{slug}/">{name} crash map</a>'
        crumb += "" if ranked else f'<a href="/{slug}/corners/">All ranked corners</a>'
        crumb += "</nav>"
    s = s.replace(PRINT_TIP, PRINT_TIP + " On a phone, tap Share, then Print.", 1)
    s, k = OLD_HEADER.subn(lambda _: head + crumb, s, count=1)
    assert k == 1
    if '<div class="scroll">' in s:
        s = label_compare(s)
    if 'name="theme-color"' not in s:
        s = s.replace("</head>", '<meta name="theme-color" content="#1a2350">\n</head>', 1)
    return s.replace("</head>", f"<style>{style}</style>\n</head>", 1)


def build(out: Path, names: dict[str, str]) -> int:
    head, style, n = header(), css(), 0
    for p in out.rglob("*.html"):
        s = p.read_text(encoding="utf-8")
        if not OLD_HEADER.search(s):
            continue
        parts = p.relative_to(out).parts
        city = (parts[0], names[parts[0]]) if parts[0] in names else None
        p.write_text(skin(s, head, style, city, ranked=parts[1:2] == ("corners",)), encoding="utf-8")
        n += 1
    return n

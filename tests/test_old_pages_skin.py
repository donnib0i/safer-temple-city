"""The restyle of the older pages may change looks only: never a number, never the print layout."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import old_pages_skin as sk  # noqa: E402

OLD = '<html><head><style>x</style>\n</head><body><header class="top"><a class="sign" href="/">Safer SGV</a></header><main>{}</main></body></html>'


def main_text(s):
    return re.sub(r"<[^>]+>", "|", re.search(r"<main>.*</main>", s, re.S).group(0))


def test_new_header_and_way_back_to_the_city_map():
    s = sk.skin(OLD.format("33 crashes"), sk.header(), "a{}", ("el-monte", "El Monte"))
    assert 'class="top"' not in s and '<header class="site">' in s and 'href="/schools/"' in s
    assert '<a href="/el-monte/">El Monte crash map</a>' in s and 'href="/el-monte/corners/"' in s
    assert 'href="/el-monte/corners/"' not in sk.skin(OLD.format(""), sk.header(), "", ("el-monte", "El Monte"), ranked=True)


def test_compare_table_keeps_every_cell_and_labels_the_right_column():
    cells = ["1", "Rosemead", "3.58", "161", "15", "70", "155.6", "Garvey", "links"]
    t = '<div class="scroll"><table class="rank"><tr><th scope="col">#</th></tr><tr>' + "".join(f"<td>{c}</td>" for c in cells) + "</tr></table></div>"
    old = OLD.format(t)
    s = sk.skin(old, sk.header(), "")
    assert main_text(s) == main_text(old)
    assert 'data-l="Killed">15<' in s and 'data-l="Walking or biking">70<' in s and 'data-l="Injury crashes / yr">155.6<' in s


def test_restyle_never_reaches_the_printed_page():
    css = sk.css()
    depth, top = 0, []
    for part in re.findall(r"[^{}]*[{}]", css):
        if part.endswith("{"):
            if depth == 0:
                top.append(part[:-1].strip())
            depth += 1
        else:
            depth -= 1
    assert depth == 0 and all(t.startswith("@media screen") or t == "@media print" for t in top), top

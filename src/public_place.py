"""Crash locations without house numbers. A few police reports name the spot by street address ('1505 Dove Ct'), which
could point at someone's home. Shown as the block instead: '1500 block of Dove Ct'.

    python src/public_place.py data/sgv/*.js      # clean data files in place (city_map_data.py already does it for new ones)
"""
import json
import re
import sys
from pathlib import Path

ROUTE = re.compile(r"(?:(?:Rt|Rte|Route|Interstate|Sr|I|Hwy)[- ]?\d+\b(?!.* \d{3,5}$).*|.*\b(?:Pole|Box)\b.*|\d+ (?:Off|On|[NSEW] On|[NSEW] Off) Ramp)", re.I)


def block(n: str) -> str:
    return f"{int(n) // 100 * 100} block" if int(n) >= 100 else "block"


def one(seg: str) -> str:
    """One street name."""
    if ROUTE.fullmatch(seg) or re.search(r"\d+ block\b", seg, re.I):
        return seg
    seg = re.sub(r"(?:- ?| )[A-Z][a-z]+- Ca \d{5}$", "", seg)               # '... Rosemead- Ca 91770'
    if m := re.fullmatch(r"(\d{3,5}) (.*[A-Za-z].*)", seg):
        seg = f"{block(m[1])} of {m[2]}"
    elif m := re.fullmatch(r"\d{1,2} ((?:[NSEW] )?[A-Z].*\b(?:Blvd|Ave|St|Dr|Rd|Ct|Pl|Ln|Way|Cir|Ter))", seg):
        seg = m[1]                                                          # '49 S Rosemead Blvd'
    elif m := re.fullmatch(r"(?:(.*[\w.]) )?(\d{3,5})(?: Block)?", seg):
        seg = f"{m[1]}, {block(m[2])}" if m[1] else block(m[2])
    return re.sub(r"(?<= )(\d{4,5})(?=-)", lambda m: block(m[1]), seg)      # 'Garvey Ave - 10366- Priv Prop'


def public_place(p: str) -> str:
    if m := re.fullmatch(r"(.+), ([\d,]+ ft \w+ of) (.+)", p):
        return f"{one(m[1])}, {m[2]} {one(m[3])}"
    parts = [one(x) for x in p.split(" & ") if x != "Not Stated"] or [p]
    if len(parts) == 2 and " block" in parts[1] and parts[0].split()[0] == parts[1].split()[0]:
        return f"{parts[0]}, {parts[1].rsplit(', ', 1)[-1]}"                # 'Virginia Rd & Virginia Rd 1115'
    return " & ".join(parts)


def clean(d: dict) -> dict:
    """Same crashes, same order; only the location wording changes."""
    names = [public_place(p) for p in d["places"]]
    uniq = sorted(set(names))
    at = {p: i for i, p in enumerate(uniq)}
    rows = [r[:5] + [at[names[r[5]]]] + r[6:] for r in d["rows"]]
    return dict(d, places=uniq, rows=rows)


if __name__ == "__main__":
    for f in map(Path, sys.argv[1:]):
        d = json.loads(f.read_text(encoding="utf-8").removeprefix("window.CITY=").rstrip().rstrip(";"))
        changed = [p for p in d["places"] if public_place(p) != p]
        f.write_text("window.CITY=" + json.dumps(clean(d), separators=(",", ":"), ensure_ascii=False) + ";\n", encoding="utf-8", newline="\n")
        print(f"{f.name}: {len(changed)} places reworded")

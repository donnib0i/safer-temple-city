"""Does each city's map data agree with the pages that are published? Run after scripts/sgv_city_data.sh.

    python scripts/sgv_city_check.py <folder with the .js files>

"Page" = site/sgv/ (what the live sites serve). It prints crashes per year for 2017-2025 to one decimal, which
pins the 9-year total to one whole number. The map file covers Jan 2016 on, so its 2017-2025 years are compared
with that, and its dots + crashes without a location must add up to its own total.
A difference is reported, never adjusted: CHP keeps adding and revising reports, so a later download can differ.
"""
from __future__ import annotations

import html
import json
import re
import sys
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
Y0, Y1 = 2017, 2025


def text(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def nine_year_total(per_year: str, n: int = Y1 - Y0 + 1) -> int:
    """'155.6' a year -> 1400: the only whole number of crashes that prints as 155.6."""
    x = float(per_year.replace(",", ""))
    fits = [k for k in range(int((x - 0.1) * n), int((x + 0.1) * n) + 2) if f"{round(k / n, 1):.1f}" == f"{x:.1f}"]
    assert len(fits) == 1, (per_year, fits)
    return fits[0]


def low_years(by_year: dict[int, int]) -> list[int]:
    """Same rule as the * on the comparison table (compare_cities.py): under 75% of the median full year.
    2020-21 are left out, they were low everywhere."""
    full = {y: n for y, n in by_year.items() if 2016 <= y <= 2025 and y not in (2020, 2021)}
    return [y for y, n in full.items() if n < 0.75 * median(full.values())]


def page_rows() -> dict[str, dict]:
    out = {}
    for tr in re.findall(r"<tr>(.*?)</tr>", (ROOT / "site/sgv/index.html").read_text(encoding="utf-8"), flags=re.S):
        td = re.findall(r"<td[^>]*>(.*?)</td>", tr, flags=re.S)
        if len(td) == 9 and (m := re.search(r'href="/sgv/([a-z-]+)/"', td[8])):
            out[m.group(1)] = dict(crashes=nine_year_total(text(td[6])), starred="</b> *" in td[1])
    return out


def check(js: Path, page: dict) -> dict:
    d = json.loads(js.read_text(encoding="utf-8").removeprefix("window.CITY=").rstrip().rstrip(";"))
    f = d["figures"]
    by = dict(zip(f["years"], f["by_year"]))
    n = sum(v for y, v in by.items() if Y0 <= y <= Y1)
    assert len(d["rows"]) == f["mapped"] and f["mapped"] + f["unmapped"] == f["crashes"] == sum(by.values()), js.name
    return dict(city=d["name"], total=f["crashes"], dots=f["mapped"], map=n, page=page["crashes"], diff=n - page["crashes"],
                missing=100 * f["unmapped"] / f["crashes"], low=low_years(by), starred=page["starred"])


def main() -> None:
    pages = page_rows()
    print("| City | All crashes in map file (2016-Jun 2026) | Dots on map | Map 2017-25 | Page 2017-25 | Match | Missing a location | Low years |")
    print("|---|---|---|---|---|---|---|---|")
    for js in sorted(Path(sys.argv[1]).glob("*.js")):
        if js.stem not in pages:      # crashmap.js is code, not a city
            continue
        r = check(js, pages[js.stem])
        print(f"| {r['city']} | {r['total']:,} | {r['dots']:,} | {r['map']:,} | {r['page']:,} | "
              f"{'yes' if not r['diff'] else format(r['diff'], '+d')} | {r['missing']:.1f}% | "
              f"{', '.join(map(str, r['low'])) or 'none'}{' (page has *)' if r['starred'] else ''} |")


if __name__ == "__main__":
    main()

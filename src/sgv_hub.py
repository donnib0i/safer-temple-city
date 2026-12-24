"""SGV multi-city hub: /sgv/ lists every configured San Gabriel Valley city with totals AND per-resident
rates, plus links to each city's intersection risk list and its schools.

City numbers are read from the safer-sgv pipeline's comparison file (src/compare_cities.py on the
safer-sgv branch: CHP CCRS, 2017-2025 full years, ACS 2020-24 population, OSM road miles), never typed.
Temple City's row there is the CCRS run (temple-city-ccrs), so every row comes from the same source;
the Temple City pages themselves use TIMS.

    .venv/bin/python src/sgv_hub.py      # prints the table it would render

TODO(i18n): English only.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

import risk_model as rm

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = [ROOT / "site_src" / "sgv", ROOT / "site_src" / "risk"]
COMPARISON = Path(os.environ.get("SGV_COMPARISON", ROOT.parent / "safer-sgv-wt" / "data" / "cities" / "sgv_comparison.json"))
MIN_POP_FOR_RATE = 5000     # below this, a per-resident rate mostly measures commuters (Irwindale: 1,377 residents)


def load_rows(risk: dict[str, dict], schools: dict | None) -> dict:
    comp = json.loads(COMPARISON.read_text())
    val = {r["slug"]: r for r in json.loads((rm.OUTPUTS / "model_validation_all_cities.json").read_text())}
    rows = []
    for c in comp:
        slug = "temple-city" if c["slug"] == "temple-city-ccrs" else c["slug"]
        r = risk.get(slug)
        v = val.get(slug)
        sch = (schools or {}).get(slug, [])
        top = r["top"] if r else None
        rows.append(dict(
            slug=slug, name=c["city"], residents=c["population"], road_mi=c["road_miles"], years=c["years"], n_years=c["n_years"],
            crashes=c["counts"]["injury_crashes"], crashes_yr=c["per_year"]["injury_crashes"],
            ksi=c["counts"]["people_ksi"], killed=c["counts"]["people_killed"], wb_ksi=c["counts"]["walk_bike_ksi"],
            ksi_10k=c["rates"]["ksi_people_per_10k_residents_yr"], ksi_100mi=c["rates"]["ksi_people_per_100_road_miles_yr"],
            ranked=c["population"] >= MIN_POP_FOR_RATE,
            low_years=any("Unusually low year" in x for x in c["caveats"]),
            ccrs_tc=c["slug"] == "temple-city-ccrs",
            url=(r or {}).get("url"), top=top, n_inters=(r or {}).get("intersections"), pages=(r or {}).get("pages"),
            auc=v["models"][rm.SCORE]["auc"] if v else None,
            auc_naive=v["models"]["Naive: past crash count"]["auc"] if v else None,
            n_schools=len(sch), top_school=sch[0] if sch else None,
        ))
    ranked = sorted([x for x in rows if x["ranked"]], key=lambda x: -x["ksi_10k"])
    for i, x in enumerate(ranked, 1):
        x["rank"] = i
    rows = ranked + [x for x in rows if not x["ranked"]]
    tot = dict(residents=sum(x["residents"] for x in rows), ksi=sum(x["ksi"] for x in rows), killed=sum(x["killed"] for x in rows),
               wb_ksi=sum(x["wb_ksi"] for x in rows), crashes=sum(x["crashes"] for x in rows))
    tot["ksi_10k"] = tot["ksi"] / rows[0]["n_years"] / tot["residents"] * 1e4
    assert len({x["years"] for x in rows}) == 1, "comparison rows use different year windows"
    return dict(rows=rows, tot=tot, years=rows[0]["years"], n=len(rows))


def build(out_dir: Path, risk: dict[str, dict], schools: dict | None = None) -> dict:
    data = load_rows(risk, schools)
    e = Environment(loader=FileSystemLoader([str(t) for t in TEMPLATES]), autoescape=select_autoescape(["html", "j2"]))
    e.filters["n"] = lambda x: f"{int(round(x)):,}"
    e.filters["r1"] = lambda x: f"{x:.1f}"
    e.filters["r2"] = lambda x: f"{x:.2f}"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "index.html").write_text(e.get_template("index.html.j2").render(**data, base="/sgv"))
    return data


if __name__ == "__main__":
    d = load_rows({}, None)
    for x in d["rows"]:
        print(f"{x.get('rank', '-'):>2} {x['name']:<16} pop {x['residents']:>7,} KSI {x['ksi']:>4} per10k {x['ksi_10k']:.2f}"
              f"{' (low years)' if x['low_years'] else ''}")
    print(d["tot"])

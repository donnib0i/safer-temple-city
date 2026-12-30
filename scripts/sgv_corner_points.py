"""Put the real map point on each ranked corner in a city's data file. Last step of sgv_city_data.sh.

    python scripts/sgv_corner_points.py data/sgv/el-monte.js ...

The point is the intersection the risk model scored (processed/intersections.parquet). Without that folder the page falls
back to where the police reports naming the corner sit (sgv_city_pages.locate), which was right for 111 of 113 corners.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]

import pandas as pd

import risk_model as rm
import risk_report as rr
import sgv_city_pages as pages


def main() -> None:
    for js in map(Path, sys.argv[1:]):
        d = pages.load(js)
        f = rm.load_city(d["slug"]).processed / "intersections.parquet"
        if not f.exists():
            print(f"{d['name']}: no {f}, corners keep the fallback")
            continue
        it = pd.read_parquet(f)
        streets = [{rr.title_road(s) for s in names} for names in it["street_names"]]
        for c in d["corners"]:
            want = set(re.sub(r" \(\w+ end\)$", "", c["name"]).split(" & "))
            pts = [(la, lo) for k, la, lo in zip(streets, it["lat"], it["lon"]) if k == want]
            near = pages.locate(c["name"], d)
            assert pts, f"{d['name']}: {c['name']} isn't in {f}"
            if len(pts) > 1 and not near:
                print(f"  {c['name']}: {len(pts)} places with that name, left off the map")
                continue
            at = min(pts, key=lambda p: pages.metres(p, near)) if near else pts[0]
            c["lat"], c["lon"] = round(float(at[0]), 6), round(float(at[1]), 6)
        js.write_text("window.CITY=" + json.dumps(d, separators=(",", ":"), ensure_ascii=False) + ";\n", encoding="utf-8", newline="\n")
        print(f"{d['name']}: {sum('lat' in c for c in d['corners'])} of {len(d['corners'])} corners placed")


if __name__ == "__main__":
    main()

"""School points for the Safer SGV city maps -> site_src/sgv_city/schools.json (committed, public data).

    .venv/Scripts/python scripts/sgv_schools.py

The list, names and counts come from the published briefs in site/schools/. Only the map point is new: it's looked
up in the same two California Dept. of Education layers the briefs were built from, by school name + street address.
"""
import html
import json
import re
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
OUT = ROOT / "site_src" / "sgv_city" / "schools.json"
BASE = "https://services3.arcgis.com/fdvHcZVgB2QSRNkL/arcgis/rest/services/{}/FeatureServer/0/query"
LAYERS = [("SchoolSites2526", "SchoolName", "Street"), ("cprs2425", "USER_Name", "USER_Street")]
BOX = "-118.30,33.95,-117.70,34.30"


def norm(s) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def text(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def main() -> None:
    pts = {}
    for layer, name, street in LAYERS:
        r = requests.get(BASE.format(layer), timeout=120, headers={"User-Agent": "python-requests"}, params=dict(
            where="1=1", geometry=BOX, geometryType="esriGeometryEnvelope", inSR=4326, outSR=4326,
            outFields=f"{name},{street}", f="geojson", resultRecordCount=5000))
        r.raise_for_status()
        d = r.json()
        assert not d.get("exceededTransferLimit") and d["features"], layer
        for f in d["features"]:
            if f.get("geometry"):
                p = f["properties"]
                pts.setdefault((norm(p[name]), norm(p[street])), f["geometry"]["coordinates"][:2])

    index = (SITE / "schools" / "index.html").read_text(encoding="utf-8")
    out, missing = {}, []
    for city, body in re.findall(r'<details id="([a-z-]+)">(.*?)</details>', index, flags=re.S):
        for tr in re.findall(r"<tr>(.*?)</tr>", body.split("<tbody>")[1], flags=re.S):
            td = re.findall(r"<td[^>]*>(.*?)</td>", tr, flags=re.S)
            slug, name = re.search(r'href="/schools/([^/"]+)/">(.*?)</a>', td[1]).groups()
            name, kind = html.unescape(name), text(re.search(r'class="sub">(.*?)</span>', td[1]).group(1))
            brief = (SITE / "schools" / slug / "index.html").read_text(encoding="utf-8")
            where = text(re.search(r'<p class="where">.*?<br>(.*?)</p>', brief, flags=re.S).group(1))
            street = norm(where.split(" · ")[0].rsplit(",", 1)[0])
            hit = next((pts[norm(n), street] for n in name.split(" / ") if (norm(n), street) in pts), None)
            if not hit:
                missing.append((slug, name, where))
                continue
            out.setdefault(city, []).append(dict(slug=slug, name=name, kind=kind, kids=int(text(td[2])),
                                                 lat=round(hit[1], 6), lon=round(hit[0], 6)))
    OUT.write_text(json.dumps(out, indent=0, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{sum(map(len, out.values()))} schools placed in {len(out)} cities; not placed: {missing or 'none'}")


if __name__ == "__main__":
    main()

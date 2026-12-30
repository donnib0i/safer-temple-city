"""Download the two free public inputs of the lower-crash route study into cache/safer_route/ (not in git).

    python -X utf8 src/safer_route_fetch.py

osm.json   OpenStreetMap streets, walkways and turn restrictions for the 21 cities plus a 1 mile buffer (Overpass)
hpms.json  Traffic volumes: FHWA Highway Performance Monitoring System, California 2020 (average vehicles a day)
No key, no account. A file that already exists is kept: delete it to download again.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import geopandas as gpd
import requests

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "cache" / "safer_route"
AGENT = {"User-Agent": "street-safety-research/1.0"}
OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter"]
HPMS = "https://geo.dot.gov/server/rest/services/Hosted/HPMS_FULL_CA_2020/FeatureServer/0/query"
BUFFER_FT = 5280


def area() -> gpd.GeoSeries:
    sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]
    import local_pages_data as L
    b = L.outlines()
    CACHE.mkdir(parents=True, exist_ok=True)
    gpd.GeoDataFrame(dict(slug=list(b)), geometry=list(b.values()), crs=2229).to_file(CACHE / "cities.gpkg")
    u = gpd.GeoSeries(list(b.values()), crs=2229).buffer(BUFFER_FT).union_all().simplify(300)
    return gpd.GeoSeries([u], crs=2229).to_crs(4326)


def osm(poly) -> None:
    ring = " ".join(f"{y:.5f} {x:.5f}" for x, y in poly.exterior.coords)
    q = f"""[out:json][timeout:300][maxsize:1000000000];
way["highway"~"^(trunk|primary|secondary|tertiary|unclassified|residential|living_street|trunk_link|primary_link|secondary_link|tertiary_link|pedestrian|footway|path|steps)$"](poly:"{ring}")->.w;
.w out body; node(w.w); out body qt;
rel(bw.w)["type"="restriction"]; out body;"""
    for url in OVERPASS:
        r = requests.post(url, data={"data": q}, headers=AGENT, timeout=400)
        if r.ok and '"elements"' in r.text[:2000]:
            d = r.json()
            assert not d.get("remark"), d["remark"]
            (CACHE / "osm.json").write_bytes(r.content)
            print("osm", len(d["elements"]), "elements", d["osm3s"]["timestamp_osm_base"])
            return
        print(url, r.status_code, r.text[:200])
    sys.exit("no map server answered; try again later")


def hpms(bounds) -> None:
    out, off = [], 0
    while True:
        r = requests.get(HPMS, headers=AGENT, timeout=120, params=dict(
            geometry=",".join(f"{v:.4f}" for v in bounds), geometryType="esriGeometryEnvelope", inSR=4326, spatialRel="esriSpatialRelIntersects",
            where="aadt>0 AND f_system>2", outFields="aadt,f_system,facility_type,through_lanes,route_id,route_name", outSR=4326, orderByFields="objectid",
            resultOffset=off, resultRecordCount=2000, geometryPrecision=6, f="json"))
        d = r.json()
        assert "features" in d, str(d)[:300]
        out += [dict(f["attributes"], paths=f["geometry"]["paths"]) for f in d["features"] if f.get("geometry")]
        off += len(d["features"])
        if len(d["features"]) < 2000 and not d.get("exceededTransferLimit"):
            break
        time.sleep(.3)
    (CACHE / "hpms.json").write_text(json.dumps(out), encoding="utf-8")
    print("hpms", len(out), "sections with a volume")


if __name__ == "__main__":
    a = area()
    if not (CACHE / "osm.json").exists():
        osm(a.iloc[0])
    if not (CACHE / "hpms.json").exists():
        hpms(a.total_bounds)

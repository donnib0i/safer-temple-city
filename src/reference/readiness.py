"""Safer SGV readiness check: is every city one crash export away from `make city`?

Per city in src/cities.py (Temple City excluded, it's live already):
  layers      boundary + intersections + streets (data/cities/<slug>/processed) and the context
              layers (reference/schools, parks, arterials) exist and aren't empty
  boundary    the OSM polygon's area is within 8% of the Census land area, and its name is the city's
  by-name     the polygon intersections.py will fetch is the right one: by OSM relation id when
              src/cities.py sets `osm_relation`, else `ox.geocode_to_gdf("<City>, California, USA")`
              (Covina's name search returns West Covina; Rosemead's returns no polygon)
  intersections  some in the city, ids unique and carrying the city's prefix
  denominators   population, land area and road-miles in data/reference/sgv_cities.csv
  e2e (--e2e)    a SYNTHETIC export (fake crashes placed on the city's own intersections, never real
                 data) run through the real `make city` in a throwaway copy of the repo. Proves
                 load_data -> validate -> intersections -> match -> city_stats all run for the city.

Writes docs/sgv_readiness.md.

Run:  .venv/bin/python src/reference/readiness.py              # static checks only (fast, offline)
      .venv/bin/python src/reference/readiness.py --e2e        # + synthetic end-to-end per city
      .venv/bin/python src/reference/readiness.py --e2e --cities "El Monte" Rosemead
      .venv/bin/python src/reference/readiness.py --e2e --ref safer-sgv   # test another branch's code
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SRC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import cities  # noqa: E402
from fetch_layers import OSM_RELATION, sgv_cities  # noqa: E402

ROOT = cities.ROOT
REF_CSV = ROOT / "data" / "reference" / "sgv_cities.csv"
OUT_MD = ROOT / "docs" / "sgv_readiness.md"

# TIMS export column order (header names only, from the SWITRS codebook / a real TIMS download)
CRASH_COLS = (
    "CASE_ID ACCIDENT_YEAR PROC_DATE JURIS COLLISION_DATE COLLISION_TIME OFFICER_ID REPORTING_DISTRICT "
    "DAY_OF_WEEK CHP_SHIFT POPULATION CNTY_CITY_LOC SPECIAL_COND BEAT_TYPE CHP_BEAT_TYPE "
    "CITY_DIVISION_LAPD CHP_BEAT_CLASS BEAT_NUMBER PRIMARY_RD SECONDARY_RD DISTANCE DIRECTION "
    "INTERSECTION WEATHER_1 WEATHER_2 STATE_HWY_IND CALTRANS_COUNTY CALTRANS_DISTRICT STATE_ROUTE "
    "ROUTE_SUFFIX POSTMILE_PREFIX POSTMILE LOCATION_TYPE RAMP_INTERSECTION SIDE_OF_HWY TOW_AWAY "
    "COLLISION_SEVERITY NUMBER_KILLED NUMBER_INJURED PARTY_COUNT PRIMARY_COLL_FACTOR PCF_CODE_OF_VIOL "
    "PCF_VIOL_CATEGORY PCF_VIOLATION PCF_VIOL_SUBSECTION HIT_AND_RUN TYPE_OF_COLLISION MVIW PED_ACTION "
    "ROAD_SURFACE ROAD_COND_1 ROAD_COND_2 LIGHTING CONTROL_DEVICE CHP_ROAD_TYPE PEDESTRIAN_ACCIDENT "
    "BICYCLE_ACCIDENT MOTORCYCLE_ACCIDENT TRUCK_ACCIDENT NOT_PRIVATE_PROPERTY ALCOHOL_INVOLVED "
    "STWD_VEHTYPE_AT_FAULT CHP_VEHTYPE_AT_FAULT COUNT_SEVERE_INJ COUNT_VISIBLE_INJ COUNT_COMPLAINT_PAIN "
    "COUNT_PED_KILLED COUNT_PED_INJURED COUNT_BICYCLIST_KILLED COUNT_BICYCLIST_INJURED COUNT_MC_KILLED "
    "COUNT_MC_INJURED PRIMARY_RAMP SECONDARY_RAMP LATITUDE LONGITUDE COUNTY CITY POINT_X POINT_Y").split()
PARTY_COLS = (
    "CASE_ID PARTY_NUMBER PARTY_TYPE AT_FAULT PARTY_SEX PARTY_AGE PARTY_SOBRIETY PARTY_DRUG_PHYSICAL "
    "DIR_OF_TRAVEL PARTY_SAFETY_EQUIP_1 PARTY_SAFETY_EQUIP_2 FINAN_RESPONS SP_INFO_1 SP_INFO_2 SP_INFO_3 "
    "OAF_VIOLATION_CODE OAF_VIOL_CAT OAF_VIOL_SECTION OAF_VIOLATION_SUFFIX OAF_1 OAF_2 "
    "PARTY_NUMBER_KILLED PARTY_NUMBER_INJURED MOVE_PRE_ACC VEHICLE_YEAR VEHICLE_MAKE STWD_VEHICLE_TYPE "
    "CHP_VEH_TYPE_TOWING CHP_VEH_TYPE_TOWED RACE INATTENTION SPECIAL_INFO_F SPECIAL_INFO_G "
    "ACCIDENT_YEAR").split()
VICTIM_COLS = (
    "CASE_ID PARTY_NUMBER VICTIM_NUMBER VICTIM_ROLE VICTIM_SEX VICTIM_AGE VICTIM_DEGREE_OF_INJURY "
    "VICTIM_SEATING_POSITION VICTIM_SAFETY_EQUIP_1 VICTIM_SAFETY_EQUIP_2 VICTIM_EJECTED COUNTY CITY "
    "ACCIDENT_YEAR").split()
TIMS_SUFFIX = {"AVE": "AV", "BLVD": "BL"}  # TIMS road names abbreviate like this; load_data undoes it


# --------------------------------------------------------------------------- static checks
def static_checks(city: cities.City, ref: dict) -> dict:
    import geopandas as gpd
    import pandas as pd

    r = {"city": city.name, "issues": []}
    P, R = city.processed, city.base / "reference"
    need = {"boundary": city.boundary_file, "intersections": P / "intersections.parquet",
            "streets": P / "streets.geojson", "schools": R / "schools.geojson",
            "parks": R / "parks.geojson", "arterials": R / "arterials.geojson"}
    missing = [k for k, f in need.items() if not f.exists() or f.stat().st_size == 0]
    r["layers_ok"] = not missing
    r["layers"] = "all 6" if not missing else f"missing {', '.join(missing)}"
    if missing:
        r["issues"].append(f"layers missing: {', '.join(missing)} (run src/reference/fetch_layers.py "
                           f"--city \"{city.name}\")")

    row = ref.get(city.name, {})
    r["boundary_ok"] = False
    if city.boundary_file.exists():
        b = gpd.read_file(city.boundary_file)
        osm_area = float(b.to_crs("EPSG:2229").area.sum() / 5280**2)
        land = float(row["land_area_sqmi"]) if row.get("land_area_sqmi") else None
        dn = str(b["display_name"].iloc[0]) if "display_name" in b else ""
        r["osm_id"] = str(b["osm_id"].iloc[0]) if "osm_id" in b else ""
        r["area"] = f"{osm_area:.2f} (Census {land})"
        ok_name = dn.startswith(city.name + ",")
        ok_area = land is not None and abs(osm_area - land) / land <= 0.08
        r["boundary_ok"] = ok_name and ok_area
        if not ok_name:
            r["issues"].append(f"boundary file is {dn!r}, not {city.name}")
        if land is not None and not ok_area:
            r["issues"].append(f"OSM area {osm_area:.2f} vs Census land {land} sq mi (>8% apart)")

    # what intersections.py's own by-name lookup returns (osmnx cache, so offline after the first run)
    r["by_name_ok"] = None
    rel = getattr(city, "osm_relation", None)
    if rel:
        r["by_name_ok"] = str(rel) == r.get("osm_id")
        if not r["by_name_ok"]:
            r["issues"].append(f"cities.py osm_relation {rel} != cached boundary {r.get('osm_id')}")
    elif city.name in OSM_RELATION:
        r["by_name_ok"] = False
        r["issues"].append(f"name search returns the wrong polygon: add {city.name!r}: {OSM_RELATION[city.name]} "
                           "to _OSM_RELATION in src/cities.py, or `make city` builds the wrong "
                           "city / fails")
    elif r.get("osm_id"):
        try:
            import osmnx as ox
            ox.settings.use_cache = True
            ox.settings.cache_folder = str(ROOT / "cache")
            g = ox.geocode_to_gdf(city.place)
            r["by_name_ok"] = str(g["osm_id"].iloc[0]) == r["osm_id"]
            if not r["by_name_ok"]:
                r["issues"].append(f"\"{city.place}\" resolves to {g['display_name'].iloc[0]!r}")
        except Exception as e:  # noqa: BLE001
            r["by_name_ok"] = False
            r["issues"].append(f"by-name geocode failed: {e}")
        time.sleep(1.1)

    r["intersections_ok"] = False
    if need["intersections"].exists():
        i = pd.read_parquet(need["intersections"])
        n_in = int(i["in_city"].sum())
        ok = (n_in > 0 and i["intersection_id"].is_unique
              and i["intersection_id"].str.startswith(city.id_prefix).all())
        r["intersections_ok"] = bool(ok)
        r["intersections"] = f"{n_in} in city / {len(i)} incl. 300 ft buffer, {int(i[i.in_city].signalized.sum())} signalized"
        if not ok:
            r["issues"].append("intersection ids not unique / wrong prefix / none in city")

    keys = ["population", "land_area_sqmi", "road_miles_osm"]
    have = [k for k in keys if row.get(k)]
    r["denominators_ok"] = len(have) == len(keys)
    r["denominators"] = (f"pop {int(float(row['population'])):,}, {row['land_area_sqmi']} sq mi, "
                         f"{row['road_miles_osm']} road-mi") if r["denominators_ok"] else \
        f"missing {', '.join(k for k in keys if k not in have)}"
    if not r["denominators_ok"]:
        r["issues"].append("denominators incomplete (run src/reference/build_city_reference.py)")

    raw = city.raw / f"{city.file_stem}_crashes_all.csv"
    r["real_export"] = raw.exists()
    return r


# --------------------------------------------------------------------------- synthetic end-to-end
def synthetic_export(city: cities.City, raw: Path, n: int = 60, seed: int = 7) -> int:
    """Fake TIMS files: n crashes on random in-city intersections, named the way TIMS names roads.

    Not real data and never written into the repo: only into a throwaway workspace.
    """
    import pandas as pd

    rng = random.Random(seed)
    i = pd.read_parquet(city.processed / "intersections.parquet")
    i = i[i["in_city"] & (i["n_street_names"] >= 2)].reset_index(drop=True)
    picks = [i.iloc[rng.randrange(len(i))] for _ in range(n)]
    raw.mkdir(parents=True, exist_ok=True)

    def tims_name(s: str) -> str:
        t = s.split()
        t[-1] = TIMS_SUFFIX.get(t[-1], t[-1])
        return " ".join(t)

    crashes, parties, victims = [], [], []
    for k, it in enumerate(picks):
        a, b = list(it["street_names"])[:2]
        y = rng.randrange(2015, 2026)
        d = f"{y}-{rng.randrange(1, 13):02d}-{rng.randrange(1, 29):02d}"
        dow = pd.Timestamp(d).dayofweek + 1
        sev = rng.choice("1223334444")
        ped = rng.random() < 0.15
        case = str(90000000 + k)
        row = {c: "" for c in CRASH_COLS}
        row.update({
            "CASE_ID": case, "ACCIDENT_YEAR": str(y), "PROC_DATE": d, "JURIS": "0000",
            "COLLISION_DATE": d, "COLLISION_TIME": f"{rng.randrange(24):02d}{rng.randrange(60):02d}",
            "DAY_OF_WEEK": str(dow), "POPULATION": "4", "CNTY_CITY_LOC": "0000",
            "PRIMARY_RD": tims_name(a), "SECONDARY_RD": tims_name(b), "DISTANCE": "0.00",
            "INTERSECTION": "Y", "WEATHER_1": "A", "COLLISION_SEVERITY": sev,
            "NUMBER_KILLED": "1" if sev == "1" else "0", "NUMBER_INJURED": "0" if sev == "1" else "1",
            "PARTY_COUNT": "2", "PCF_VIOL_CATEGORY": rng.choice(["03", "08", "09", "10", "12"]),
            "HIT_AND_RUN": "N", "TYPE_OF_COLLISION": "G" if ped else rng.choice("ABCD"),
            "PED_ACTION": "B" if ped else "A", "LIGHTING": rng.choice("AAC"),
            "PEDESTRIAN_ACCIDENT": "Y" if ped else "", "BICYCLE_ACCIDENT": "", "MOTORCYCLE_ACCIDENT": "",
            "ALCOHOL_INVOLVED": "", "COUNT_SEVERE_INJ": "1" if sev == "2" else "0",
            "COUNT_VISIBLE_INJ": "1" if sev == "3" else "0", "COUNT_COMPLAINT_PAIN": "1" if sev == "4" else "0",
            "COUNT_PED_KILLED": "0", "COUNT_PED_INJURED": "1" if ped else "0",
            "COUNT_BICYCLIST_KILLED": "0", "COUNT_BICYCLIST_INJURED": "0",
            "COUNT_MC_KILLED": "0", "COUNT_MC_INJURED": "0",
            "LATITUDE": f"{it['lat'] + rng.uniform(-2e-4, 2e-4):.6f}",
            "LONGITUDE": f"{it['lon'] + rng.uniform(-2e-4, 2e-4):.6f}",
            "COUNTY": "LOS ANGELES", "CITY": city.tims_city,
            "POINT_X": f"{it['lon'] + rng.uniform(-1e-4, 1e-4):.6f}",
            "POINT_Y": f"{it['lat'] + rng.uniform(-1e-4, 1e-4):.6f}",
        })
        crashes.append(row)
        for p in (1, 2):
            pr = {c: "" for c in PARTY_COLS}
            pr.update({"CASE_ID": case, "PARTY_NUMBER": str(p),
                       "PARTY_TYPE": "2" if (ped and p == 2) else "1", "AT_FAULT": "Y" if p == 1 else "N",
                       "PARTY_AGE": str(rng.randrange(16, 90)), "MOVE_PRE_ACC": "B", "ACCIDENT_YEAR": str(y)})
            parties.append(pr)
        vr = {c: "" for c in VICTIM_COLS}
        vr.update({"CASE_ID": case, "PARTY_NUMBER": "2", "VICTIM_NUMBER": "1",
                   "VICTIM_ROLE": "3" if ped else "1", "VICTIM_AGE": str(rng.randrange(1, 95)),
                   "VICTIM_DEGREE_OF_INJURY": sev, "COUNTY": "LOS ANGELES", "CITY": city.tims_city,
                   "ACCIDENT_YEAR": str(y)})
        victims.append(vr)

    def write(name, cols, rows):
        with open(raw / f"{city.file_stem}_{name}.csv", "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=cols)
            w.writeheader()
            w.writerows(rows)

    write("crashes_all", CRASH_COLS, crashes)
    write("parties", PARTY_COLS, parties)
    write("victims", VICTIM_COLS, victims)
    return n


def e2e(city: cities.City, ref: str | None, log_dir: Path, want_osm_id: str | None) -> dict:
    """Copy src/ + Makefile (this checkout, or git ref `ref`) to a temp dir, add a synthetic export,
    run the real `make city`, then check it matched the crashes and used the right boundary."""
    out = {"e2e_ok": False}
    with tempfile.TemporaryDirectory(prefix="sgv-e2e-") as tmp:
        W = Path(tmp)
        if ref:
            tar = subprocess.run(["git", "archive", ref, "src", "Makefile"], cwd=ROOT,
                                 capture_output=True, check=True).stdout
            subprocess.run(["tar", "-x", "-C", str(W)], input=tar, check=True)
        else:
            shutil.copytree(SRC, W / "src", ignore=shutil.ignore_patterns("__pycache__"))
            shutil.copy2(ROOT / "Makefile", W / "Makefile")
        (W / ".venv").symlink_to((ROOT / ".venv").resolve())
        (W / "cache").symlink_to((ROOT / "cache").resolve())  # osmnx HTTP cache: reruns are offline
        base = W / "data" / "cities" / city.slug
        shutil.copytree(city.processed, base / "processed")
        n = synthetic_export(city, base / "raw")
        env = {**os.environ, "PYTHONHASHSEED": "0"}
        if env.get("OVERPASS_URL"):  # intersections.py wants the base URL, no /interpreter
            env["OVERPASS_URL"] = env["OVERPASS_URL"].removesuffix("/interpreter").rstrip("/")
        t0 = time.time()
        p = subprocess.run(["make", "city", f"CITY={city.name}"], cwd=W, env=env,
                           capture_output=True, text=True, timeout=1800)
        log = log_dir / f"e2e_{city.slug}.log"
        log.write_text(p.stdout + "\n--- stderr ---\n" + p.stderr)
        out["e2e_secs"] = round(time.time() - t0)
        ks = base / "outputs" / "key_stats.json"
        if p.returncode == 0 and ks.exists():
            import pandas as pd
            m = pd.read_parquet(base / "processed" / "crashes_matched.parquet")
            matched = int(m["intersection_id"].notna().sum())
            import geopandas as gpd
            bf = base / "processed" / city.boundary_file.name
            got = str(gpd.read_file(bf)["osm_id"].iloc[0]) if bf.exists() else "?"
            out["e2e_ok"] = matched >= 0.9 * n and got == want_osm_id
            out["e2e"] = f"{matched}/{n} synthetic crashes matched, key_stats written"
            if matched < 0.9 * n:
                out["e2e_issue"] = f"only {matched}/{n} synthetic crashes matched an intersection"
            elif got != want_osm_id:
                out["e2e_issue"] = (f"make city rebuilt the boundary as OSM {got}, not {want_osm_id} "
                                    "(wrong city polygon)")
                out["e2e"] += f", but WRONG boundary {got}"
        else:
            tail = (p.stderr or p.stdout).strip().splitlines()[-1:] or ["?"]
            out["e2e"] = f"make city failed: {tail[0][:160]}"
            out["e2e_issue"] = out["e2e"]
    return out


# --------------------------------------------------------------------------- report
def write_md(results: list[dict], did_e2e: bool, ref: str | None) -> None:
    def yn(v):
        return "yes" if v else ("n/a" if v is None else "NO")

    L = ["# Safer SGV readiness", "",
         f"Generated by `src/reference/readiness.py{' --e2e' if did_e2e else ''}` on "
         f"{time.strftime('%Y-%m-%d')}. One row per city in `src/cities.py` (Temple City is already live).",
         "",
         "- **layers cached**: boundary, intersections, streets (`data/cities/<slug>/processed/`) and schools, "
         "parks, arterials (`data/cities/<slug>/reference/`). All gitignored, so they live only on the Mac that fetched them (rebuild with `src/reference/fetch_layers.py`).",
         "- **denominators**: population (ACS 5-yr 2020-2024, B01003), land area (2024 Gazetteer), OSM road-miles, "
         "from `data/reference/sgv_cities.csv`.",
         "- **ready?** = layers + boundary + intersections + denominators pass"
         + (" and a synthetic export ran through the real `make city`" if did_e2e else "") + ".",
         ]
    if did_e2e:
        L.append(f"- e2e ran the pipeline code from `{ref or 'this checkout'}` in a throwaway copy. The "
                 "synthetic crashes are fake rows on each city's own intersections, only there to exercise "
                 "the code; no numbers from them mean anything.")
    L += ["", "| city | layers cached | intersections (in city / with buffer) | boundary sq mi (OSM vs Census) "
          "| denominators | e2e | ready? | issues |",
          "|---|---|---|---|---|---|---|---|"]
    for r in results:
        ready = all([r["layers_ok"], r["boundary_ok"], r["intersections_ok"], r["denominators_ok"]]
                    + ([r.get("e2e_ok")] if did_e2e else []))
        issues = list(r["issues"]) + ([r["e2e_issue"]] if r.get("e2e_issue") else [])
        if r.get("real_export"):
            issues.append("real export already on disk")
        L.append(f"| {r['city']} | {r['layers']} | {r.get('intersections', '-')} | {r.get('area', '-')} | "
                 f"{r['denominators']} | {r.get('e2e', '-') if did_e2e else 'not run'} | "
                 f"{'**yes**' if ready else '**NO**'} | {'; '.join(issues) or '-'} |")
    OUT_MD.parent.mkdir(parents=True, exist_ok=True)
    OUT_MD.write_text("\n".join(L) + "\n")
    print(f"wrote {OUT_MD}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--e2e", action="store_true", help="also run a synthetic export through make city")
    ap.add_argument("--ref", help="git ref whose src/ + Makefile the e2e runs (default: this checkout)")
    ap.add_argument("--cities", nargs="*")
    ap.add_argument("--log-dir", type=Path, default=Path(tempfile.gettempdir()) / "sgv-readiness")
    a = ap.parse_args()
    a.log_dir.mkdir(parents=True, exist_ok=True)

    with open(REF_CSV) as fh:
        ref = {r["city"]: r for r in csv.DictReader(fh)}
    todo = [cities.get(n) for n in a.cities] if a.cities else sgv_cities()
    results = []
    for c in todo:
        r = static_checks(c, ref)
        if a.e2e and r["layers_ok"]:
            r.update(e2e(c, a.ref, a.log_dir, r.get("osm_id")))
        print(f"{c.name:<15} {json.dumps({k: v for k, v in r.items() if k != 'issues'}, default=str)}")
        for i in r["issues"] + ([r["e2e_issue"]] if r.get("e2e_issue") else []):
            print(f"   - {i}")
        results.append(r)
    if not a.cities:
        write_md(results, a.e2e, a.ref)
    else:
        print("(subset run: docs/sgv_readiness.md not rewritten)")


if __name__ == "__main__":
    main()

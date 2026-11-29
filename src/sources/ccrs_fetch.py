"""Download one city's CCRS crash records from the CA open data portal (no login).

CCRS = California Crash Reporting System, published by the California Highway Patrol on
data.ca.gov (dataset "ccrs"). One Crashes / Parties / InjuredWitnessPassengers table per year,
2016 to the current year, every reporting agency (CHP + city police + sheriff), all severities
(property-damage-only included).

The portal runs CKAN with a SQL endpoint (datastore_search_sql), so we pull only the rows for
one city instead of the multi-GB statewide CSVs. Parties / people are pulled with a subquery on
that city's Collision Ids.

Run:  .venv/bin/python src/sources/ccrs_fetch.py --city "El Monte" [--years 2016-2026] [--force]
Out:  data/cities/<slug>/raw/ccrs/{crashes,parties,people}_<year>.csv   (gitignored)
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import pandas as pd
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cities  # noqa: E402

API = "https://data.ca.gov/api/3/action"
DATASET = "ccrs"
LA_COUNTY = 19       # CCRS "County Code" (alphabetical county number, Los Angeles = 19)
PAGE = 5000
TABLES = {"Crashes": "crashes", "Parties": "parties", "InjuredWitnessPassengers": "people"}
UA = {"User-Agent": "safer-sgv-pipeline/1.0 (research; python-requests)"}


def ccrs_dir(city: cities.City) -> Path:
    # Always the per-city folder (never data/raw), so CCRS never mixes with Temple City's TIMS files.
    return city.base / "raw" / "ccrs"


def resources() -> dict[tuple[str, int], str]:
    """(table, year) -> CKAN resource id, read live so new years show up on their own."""
    r = requests.get(f"{API}/package_show", params={"id": DATASET}, headers=UA, timeout=60)
    r.raise_for_status()
    out = {}
    for res in r.json()["result"]["resources"]:
        name = res["name"]                       # e.g. "Crashes_2024"
        if "_" not in name or not res.get("datastore_active"):
            continue
        table, year = name.rsplit("_", 1)
        if table in TABLES and year.isdigit():
            out[(table, int(year))] = res["id"]
    return out


def sql(query: str) -> list[dict]:
    for attempt in range(5):
        try:
            r = requests.get(f"{API}/datastore_search_sql", params={"sql": query}, headers=UA, timeout=180)
            r.raise_for_status()
            d = r.json()
            if not d.get("success"):
                raise RuntimeError(d.get("error"))
            return d["result"]["records"]
        except (requests.RequestException, RuntimeError) as e:
            if attempt == 4:
                raise
            print(f"  retry {attempt + 1}: {e}")
            time.sleep(3 * (attempt + 1))
    return []


def pull(table_id: str, where: str, order: str) -> pd.DataFrame:
    rows, off = [], 0
    while True:
        page = sql(f'SELECT * FROM "{table_id}" WHERE {where} ORDER BY {order} LIMIT {PAGE} OFFSET {off}')
        rows += page
        if len(page) < PAGE:
            break
        off += PAGE
    df = pd.DataFrame(rows)
    return df.drop(columns=[c for c in ("_id", "_full_text") if c in df.columns])


def fetch(city: cities.City, years: range, force: bool = False) -> None:
    out = ccrs_dir(city)
    out.mkdir(parents=True, exist_ok=True)
    res = resources()
    name = city.name.replace("'", "''")
    city_where = f'"City Name" = \'{name}\' AND "County Code" = {LA_COUNTY}'
    for y in years:
        if ("Crashes", y) not in res:
            print(f"{y}: no CCRS crashes table, skipped")
            continue
        files = {t: out / f"{TABLES[t]}_{y}.csv" for t in TABLES}
        if not force and all(f.exists() for t, f in files.items() if (t, y) in res):
            print(f"{y}: cached")
            continue
        cid = res[("Crashes", y)]
        crashes = pull(cid, city_where, '"Collision Id"')
        crashes.to_csv(files["Crashes"], index=False)
        sub = f'(SELECT "Collision Id" FROM "{cid}" WHERE {city_where})'
        n = {"crashes": len(crashes)}
        for t, key in (("Parties", '"PartyId"'), ("InjuredWitnessPassengers", '"InjuredWitPassId"')):
            if (t, y) not in res:
                print(f"{y}: no {t} table")
                continue
            df = pull(res[(t, y)], f'"CollisionId" IN {sub}', key)
            df.to_csv(files[t], index=False)
            n[TABLES[t]] = len(df)
        print(f"{y}: {json.dumps(n)}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--city", required=True)
    ap.add_argument("--years", default="2016-2026")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    y0, y1 = (int(x) for x in a.years.split("-"))
    city = cities.get(a.city)
    print(f"CCRS -> {ccrs_dir(city)}")
    fetch(city, range(y0, y1 + 1), a.force)


if __name__ == "__main__":
    main()

"""Traffic volumes for Safer Temple City: Caltrans AADT on Rosemead Blvd + LA County machine counts.

Sources (raw downloads cached under cache/volumes/raw/):
  1. Caltrans Traffic Census, yearly AADT workbooks 2013-2024 (all state highways, by postmile)
     https://dot.ca.gov/programs/traffic-operations/census
  2. Caltrans Truck AADT workbooks 2013-2024 (truck share at classification count points)
  3. Caltrans GIS "Annual Average Daily Traffic" point layer (current year; used for coordinates)
     https://caltrans-gis.dot.ca.gov/arcgis/rest/services/CHhighway/Traffic_AADT/FeatureServer/0
  4. LA County Public Works "Traffic Counts" search (5-year compilation of 24-hr machine counts,
     mostly unincorporated county roads). The search returns a PDF per street name.
     https://pw.lacounty.gov/tnl/trafficcounts/

Rosemead Blvd is *signed* SR-19 but north of I-10 it is legislative Route 164 in the Caltrans files
(Route 19 itself ends in Downey). Route 164 ends at LA PM 6.899, 63 ft south of the Temple City line:
the Temple City segment was relinquished to the city (SB 910, Ch. 218, Stats. 2007; S&H Code 464(b);
CTC approval 2008 per cahighways.org),
so Caltrans publishes no AADT inside the city.

Outputs:
  data/processed/caltrans_aadt_sr19.parquet / .csv     one row per count location x year
  data/processed/lacounty_traffic_counts.parquet / .csv one row per count location x count date (near the city)
  outputs/traffic_volumes.md                           tables, trend, crash rates, manual downloads

Needs `pdftotext` (poppler) on PATH to read the LA County PDFs.
Distance math in EPSG:2229 (US survey feet).

Run:  .venv/bin/python src/volumes.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import osmnx as ox
import pandas as pd
import requests
from shapely.geometry import Point

sys.path.insert(0, str(Path(__file__).resolve().parent))
from intersections import as_list, normalize_name  # noqa: E402  (pure helpers, no side effects)

ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / "data" / "processed"
OUTPUTS = ROOT / "outputs"
CACHE = ROOT / "cache" / "volumes"
RAW = CACHE / "raw"
LAC_RAW = RAW / "lacounty"

CRS_WGS = "EPSG:4326"
CRS_FT = "EPSG:2229"
NEAR_FT = 2640.0  # 0.5 mi: a count location this close to the city line counts as "adjacent"
COUNTY_SEARCH_BUFFER_FT = 5280.0  # street graph used to place county counts: city + 1 mi

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/128.0 Safari/537.36 safer-temple-city/0.1")

CT = "https://dot.ca.gov/-/media/dot-media/programs/traffic-operations/documents/census/"
CALTRANS_AADT = {
    2013: "aadt/2013_aadt_xlsx.xlsx", 2014: "aadt/2014_aadt_xlsx.xlsx", 2015: "aadt/2015_aadt_xlsx.xlsx",
    2016: "aadt/2016_aadt_xlsx.xlsx", 2017: "aadt/2017_aadt_xlsx.xlsx", 2018: "2018-traffic-aadt-v2.xlsx",
    2019: "aadt/2019-traffic-volumes.xlsx", 2020: "aadt/2020-traffic-volumes.xlsx",
    2021: "2021/2021-traffic-volumes-ca-v2-a11y.xlsx", 2022: "2022/2022-traffic-volumes-ca-v2.xlsx",
    2023: "2023/2023-traffic-volumes-ca-a11y.xlsx", 2024: "2024/2024-traffic-volumes-ca-a11y.xlsx",
}
CALTRANS_TRUCK = {
    2013: "aadt/2013_truck_aadtt_xlsx.xlsx", 2014: "aadt/2014-aadt-truck-a11y.xlsx",
    2015: "aadt/2015_truck_aadtt_xlsx.xlsx", 2016: "aadt/2016_truck_aadtt_xlsx.xlsx",
    2017: "aadt/2017_truck_aadtt_xlsx.xlsx", 2018: "aadt/2018-truck-aadt-a11y.xlsx",
    2019: "aadt/2019-truck-aadt.xlsx", 2020: "aadt/2020-truck-aadt.xlsx", 2021: "2021/2021-truck-aadtt-ca.xlsx",
    2022: "2022/2022-truck-aadt.xlsx", 2023: "2023/2023-truck-aadt-a11y.xlsx",
    2024: "2024/2024-truck-aadt-a11y.xlsx",
}
CALTRANS_GIS = "https://caltrans-gis.dot.ca.gov/arcgis/rest/services/CHhighway/Traffic_AADT/FeatureServer/0/query"
LAC_URL = "https://pw.lacounty.gov/tnl/trafficcounts/"

ROUTE = 164  # legislative route of Rosemead Blvd north of I-10 (signed SR-19)
PM_MIN, PM_MAX = 4.5, 7.0  # Garvey Ave (S. El Monte) .. end of route at the Temple City line

# Streets queried in the LA County count search (city arterials + neighbours). Exact names matter:
# the search is a prefix match on the county's location string.
LAC_STREETS = [
    "ROSEMEAD", "LAS TUNAS", "LAS TUNAS DRIVE", "BALDWIN", "BALDWIN AVENUE", "TEMPLE CITY", "TEMPLE CITY BOULEVARD",
    "LOWER AZUSA", "LOWER AZUSA ROAD", "LIVE OAK", "LONGDEN", "ENCINITA", "ENCINITA AVENUE", "DUARTE ROAD",
    "OLIVE STREET", "SANTA ANITA AVENUE", "MUSCATEL AVENUE", "WALNUT GROVE AVENUE", "SAN GABRIEL BOULEVARD",
    "HUNTINGTON DRIVE", "BROADWAY", "GARIBALDI AVENUE", "DAINES DRIVE", "WOODRUFF AVENUE", "GOLDEN WEST AVENUE",
    "MAYFLOWER AVENUE", "EMPEROR AVENUE", "ARDEN DRIVE", "CAMELLIA AVENUE", "OAK AVENUE", "SULTANA AVENUE",
    "MCCULLOCH AVENUE", "KAUFFMAN AVENUE", "HALLWOOD DRIVE", "PENTLAND STREET", "ELLIS LANE", "CLOVERLY AVENUE",
]

ox.settings.use_cache = True
ox.settings.cache_folder = str(CACHE / "osm")
ox.settings.log_console = False


# --------------------------------------------------------------------------- helpers
def download(url: str, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.stat().st_size > 0:
        return path
    print(f"  downloading {url}")
    r = requests.get(url, headers={"User-Agent": UA}, timeout=300)
    r.raise_for_status()
    path.write_bytes(r.content)
    return path


def num(v) -> float:
    s = str(v).strip().replace(",", "")
    try:
        x = float(s)
    except ValueError:
        return np.nan
    return np.nan if x == 0 else x  # 2018 file writes 0 for "no leg"


def boundary_ft():
    b = gpd.read_file(PROCESSED / "temple_city_boundary.geojson")
    return b.to_crs(CRS_FT).union_all()


# --------------------------------------------------------------------------- 1. Caltrans AADT
def caltrans_aadt() -> pd.DataFrame:
    rows = []
    for year, rel in CALTRANS_AADT.items():
        f = download(CT + rel, RAW / Path(rel).name)
        xl = pd.ExcelFile(f)
        sheet = next(s for s in xl.sheet_names if "aadt" in s.lower())
        d = pd.read_excel(f, sheet_name=sheet, header=None, dtype=str).iloc[:, :14]
        d.columns = ["district", "rte", "rte_sfx", "county", "pm_prefix", "postmile", "pm_suffix", "description",
                     "back_peak_hour", "back_peak_month_adt", "back_aadt",
                     "ahead_peak_hour", "ahead_peak_month_adt", "ahead_aadt"]
        d["rte"] = pd.to_numeric(d["rte"], errors="coerce")
        d["postmile"] = pd.to_numeric(d["postmile"], errors="coerce")
        d = d[(d["rte"] == ROUTE) & (d["county"].str.strip() == "LA") & d["postmile"].between(PM_MIN, PM_MAX)].copy()
        for c in ["back_peak_hour", "back_peak_month_adt", "back_aadt",
                  "ahead_peak_hour", "ahead_peak_month_adt", "ahead_aadt"]:
            d[c] = d[c].map(num)
        d["description"] = d["description"].str.strip()
        d["year"] = year
        d["source_url"] = CT + rel
        rows.append(d)
    out = pd.concat(rows, ignore_index=True)
    out["pm_prefix"] = out["pm_prefix"].fillna("").str.strip()
    # one canonical description per postmile (wording drifts: 'BLVD' vs 'BOULEVARD', freeway names)
    canon = out.sort_values("year").groupby("postmile")["description"].last()
    out["location"] = out["postmile"].map(canon)
    out = out.sort_values(["postmile", "year"]).reset_index(drop=True)
    # Caltrans often re-publishes a prior estimate when a location was not recounted. Flag exact repeats.
    for leg in ["back", "ahead"]:
        prev = out.groupby("postmile")[f"{leg}_aadt"].shift(1)
        out[f"{leg}_aadt_same_as_prior_year"] = (out[f"{leg}_aadt"] == prev) & out[f"{leg}_aadt"].notna()
        out[f"{leg}_aadt_change_pct"] = ((out[f"{leg}_aadt"] / prev - 1) * 100).round(1)
    return out


def caltrans_truck() -> pd.DataFrame:
    rows = []
    for year, rel in CALTRANS_TRUCK.items():
        f = download(CT + rel, RAW / Path(rel).name)
        xl = pd.ExcelFile(f)
        for sh in xl.sheet_names:
            d = pd.read_excel(f, sheet_name=sh, header=None, dtype=str)
            if d.shape[1] < 12:
                continue
            for _, r in d.iterrows():
                vals = [str(v).strip() for v in r.tolist()]
                if not vals or vals[0] not in {str(ROUTE), f"{ROUTE}.0"} or "LA" not in vals[:5]:
                    continue
                # layout: old files RTE DIST CNTY PM LEG DESC VEH TRK %TRK ...; new files add sfx/pfx columns
                pm = next((float(v) for v in vals[1:8] if re.fullmatch(r"\d+\.\d+", v)), None)
                leg = next((v for v in vals[1:9] if v in {"A", "B"}), None)
                idx_desc = next((i for i, v in enumerate(vals) if re.search(r"[A-Z]{3,}", v) and i >= 3
                                 and v not in {"LA", "nan"}), None)
                if idx_desc is None or pm is None:
                    continue
                veh, trk, pct = (num(vals[idx_desc + 1]), num(vals[idx_desc + 2]), num(vals[idx_desc + 3]))
                tail = [v for v in vals if v not in ("nan", "")][-2:]
                yr = next((re.match(r"^(\d{1,2})", v).group(1) for v in reversed(tail)
                           if re.match(r"^\d{1,2}[A-Z]?$", v)), None)
                est = 2000 + int(yr) if yr is not None else None  # e.g. '06V' / EST_YEAR 6 -> 2006
                rows.append({"year": year, "postmile": pm, "leg": leg, "truck_desc": vals[idx_desc],
                             "truck_vehicle_aadt": veh, "truck_aadt": trk, "truck_pct": pct,
                             "truck_est_year": est, "truck_source_url": CT + rel})
            break
    t = pd.DataFrame(rows).drop_duplicates(["year", "postmile", "leg"])
    return t[t["postmile"].between(PM_MIN, PM_MAX)]


def caltrans_gis_points() -> gpd.GeoDataFrame:
    path = RAW / "caltrans_gis_traffic_aadt_rte164.json"
    if not path.exists():
        r = requests.get(CALTRANS_GIS, params={"where": f"RTE='{ROUTE}'", "outFields": "*", "outSR": 4326,
                                               "f": "json"}, headers={"User-Agent": UA}, timeout=120)
        r.raise_for_status()
        path.write_text(r.text)
    d = json.loads(path.read_text())
    recs = [{**f["attributes"], "lon": f["geometry"]["x"], "lat": f["geometry"]["y"]} for f in d["features"]]
    g = pd.DataFrame(recs)
    g["postmile"] = pd.to_numeric(g["PM"], errors="coerce")
    g = g[(g["CNTY"] == "LA") & g["postmile"].between(PM_MIN, PM_MAX)]
    # the layer has one point per side of the road; average them into one location
    pts = g.groupby("postmile").agg(lat=("lat", "mean"), lon=("lon", "mean"),
                                    gis_back_aadt=("BACK_AADT", "first"), gis_ahead_aadt=("AHEAD_AADT", "first"))
    pts["gis_back_aadt"] = pts["gis_back_aadt"].map(num)
    pts["gis_ahead_aadt"] = pts["gis_ahead_aadt"].map(num)
    return pts.reset_index()


def build_caltrans() -> pd.DataFrame:
    a = caltrans_aadt()
    t = caltrans_truck()
    pts = caltrans_gis_points()
    city = boundary_ft()
    g = gpd.GeoDataFrame(pts, geometry=gpd.points_from_xy(pts.lon, pts.lat), crs=CRS_WGS).to_crs(CRS_FT)
    pts["in_city"] = g.within(city).values
    pts["dist_to_city_ft"] = g.distance(city).round(0).values
    a = a.merge(pts, on="postmile", how="left")
    # truck share: 'B' leg = back (south), 'A' leg = ahead (north)
    for leg, name in [("B", "back"), ("A", "ahead")]:
        tt = t[t["leg"] == leg][["year", "postmile", "truck_aadt", "truck_pct", "truck_est_year"]]
        tt = tt.rename(columns={"truck_aadt": f"{name}_truck_aadt", "truck_pct": f"{name}_truck_pct",
                                "truck_est_year": f"{name}_truck_est_year"})
        a = a.merge(tt, on=["year", "postmile"], how="left")
    a["signed_route"] = "SR-19"
    a["legislative_route"] = ROUTE
    a["near_temple_city"] = a["dist_to_city_ft"] <= NEAR_FT
    cols = ["signed_route", "legislative_route", "county", "pm_prefix", "postmile", "location", "description", "year",
            "back_peak_hour", "back_peak_month_adt", "back_aadt", "ahead_peak_hour", "ahead_peak_month_adt",
            "ahead_aadt", "back_aadt_same_as_prior_year", "ahead_aadt_same_as_prior_year",
            "back_aadt_change_pct", "ahead_aadt_change_pct",
            "back_truck_aadt", "back_truck_pct", "back_truck_est_year",
            "ahead_truck_aadt", "ahead_truck_pct", "ahead_truck_est_year",
            "lat", "lon", "in_city", "dist_to_city_ft", "near_temple_city", "gis_back_aadt", "gis_ahead_aadt",
            "source_url"]
    return a[cols]


# --------------------------------------------------------------------------- 2. LA County counts
def lac_fetch(street: str) -> Path | None:
    """One PDF per street-name search; a non-PDF response means 'no records'. Cached either way."""
    LAC_RAW.mkdir(parents=True, exist_ok=True)
    stem = street.replace(" ", "_")
    pdf, empty = LAC_RAW / f"{stem}.pdf", LAC_RAW / f"{stem}.html"
    if pdf.exists():
        return pdf
    if empty.exists():
        return None
    r = requests.get(LAC_URL, params={"street": street, "cross": ""}, headers={"User-Agent": UA}, timeout=120)
    r.raise_for_status()
    if r.content[:5] == b"%PDF-":
        pdf.write_bytes(r.content)
        return pdf
    empty.write_bytes(r.content)
    return None


LOC_RE = re.compile(r"^(?P<loc>\S.*?)\s{2,}(?P<date>\d\d/\d\d/\d{4})\s+(?P<day>\w{3})\s+(?P<cond>\S+)\s+"
                    r"(?:(?P<jur>\d+)\s+)?(?P<hwp>\S+)\s+Total\s+(?P<vol>\d+)\s+"
                    r"(?:(?P<am_t>\d\d:\d\d [AP]M)\s+(?P<am_v>\d+))?")
DIR_RE = re.compile(r"^\s+(?P<dir>[NSEW]/B)\s+(?P<vol>\d+)\s+(?:(?P<am_t>\d\d:\d\d [AP]M)\s+(?P<am_v>\d+))?\s*"
                    r"(?:(?P<pm_t>\d\d:\d\d [AP]M)\s+(?P<pm_v>\d+))?")


def lac_parse(pdf: Path) -> list[dict]:
    txt = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True, text=True, check=True).stdout
    recs, cur = [], None
    for line in txt.splitlines():
        m = LOC_RE.match(line)
        if m:
            cur = {"location": re.sub(r"\s+", " ", m["loc"]).strip(), "count_date": m["date"], "day": m["day"],
                   "condition": m["cond"], "jur_code": m["jur"], "hwy_class": m["hwp"],
                   "adt_24hr": int(m["vol"]), "am_peak_start": m["am_t"],
                   "am_peak_hr_vol": int(m["am_v"]) if m["am_v"] else None, "dirs": {}, "source_pdf": pdf.name}
            recs.append(cur)
            continue
        m = DIR_RE.match(line)
        if m and cur is not None:
            cur["dirs"][m["dir"]] = {"vol": int(m["vol"]), "pm_t": m["pm_t"],
                                     "pm_v": int(m["pm_v"]) if m["pm_v"] else None}
    out = []
    for r in recs:
        d = r.pop("dirs")
        r["dir_split"] = "; ".join(f"{k} {v['vol']:,}" for k, v in d.items())
        pm = [(v["pm_v"], k, v["pm_t"]) for k, v in d.items() if v["pm_v"] is not None]
        r["pm_peak_dir_max_vol"] = max(pm)[0] if pm else None
        r["pm_peak_dir"] = f"{max(pm)[1]} @ {max(pm)[2]}" if pm else None
        out.append(r)
    return out


def split_location(loc: str):
    loc = re.sub(r"\s*\([A-Z]\)$", "", loc)
    m = re.match(r"^(.*?)\s+([NSEW])/[OB]\s+(.*)$", loc)
    if not m:
        return loc, None, None
    return m.group(1), m.group(2), m.group(3)


def lac_place(df: pd.DataFrame) -> pd.DataFrame:
    """Place each count at the OSM intersection of its street and cross street (city + 1 mi graph)."""
    b = gpd.read_file(PROCESSED / "temple_city_boundary.geojson")
    poly_ft = b.to_crs(CRS_FT).union_all().buffer(COUNTY_SEARCH_BUFFER_FT)
    poly_wgs = gpd.GeoSeries([poly_ft], crs=CRS_FT).to_crs(CRS_WGS).iloc[0]
    G = ox.graph_from_polygon(poly_wgs, network_type="drive", simplify=True, retain_all=True)
    Gu = ox.convert.to_undirected(G)
    names: dict[int, set] = {}
    for u, v, data in Gu.edges(data=True):
        for n in as_list(data.get("name")):
            nn = normalize_name(n)
            names.setdefault(u, set()).add(nn)
            names.setdefault(v, set()).add(nn)
    nodes = ox.graph_to_gdfs(Gu, edges=False).to_crs(CRS_FT)
    city = b.to_crs(CRS_FT).union_all()
    res = []
    for loc in df["location"].unique():
        street, d, cross = split_location(loc)
        s, c = normalize_name(street), normalize_name(cross or "")
        hits = [n for n, ns in names.items() if s in ns and c in ns] if c else []
        if not hits:
            res.append({"location": loc, "street": s, "direction_of_cross": d, "cross_street": c or None,
                        "placed": False})
            continue
        pts = nodes.loc[hits].geometry
        p = pts.iloc[int(np.argmin(pts.distance(city)))] if len(pts) > 1 else pts.iloc[0]
        res.append({"location": loc, "street": s, "direction_of_cross": d, "cross_street": c, "placed": True,
                    "x_ft": round(p.x, 1), "y_ft": round(p.y, 1), "in_city": bool(p.within(city)),
                    "dist_to_city_ft": round(p.distance(city))})
    r = pd.DataFrame(res)
    ok = r["placed"]
    w = gpd.GeoSeries(gpd.points_from_xy(r.loc[ok, "x_ft"], r.loc[ok, "y_ft"]), crs=CRS_FT).to_crs(CRS_WGS)
    r.loc[ok, "lon"] = w.x.round(7).values
    r.loc[ok, "lat"] = w.y.round(7).values
    return df.merge(r, on="location", how="left")


def build_lacounty() -> tuple[pd.DataFrame, dict]:
    recs, queried = [], {}
    for st in LAC_STREETS:
        pdf = lac_fetch(st)
        queried[st] = pdf is not None
        if pdf is not None:
            recs += lac_parse(pdf)
    df = pd.DataFrame(recs).drop_duplicates(["location", "count_date", "adt_24hr"])
    df["count_date"] = pd.to_datetime(df["count_date"], format="%m/%d/%Y")
    df["is_weekday"] = ~df["day"].isin(["Sat", "Sun"])
    df = lac_place(df)
    near = df[df["placed"] & (df["dist_to_city_ft"] <= NEAR_FT)].copy()
    stats = {"queried": queried, "n_records": len(df), "n_locations": df["location"].nunique(),
             "n_placed": int(df.drop_duplicates("location")["placed"].sum()),
             "n_near_locations": near["location"].nunique()}
    near = near.sort_values(["street", "dist_to_city_ft", "location", "count_date"]).reset_index(drop=True)
    near["source_url"] = LAC_URL
    return near, stats


# --------------------------------------------------------------------------- 3. crash rates
def crash_exposure_years() -> tuple[pd.Series, float]:
    """Days of crash data per calendar year (Jan 2015 - last crash month in the file)."""
    c = pd.read_parquet(PROCESSED / "crashes.parquet", columns=["collision_datetime", "year"])
    last = pd.to_datetime(c["collision_datetime"]).max()
    end = (last + pd.offsets.MonthEnd(0)).normalize()
    days = {}
    for y in range(2015, end.year + 1):
        start, stop = pd.Timestamp(y, 1, 1), min(pd.Timestamp(y, 12, 31), end)
        days[y] = (stop - start).days + 1
    return pd.Series(days), end


def rosemead_rates(ct: pd.DataFrame, lac: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Major-road-only crash rates for Rosemead intersections, with two volume assumptions."""
    days, end = crash_exposure_years()
    # Volume A: Caltrans back AADT at END OF ROUTE (PM 6.899), the segment that feeds the Temple City line.
    eor = ct[ct["postmile"].round(3) == 6.899].set_index("year")["back_aadt"]
    vol_a = {y: eor.get(y, np.nan) for y in days.index}
    last_year = int(eor.dropna().index.max())
    for y in days.index:
        if np.isnan(vol_a[y]):
            vol_a[y] = eor[last_year]  # 2025-26 not yet published: carry forward latest (flagged in report)
    exposure_a = sum(vol_a[y] * days[y] for y in days.index)  # vehicle-days over the crash period
    # Volume B: LA County weekday 24-hr counts on Rosemead just north of the city (mean of weekday counts)
    rn = lac[(lac["street"] == "ROSEMEAD BLVD") & lac["is_weekday"] & (lac["direction_of_cross"] == "N")
             & (lac["cross_street"] == "ARDENDALE AVE")]
    vol_b = float(rn["adt_24hr"].mean()) if len(rn) else np.nan
    total_days = float(days.sum())
    exposure_b = vol_b * total_days

    ic = pd.read_parquet(PROCESSED / "intersection_crash_counts.parquet")
    r = ic[ic["street_names"].map(lambda v: "ROSEMEAD BLVD" in list(v))].copy()
    r = r.sort_values("lat")
    out = pd.DataFrame({
        "intersection_id": r["intersection_id"], "name": r["name"], "signalized": r["signalized"],
        "in_city": r["in_city"], "on_boundary": r["on_boundary"],
        "crashes_total": r["crashes_total"], "crashes_ksi": r["crashes_ksi"], "crashes_ped": r["crashes_ped"],
    })
    out["rate_caltrans"] = (out["crashes_total"] * 1e6 / exposure_a).round(2)
    out["rate_county"] = (out["crashes_total"] * 1e6 / exposure_b).round(2) if exposure_b == exposure_b else np.nan
    out["ksi_rate_caltrans"] = (out["crashes_ksi"] * 1e6 / exposure_a).round(3)
    meta = {"period_end": end, "years": total_days / 365.25, "vol_a_mean": exposure_a / total_days,
            "vol_a_by_year": vol_a, "vol_a_last_published": last_year, "vol_b": vol_b,
            "vol_b_dates": sorted(rn["count_date"].dt.strftime("%b %-d, %Y").unique()) if len(rn) else [],
            "mve_a": exposure_a / 1e6, "mve_b": exposure_b / 1e6}
    return out.reset_index(drop=True), meta


# --------------------------------------------------------------------------- 4. report
def fmt(v, d=0):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "–"
    return f"{v:,.{d}f}"


def md_table(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    lines = ["| " + " | ".join(cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    for _, r in df.iterrows():
        lines.append("| " + " | ".join(str(r[c]) for c in cols) + " |")
    return "\n".join(lines)


SHC_464 = "https://california.public.law/codes/streets_and_highways_code_section_464"
SB_910 = "http://www.leginfo.ca.gov/pub/07-08/bill/sen/sb_0901-0950/sb_910_bill_20070921_chaptered.html"
SB_461 = "https://www.leginfo.ca.gov/pub/15-16/bill/sen/sb_0451-0500/sb_461_bill_20151007_chaptered.htm"


def write_report(ct: pd.DataFrame, lac: pd.DataFrame, lac_stats: dict, rates: pd.DataFrame, meta: dict) -> str:
    eor = ct[ct["postmile"].round(3) == 6.899].set_index("year")
    s = eor["back_aadt"]
    y1 = int(s.index.max())
    pre = s.loc[2015:2019].mean()
    last_new = int(s[~eor["back_aadt_same_as_prior_year"]].index.max())
    dist = eor["dist_to_city_ft"].iloc[0]
    rn = lac[(lac["street"] == "ROSEMEAD BLVD") & lac["is_weekday"] & (lac["cross_street"] == "ARDENDALE AVE")]

    L = ["# Traffic volumes: Rosemead Blvd and nearby streets\n",
         "Built by `src/volumes.py`. Two-way vehicles per day. Data: `data/processed/caltrans_aadt_sr19.parquet`, "
         "`data/processed/lacounty_traffic_counts.parquet`.\n"]

    L.append("## Key findings\n")
    L.append(
        "1. **Rosemead Blvd inside Temple City is a city street, not a Caltrans highway.** The state gave that stretch "
        f"of Route 164 to the city: [SB 910 (Ch. 218, Stats. 2007)]({SB_910}) authorized the transfer, and the current "
        f"[Streets & Highways Code §464(b)]({SHC_464}) lists the Temple City portion as \"relinquished\" and no longer a "
        "state highway. (The CTC approved the transfer in 2008, according to "
        "[cahighways.org](https://cahighways.org/ROUTE164.html). I could not find the CTC resolution itself.) "
        "It is still signed SR-19, but the city owns it. That is why Caltrans publishes no counts inside the city.\n"
        f"2. **About {fmt(s[y1])} vehicles/day enter the city on Rosemead from the south, flat since 2015.** This is "
        f"Caltrans's last count point, {fmt(dist)} ft south of the city line. It was {fmt(s.loc[2015])} in 2015, "
        f"dipped to {fmt(s.loc[2020])} in 2020, and has been {fmt(s[y1])} since {last_new}. (Caltrans repeats its "
        f"last estimate in years it doesn't recount, so {last_new + 1}–{y1} are not new counts.) Just north of the "
        f"city, LA County counted about {fmt(round(rn['adt_24hr'].mean(), -2))}/day on Rosemead (Feb 2024, two weekdays).\n"
        "3. **Las Tunas Dr, Baldwin Ave and Temple City Blvd have no public traffic counts.** They aren't state "
        "highways, and LA County's count database doesn't cover city streets. Ask the city for its counts (see list "
        "below).\n")

    L.append("## Caltrans AADT on Rosemead (Route 164), north leg at each point\n")
    years = [2015, 2019, 2020, 2022, y1]
    rows = []
    for pm, g in ct.groupby("postmile"):
        g = g.set_index("year")
        col = "ahead_aadt" if g["ahead_aadt"].notna().any() else "back_aadt"
        loc = g["location"].iloc[0].title().replace("Jct. Rte. 10", "I-10").replace("End Of Route", "End of state route (city line)")
        row = {"Location": loc, "Ft from city": fmt(g["dist_to_city_ft"].iloc[0])}
        for y in years:
            row[str(y)] = fmt(g[col].get(y, np.nan))
        rows.append(row)
    L.append(md_table(pd.DataFrame(rows)) + "\n")
    L.append(f"\"North leg\" is the traffic just north of each point (for the last row, just south of the city line, "
             f"since the state route ends there). {y1} is the latest year Caltrans has published.\n")

    L.append("## Crash rates at Rosemead intersections\n")
    L.append("Crashes per million vehicles on Rosemead, Jan 2015 – "
             f"{meta['period_end']:%b %Y}, using the Caltrans volume above ({fmt(meta['vol_a_mean'])}/day). "
             "**Limitation:** a true intersection rate also counts cross-street traffic, which isn't available, so "
             "these figures only compare Rosemead intersections with each other and can't be compared with statewide "
             "averages.\n")
    t = rates[rates["in_city"] | rates["on_boundary"]].sort_values("crashes_total", ascending=False)
    L.append(md_table(pd.DataFrame({
        "Intersection": t["name"].str.title(),
        "Crashes": t["crashes_total"],
        "Rate": t["rate_caltrans"].map(lambda v: fmt(v, 2)),
    })) + "\n")

    L.append("## Manual downloads / requests\n")
    L.append(
        "1. **Ask the city for its traffic counts.** Request the latest 24-hour counts and intersection "
        "turning-movement counts for Las Tunas Dr, Rosemead Blvd, Baldwin Ave, Temple City Blvd, Lower Azusa Rd and "
        "Longden Ave. City Engineer Ali Cayir (Transtech, contract) is the contact; see the private email draft (private/, not in the repo). "
        "Turning-movement counts at Las Tunas & Rosemead would allow a true intersection crash rate.\n"
        "2. **General Plan EIR traffic appendix (SCH 2016091047, 2017).** It should have existing-conditions counts. "
        "CEQAnet has no attachments (https://ceqanet.lci.ca.gov/2016091047/2). Check https://www.templecityca.gov "
        "(Community Development > Planning), or ask Community Development Director Scott Reimers, (626) 656-7316. "
        "Save the PDF to `cache/volumes/manual/`.\n"
        "3. **Caltrans 2025 AADT.** Not published as of this run. When it appears at "
        "https://dot.ca.gov/programs/traffic-operations/census, add it to `CALTRANS_AADT` in `src/volumes.py` and "
        "rerun.\n")

    L.append("## Sources\n")
    L.append("- Caltrans Traffic Census, AADT workbooks 2013–2024: https://dot.ca.gov/programs/traffic-operations/census\n"
             f"- LA County Public Works traffic counts: {LAC_URL}\n"
             f"- Route 164 law: [S&H Code §464]({SHC_464}) (current text, as amended by [SB 461, 2015]({SB_461})); "
             f"[SB 910, Ch. 218, Stats. 2007]({SB_910})\n")
    return "\n".join(L)


def main():
    print("Caltrans AADT ...")
    ct = build_caltrans()
    print(f"  {len(ct)} rows, postmiles {sorted(ct['postmile'].unique())}")
    print("LA County counts ...")
    lac, stats = build_lacounty()
    print(f"  {stats['n_records']} count-days, {stats['n_near_locations']} locations within 0.5 mi")
    rates, meta = rosemead_rates(ct, lac)

    PROCESSED.mkdir(parents=True, exist_ok=True)
    ct.to_parquet(PROCESSED / "caltrans_aadt_sr19.parquet", index=False)
    ct.to_csv(PROCESSED / "caltrans_aadt_sr19.csv", index=False)
    lac_out = lac.drop(columns=["placed"])
    lac_out.to_parquet(PROCESSED / "lacounty_traffic_counts.parquet", index=False)
    lac_out.to_csv(PROCESSED / "lacounty_traffic_counts.csv", index=False)
    OUTPUTS.mkdir(exist_ok=True)
    (OUTPUTS / "traffic_volumes.md").write_text(write_report(ct, lac, stats, rates, meta))
    print("wrote caltrans_aadt_sr19.{parquet,csv}, lacounty_traffic_counts.{parquet,csv}, outputs/traffic_volumes.md")


if __name__ == "__main__":
    main()

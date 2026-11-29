"""Convert CHP CCRS records (data.ca.gov) into the TIMS / SWITRS export schema load_data.py reads.

Why: TIMS needs a login, CCRS doesn't. For Temple City, CCRS injury crashes line up with the TIMS
export almost one to one (src/sources/ccrs_check.py; 959 of 961 TIMS crashes 2016 - Jun 2026 have a
CCRS crash with the same date and minute, and all 959 pairs have the same severity).

Input : data/cities/<slug>/raw/ccrs/{crashes,parties,people}_<year>.csv   (ccrs_fetch.py)
        data/cities/<slug>/processed/intersections.parquet              (intersections.py, OSM)
Output: data/cities/<slug>/raw/<stem>_{crashes_all,parties,victims}.csv  (TIMS column names)
        data/cities/<slug>/raw/source.json                               (what city_stats prints)

Run:  .venv/bin/python src/sources/ccrs.py --city "El Monte" [--start 2016-01-01] [--end 2026-06-30]

Temple City's TIMS files (data/raw/) are never read or written here.

Mapping notes (CCRS -> TIMS):
  - CASE_ID          = CCRS Collision Id (a different number space from TIMS case ids)
  - injury filter    = crash has >= 1 person with an injury extent (TIMS SWITRS is injury + fatal only)
  - COLLISION_SEVERITY / victim degree come from the people table's ExtentOfInjuryCode:
        Fatal 1, SevereInactive 2, SuspectSerious 5, OtherVisibleInactive 3, SuspectMinor 6,
        ComplaintOfPainInactive 4, PossibleInjury 7 (crash severity: 5 -> 2, 6 -> 3, 7 -> 4)
  - PCF_VIOL_CATEGORY is derived from the vehicle code section (table below, built from the
    section -> category pairs in Temple City's TIMS export plus the SWITRS codebook)
  - coordinates: CCRS lat/long is officer-entered (missing for most 2016 rows, sometimes far off).
    TIMS's POINT_X/Y is a street-name geocode, so we do the same: the OSM intersection of PRIMARY
    and SECONDARY road, moved DISTANCE ft in DIRECTION. Officer lat/long stays in LATITUDE /
    LONGITUDE, and load_data falls back to it when the geocode is missing or outside the city box.
  - private-property crashes (road named "PRIVATE PROPERTY") are dropped: TIMS rows are all
    NOT_PRIVATE_PROPERTY = Y.
  - freeway crashes (CCRS IsFreeway = True, e.g. I-10 / I-605 through El Monte) are dropped by
    default: they're CHP's roads, not city streets, OSM's street layer here has no freeways, and
    Temple City (no freeway) has none, so city-to-city numbers stay comparable. --include-freeways
    keeps them. source.json records how many were dropped.
"""
from __future__ import annotations

import argparse
import glob
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

SRC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC))
import cities  # noqa: E402

DEFAULT_START, DEFAULT_END = "2016-01-01", "2026-06-30"   # CCRS starts 2016; TC TIMS file ends Jun 2026

INJURY_DEGREE = {"Fatal": "1", "SevereInactive": "2", "OtherVisibleInactive": "3",
                 "ComplaintOfPainInactive": "4", "SuspectSerious": "5", "SuspectMinor": "6",
                 "PossibleInjury": "7"}
DEGREE_TO_SEVERITY = {"1": 1, "2": 2, "5": 2, "3": 3, "6": 3, "4": 4, "7": 4}
DAY = {"Monday": "1", "Tuesday": "2", "Wednesday": "3", "Thursday": "4", "Friday": "5",
       "Saturday": "6", "Sunday": "7"}
WEATHER = {"CLEAR": "A", "CLOUDY": "B", "RAINING": "C", "SNOWING": "D", "FOG/VISIBILITY": "E",
           "OTHER": "F", "WIND": "G", "MARINE LAYER": "E"}
PARTY_TYPE = {"Driver": "1", "Pedestrian": "2", "ParkedVehicle": "3", "Bicyclist": "4", "Other": "5",
              "AutonomousVehicle": "1"}
VICTIM_ROLE = {"Driver": "1", "Passenger": "2", "Pedestrian": "3", "Bicyclist": "4", "Other": "5"}
MOTORCYCLE_TYPES = {"Motorcycle", "MotorDrivenCycleScooter15HpOrLess"}
DRANK = {"B", "C", "D"}   # HBD under influence / not under influence / impairment unknown

# Vehicle code section -> SWITRS PCF_VIOL_CATEGORY. Exact sections first, then ranges.
PCF_EXACT = {
    "23152": "01", "23153": "01", "21200.5": "01", "23140": "01",
    "22400": "02",
    "22350": "03", "22349": "03", "22351": "03", "22352": "03", "22356": "03", "22406": "03",
    "21703": "04",
    "21202": "05", "21460": "05",
    "21658": "07",
    "22100": "08", "22101": "08", "22102": "08", "22103": "08", "22104": "08", "22105": "08",
    "22107": "08", "22108": "08",
    "21950": "10", "21951": "10",
    "21953": "11", "21954": "11", "21955": "11", "21956": "11", "21456": "11",
    "21453": "12", "21457": "12", "22450": "12", "22451": "12", "22452": "12",
    "21451": "17", "21461": "17", "21209": "17", "21235": "17", "22517": "17", "23103": "17",
    "23104": "17", "23109": "17",
    "22106": "21",
}
PCF_RANGES = [((21650, 21656), "05"), ((21750, 21759), "06"), ((21800, 21806), "09"),
              ((22500, 22526), "13"), ((24250, 24800), "14"), ((26450, 26458), "15")]
# Freeway names in the SGV (SR-19 / SR-164 are Rosemead Blvd, a surface street, so not listed)
FREEWAY_NAME = (r"(?:^|[^A-Z0-9])(?:I-? ?\d{1,3}\b|INTERSTATE|FWY|FREEWAY|"
                r"(?:SR|RT|ROUTE|STATE ROUTE|US)[- ]?(?:5|10|57|60|105|110|134|210|605|710)\b)")
PCF_FACTOR = {"B": "22", "C": "18", "D": "00", "E": "24"}   # non-vehicle-code factors


def pcf_section(v) -> str | None:
    """'VC 22107 UNSAFE TURNING', '21801(a)', '216501', '21453A' -> '22107', '21801', '21650', '21453'."""
    if not isinstance(v, str):
        return None
    m = re.search(r"\d{4,}", v)          # first run of digits; a 6th digit is the subsection
    return m.group(0)[:5] if m else None


def pcf_category(code, viol) -> str:
    if isinstance(code, str) and code in PCF_FACTOR:
        return PCF_FACTOR[code]
    if code != "A":
        return "-"
    s = pcf_section(viol)
    if s is None:
        return "00"
    if isinstance(viol, str) and s == "21453" and re.search(r"21453\s*\(?d", viol, re.I):
        return "11"   # 21453(d): pedestrian facing a red signal
    if s in PCF_EXACT:
        return PCF_EXACT[s]
    n = int(s)
    for (lo, hi), cat in PCF_RANGES:
        if lo <= n <= hi:
            return cat
    return "00"


# --------------------------------------------------------------------------- read
def ccrs_dir(city: cities.City) -> Path:
    return city.base / "raw" / "ccrs"


def _read(city: cities.City, kind: str) -> pd.DataFrame:
    files = sorted(glob.glob(str(ccrs_dir(city) / f"{kind}_*.csv")))
    if not files:
        raise SystemExit(f"no CCRS {kind} files in {ccrs_dir(city)}; run src/sources/ccrs_fetch.py first")
    return pd.concat([pd.read_csv(f, dtype=str, keep_default_na=False).replace({"": np.nan})
                      for f in files], ignore_index=True)


def _num(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s, errors="coerce")


# --------------------------------------------------------------------------- geocode
CLUSTER_FT = 400   # same-name-pair OSM intersections closer than this are one junction
class Geocoder:
    """Street-name pair -> OSM intersection (the way TIMS's POINT_X/Y are made)."""

    def __init__(self, city: cities.City):
        import geopandas as gpd
        import load_data as ld   # normalize_road (city aliases) - same cleaning load_data applies
        import match as mt       # base_name: suffix-insensitive name compare, same as match.py
        self.ld, self.mt = ld, mt
        path = city.processed / "intersections.parquet"
        if not path.exists():
            raise SystemExit(f"{path} missing: run src/intersections.py --city \"{city.name}\" first")
        inter = gpd.read_parquet(path).to_crs("EPSG:2229")
        self.inter = inter
        self.index: dict[str, list[int]] = {}
        for i, names in enumerate(inter["street_names"]):
            for b in {mt.base_name(n) for n in names} - {None}:
                self.index.setdefault(b, []).append(i)
        self.x, self.y = inter.geometry.x.to_numpy(), inter.geometry.y.to_numpy()
        self.in_city = inter["in_city"].to_numpy()
        from pyproj import Transformer
        self.to_ft = Transformer.from_crs("EPSG:4326", "EPSG:2229", always_xy=True)
        self.to_wgs = Transformer.from_crs("EPSG:2229", "EPSG:4326", always_xy=True)

    def locate(self, prim, sec, dist_ft, direction, lat, lon):
        """-> (lon, lat, method) or (nan, nan, reason)."""
        a = self.mt.base_name(self.ld.normalize_road(prim))
        b = self.mt.base_name(self.ld.normalize_road(sec))
        if not a or not b or a == b:
            return np.nan, np.nan, "no_pair"
        cand = sorted(set(self.index.get(a, [])) & set(self.index.get(b, [])))
        if not cand:
            return np.nan, np.nan, "pair_not_in_osm"
        if len(cand) > 1:
            if pd.notna(lat) and pd.notna(lon):   # streets that cross twice: nearest to officer point
                ox, oy = self.to_ft.transform(lon, lat)
                cand = [min(cand, key=lambda i: (self.x[i] - ox) ** 2 + (self.y[i] - oy) ** 2)]
            else:
                xs, ys = self.x[cand], self.y[cand]
                if np.hypot(xs.max() - xs.min(), ys.max() - ys.min()) <= CLUSTER_FT:
                    # one big junction split into several OSM nodes (divided roads): take the middle one
                    cx, cy = xs.mean(), ys.mean()
                    cand = [min(cand, key=lambda i: (self.x[i] - cx) ** 2 + (self.y[i] - cy) ** 2)]
                else:
                    inside = [i for i in cand if self.in_city[i]]
                    if len(inside) != 1:
                        return np.nan, np.nan, "pair_ambiguous"
                    cand = inside
        i = cand[0]
        x, y = self.x[i], self.y[i]
        d = dist_ft if pd.notna(dist_ft) else 0.0
        dx, dy = {"N": (0, 1), "S": (0, -1), "E": (1, 0), "W": (-1, 0)}.get(direction, (0, 0))
        lo, la = self.to_wgs.transform(x + dx * d, y + dy * d)
        return lo, la, "name_pair"


# --------------------------------------------------------------------------- convert
def convert(city: cities.City, start: str, end: str, include_freeways: bool = False) -> dict:
    C, P, I = _read(city, "crashes"), _read(city, "parties"), _read(city, "people")

    # --- clean CCRS: deleted reports, re-filed duplicates, dates
    C = C[C["IsDeleted"].fillna("False").ne("True")]
    C["_ver"] = _num(C["Report Version"]).fillna(0)
    has_rn = C["Report Number"].notna()
    keep = C[has_rn].sort_values("_ver").drop_duplicates("Report Number", keep="last")
    C = pd.concat([keep, C[~has_rn]]).drop_duplicates("Collision Id")
    C["_dt"] = pd.to_datetime(C["Crash Date Time"], errors="coerce")
    C = C[(C["_dt"] >= start) & (C["_dt"] < pd.Timestamp(end) + pd.Timedelta(days=1))]
    n_all = len(C)

    # --- people: injury degree, injury-crash filter
    I = I[I["CollisionId"].isin(C["Collision Id"])].copy()
    I["deg"] = I["ExtentOfInjuryCode"].map(INJURY_DEGREE)
    injured = I[I["deg"].notna()]
    sev = injured.groupby("CollisionId")["deg"].agg(lambda s: min(DEGREE_TO_SEVERITY[d] for d in s))
    C = C[C["Collision Id"].isin(sev.index)].copy()
    n_injury = len(C)
    priv = (C["PrimaryRoad"].fillna("").str.contains("PRIVATE PROP", case=False)
            | C["SecondaryRoad"].fillna("").str.contains("PRIVATE PROP", case=False))
    C = C[~priv].copy()
    # IsFreeway is blank on 2016 CHP rows, so fall back to the road name there. CHP only (NCIC 9xxx):
    # city police / sheriff don't work freeway crashes, and their "RT 134" etc. are typos for surface
    # streets (Temple City's TIMS file keeps one such LASD crash).
    chp = C["NCIC Code"].fillna("").str.startswith("9")
    fwy = C["IsFreeway"].eq("True") | (chp & C["IsFreeway"].isna() & C["PrimaryRoad"].fillna("").str.upper()
                                       .str.contains(FREEWAY_NAME, regex=True))
    if not include_freeways:
        C = C[~fwy].copy()
    ids = C["Collision Id"]
    I = I[I["CollisionId"].isin(ids)]
    P = P[P["CollisionId"].isin(ids)].copy()

    # --- victims (TIMS: injured people + uninjured passengers; witnesses are not victims)
    V = I[I["deg"].notna() | I["IsPassengerOnly"].eq("True")].copy()
    V["deg"] = V["deg"].fillna("0")
    role = V["InjuredPersonType"].map(VICTIM_ROLE)
    role = role.where(role.notna() | V["IsPassengerOnly"].ne("True"), "2")
    year_of = C.set_index("Collision Id")["_dt"].dt.year.astype(str)
    victims = pd.DataFrame({
        "CASE_ID": V["CollisionId"], "PARTY_NUMBER": V["PartyNumber"],
        "VICTIM_NUMBER": V["InjuredWitPassId"], "VICTIM_ROLE": role.fillna("5"),
        "VICTIM_SEX": V["Gender"], "VICTIM_AGE": V["StatedAge"],
        "VICTIM_DEGREE_OF_INJURY": V["deg"], "VICTIM_SEATING_POSITION": V["SeatPosition"],
        "COUNTY": "LOS ANGELES", "CITY": city.tims_city,
        "ACCIDENT_YEAR": V["CollisionId"].map(year_of)})

    # --- parties
    parties = pd.DataFrame({
        "CASE_ID": P["CollisionId"], "PARTY_NUMBER": P["PartyNumber"],
        "PARTY_TYPE": P["PartyType"].map(PARTY_TYPE).fillna("-"),
        "AT_FAULT": np.where(P["IsAtFault"].eq("True"), "Y", "N"),
        "PARTY_SEX": P["GenderCode"], "PARTY_AGE": P["StatedAge"].fillna("998"),
        "PARTY_SOBRIETY": P["SobrietyDrugPhysicalCode1"],
        "MOVE_PRE_ACC": P["MovementPrecCollCode"].fillna("-"),
        "STWD_VEHICLE_TYPE": P["Vehicle1TypeDesc"], "SPEED_LIMIT": P["SpeedLimit"],
        "ACCIDENT_YEAR": P["CollisionId"].map(year_of)})

    # --- crash-level rollups from parties / people
    by = lambda df, key, mask: df.loc[mask, key].value_counts()
    cid = C["Collision Id"]
    ptype = P["PartyType"]
    ped_case = set(P.loc[ptype.eq("Pedestrian"), "CollisionId"]) | set(injured.loc[injured["InjuredPersonType"].eq("Pedestrian"), "CollisionId"])
    bike_case = set(P.loc[ptype.eq("Bicyclist"), "CollisionId"]) | set(injured.loc[injured["InjuredPersonType"].eq("Bicyclist"), "CollisionId"])
    moto_case = set(P.loc[P["Vehicle1TypeDesc"].isin(MOTORCYCLE_TYPES), "CollisionId"])
    alc_case = set(P.loc[P["SobrietyDrugPhysicalCode1"].isin(DRANK) | P["SobrietyDrugPhysicalCode2"].isin(DRANK), "CollisionId"])
    ped_case |= set(C.loc[C["MotorVehicleInvolvedWithCode"].eq("B"), "Collision Id"])
    bike_case |= set(C.loc[C["MotorVehicleInvolvedWithCode"].eq("G"), "Collision Id"])
    cnt = lambda mask: cid.map(by(injured, "CollisionId", mask)).fillna(0).astype(int).astype(str)
    d = injured["deg"]
    pt = injured["InjuredPersonType"]

    unit = C["SecondaryUnitOfMeasure"].fillna("F").str.upper()
    dist = _num(C["SecondaryDistance"]) * np.where(unit.eq("M"), 5280, np.where(unit.eq("Y"), 3, 1))
    direction = C["SecondaryDirection"].str.upper().str[:1]

    crashes = pd.DataFrame({
        "CASE_ID": cid, "ACCIDENT_YEAR": C["_dt"].dt.year.astype(str),
        "JURIS": C["NCIC Code"], "REPORT_NUMBER": C["Report Number"],
        "COLLISION_DATE": C["_dt"].dt.strftime("%Y-%m-%d"),
        "COLLISION_TIME": C["_dt"].dt.strftime("%H%M"),
        "DAY_OF_WEEK": C["Day Of Week"].map(DAY),
        "BEAT_NUMBER": C["Beat"],
        "PRIMARY_RD": C["PrimaryRoad"], "SECONDARY_RD": C["SecondaryRoad"],
        "DISTANCE": dist.round(2).astype(str).replace("nan", np.nan),
        "DIRECTION": direction,
        "INTERSECTION": np.where(dist.fillna(0).eq(0), "Y", "N"),
        "WEATHER_1": C["Weather 1"].str.strip().map(WEATHER).fillna("-"),
        "STATE_HWY_IND": np.where(C["IsHighwayRelated"].eq("True"), "Y", "N"),
        "IS_FREEWAY": np.where(C["IsFreeway"].eq("True"), "Y", "N"),
        "COLLISION_SEVERITY": cid.map(sev).astype(int).astype(str),
        "NUMBER_KILLED": cnt(d.eq("1")),
        "NUMBER_INJURED": cnt(d.ne("1")),
        "PARTY_COUNT": cid.map(P["CollisionId"].value_counts()).fillna(0).astype(int).astype(str),
        "PRIMARY_COLL_FACTOR": C["Primary Collision Factor Code"].fillna("-"),
        "PCF_VIOLATION": C["Primary Collision Factor Violation"].map(pcf_section),
        "PCF_VIOL_CATEGORY": [pcf_category(a, b) for a, b in zip(C["Primary Collision Factor Code"],
                                                                 C["Primary Collision Factor Violation"])],
        "PCF_VIOLATION_RAW": C["Primary Collision Factor Violation"],
        "HIT_AND_RUN": C["HitRun"].fillna("N"),
        "TYPE_OF_COLLISION": C["Collision Type Code"].fillna("-"),
        "MVIW": C["MotorVehicleInvolvedWithCode"].fillna("-"),
        "PED_ACTION": C["PedestrianActionCode"].fillna("-"),
        "LIGHTING": C["LightingCode"].fillna("-"),
        "CONTROL_DEVICE": C["TrafficControlDeviceCode"].fillna("-"),
        "PEDESTRIAN_ACCIDENT": np.where(cid.isin(ped_case), "Y", None),
        "BICYCLE_ACCIDENT": np.where(cid.isin(bike_case), "Y", None),
        "MOTORCYCLE_ACCIDENT": np.where(cid.isin(moto_case), "Y", None),
        "NOT_PRIVATE_PROPERTY": "Y",
        "ALCOHOL_INVOLVED": np.where(cid.isin(alc_case), "Y", None),
        "COUNT_SEVERE_INJ": cnt(d.isin(["2", "5"])),
        "COUNT_VISIBLE_INJ": cnt(d.isin(["3", "6"])),
        "COUNT_COMPLAINT_PAIN": cnt(d.isin(["4", "7"])),
        "COUNT_PED_KILLED": cnt(d.eq("1") & pt.eq("Pedestrian")),
        "COUNT_PED_INJURED": cnt(d.ne("1") & pt.eq("Pedestrian")),
        "COUNT_BICYCLIST_KILLED": cnt(d.eq("1") & pt.eq("Bicyclist")),
        "COUNT_BICYCLIST_INJURED": cnt(d.ne("1") & pt.eq("Bicyclist")),
        "LATITUDE": C["Latitude"], "LONGITUDE": C["Longitude"],
        "COUNTY": "LOS ANGELES", "CITY": C["City Name"].str.upper(),
    })

    # --- geocode (POINT_X / POINT_Y), like TIMS
    g = Geocoder(city)
    loc = [g.locate(p, s, ds, dr, la, lo) for p, s, ds, dr, la, lo in zip(
        crashes["PRIMARY_RD"], crashes["SECONDARY_RD"], dist, direction,
        _num(crashes["LATITUDE"]), _num(crashes["LONGITUDE"]))]
    crashes["POINT_X"] = [f"{x:.7f}" if pd.notna(x) else np.nan for x, _, _ in loc]
    crashes["POINT_Y"] = [f"{y:.7f}" if pd.notna(y) else np.nan for _, y, _ in loc]
    crashes["GEOCODE_METHOD"] = [m for _, _, m in loc]

    city.raw.mkdir(parents=True, exist_ok=True)
    stem = city.file_stem
    crashes = crashes.sort_values(["COLLISION_DATE", "COLLISION_TIME", "CASE_ID"])
    crashes.to_csv(city.raw / f"{stem}_crashes_all.csv", index=False)
    parties.sort_values(["CASE_ID", "PARTY_NUMBER"]).to_csv(city.raw / f"{stem}_parties.csv", index=False)
    victims.sort_values(["CASE_ID", "VICTIM_NUMBER"]).to_csv(city.raw / f"{stem}_victims.csv", index=False)

    summary = {
        "source": "CHP CCRS via data.ca.gov (reported injury crashes)",
        "dataset": "https://data.ca.gov/dataset/ccrs",
        "start": start, "end": end,
        "last_crash": crashes["COLLISION_DATE"].max(),
        "ccrs_crashes_in_window_all_severities": n_all,
        "injury_crashes": n_injury, "private_property_dropped": int(priv.sum()),
        "freeway_crashes": int(fwy.sum()), "freeways_included": include_freeways,
        "crashes_written": len(crashes), "parties": len(parties), "victims": len(victims),
        "agencies": crashes["JURIS"].value_counts().to_dict(),
        "geocode": crashes["GEOCODE_METHOD"].value_counts().to_dict(),
        "officer_latlon_missing": int(crashes["LATITUDE"].isna().sum()),
    }
    (city.raw / "source.json").write_text(json.dumps(summary, indent=2) + "\n")
    return summary


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--city", required=True)
    ap.add_argument("--start", default=DEFAULT_START)
    ap.add_argument("--end", default=DEFAULT_END)
    ap.add_argument("--include-freeways", action="store_true")
    a = ap.parse_args()
    city = cities.current()
    if city.legacy_paths:
        raise SystemExit("Temple City's pipeline reads TIMS (data/raw). Use --city temple-city-ccrs to test CCRS.")
    print(json.dumps(convert(city, a.start, a.end, a.include_freeways), indent=2))


if __name__ == "__main__":
    main()

"""Load and clean the TIMS / SWITRS export for Temple City (Jan 2015 - Jun 2026).

Raw inputs  : data/raw/temple_city_{crashes_all,crashes_pedestrian,parties,victims}.csv
Outputs     : data/processed/{crashes,parties,victims}.parquet (+ crashes.csv)

Run:  .venv/bin/python src/load_data.py

All original columns are kept (as strings, exactly as exported). Cleaned / decoded
columns are added in lower_snake_case alongside them.
"""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"

CRASHES_FILE = RAW / "temple_city_crashes_all.csv"
PED_FILE = RAW / "temple_city_crashes_pedestrian.csv"
PARTIES_FILE = RAW / "temple_city_parties.csv"
VICTIMS_FILE = RAW / "temple_city_victims.csv"

# Rough Temple City bounding box (city spans ~34.085-34.125 N, -118.085 to -118.035 W).
# A small buffer is included; points outside are flagged, not dropped.
TC_BBOX = {"lat_min": 34.075, "lat_max": 34.135, "lon_min": -118.095, "lon_max": -118.025}

# ---------------------------------------------------------------------------
# SWITRS codebook (TIMS SWITRS data dictionary)
# ---------------------------------------------------------------------------
COLLISION_SEVERITY = {
    "1": "Fatal",
    "2": "Severe injury",
    "3": "Other visible injury",
    "4": "Complaint of pain",
    "0": "Property damage only",
}
DAY_OF_WEEK = {"1": "Monday", "2": "Tuesday", "3": "Wednesday", "4": "Thursday",
               "5": "Friday", "6": "Saturday", "7": "Sunday"}
PCF_VIOL_CATEGORY = {
    "01": "Driving or bicycling under the influence",
    "02": "Impeding traffic",
    "03": "Unsafe speed",
    "04": "Following too closely",
    "05": "Wrong side of road",
    "06": "Improper passing",
    "07": "Unsafe lane change",
    "08": "Improper turning",
    "09": "Automobile right of way",
    "10": "Pedestrian right of way",
    "11": "Pedestrian violation",
    "12": "Traffic signals and signs",
    "13": "Hazardous parking",
    "14": "Lights",
    "15": "Brakes",
    "16": "Other equipment",
    "17": "Other hazardous violation",
    "18": "Other than driver (or pedestrian)",
    "21": "Unsafe starting or backing",
    "22": "Other improper driving",
    "23": "Pedestrian or other under the influence",
    "24": "Fell asleep",
    "00": "Unknown",
    "-": "Not stated",
}
TYPE_OF_COLLISION = {"A": "Head-on", "B": "Sideswipe", "C": "Rear end", "D": "Broadside",
                     "E": "Hit object", "F": "Overturned", "G": "Vehicle/pedestrian",
                     "H": "Other", "-": "Not stated"}
PED_ACTION = {
    "A": "No pedestrian involved",
    "B": "Crossing in crosswalk at intersection",
    "C": "Crossing in crosswalk not at intersection",
    "D": "Crossing not in crosswalk",
    "E": "In road, including shoulder",
    "F": "Not in road",
    "G": "Approaching/leaving school bus",
    "-": "Not stated",
}
LIGHTING = {"A": "Daylight", "B": "Dusk - dawn", "C": "Dark - street lights",
            "D": "Dark - no street lights", "E": "Dark - street lights not functioning",
            "-": "Not stated"}
WEATHER = {"A": "Clear", "B": "Cloudy", "C": "Raining", "D": "Snowing", "E": "Fog",
           "F": "Other", "G": "Wind", "-": "Not stated"}
# Victim injury: codes 5-7 are the post-2016 KABCO-aligned codes used in newer reports.
VICTIM_DEGREE_OF_INJURY = {
    "0": "No injury",
    "1": "Killed",
    "2": "Severe injury",
    "3": "Other visible injury",
    "4": "Complaint of pain",
    "5": "Suspected serious injury",
    "6": "Suspected minor injury",
    "7": "Possible injury",
}
KSI_INJURY_CODES = {"1", "2", "5"}          # killed or seriously injured
SERIOUS_INJURY_CODES = {"2", "5"}
PARTY_TYPE = {"1": "Driver", "2": "Pedestrian", "3": "Parked vehicle", "4": "Bicyclist",
              "5": "Other", "6": "Operator", "-": "Not stated"}
MOVE_PRE_ACC = {
    "A": "Stopped", "B": "Proceeding straight", "C": "Ran off road", "D": "Making right turn",
    "E": "Making left turn", "F": "Making U-turn", "G": "Backing", "H": "Slowing/stopping",
    "I": "Passing other vehicle", "J": "Changing lanes", "K": "Parking maneuver",
    "L": "Entering traffic", "M": "Other unsafe turning", "N": "Crossed into opposing lane",
    "O": "Parked", "P": "Merging", "Q": "Traveling wrong way", "R": "Other", "-": "Not stated",
}
VICTIM_ROLE = {"1": "Driver", "2": "Passenger", "3": "Pedestrian", "4": "Bicyclist",
               "5": "Other", "6": "Non-injured party"}

# ---------------------------------------------------------------------------
# Road-name normalization
# ---------------------------------------------------------------------------
SUFFIX_MAP = {
    "BL": "BLVD", "BLV": "BLVD", "BLVD": "BLVD", "BOULEVARD": "BLVD",
    "AV": "AVE", "AVE": "AVE", "AVENUE": "AVE",
    "DR": "DR", "DRIVE": "DR",
    "ST": "ST", "STREET": "ST",
    "RD": "RD", "ROAD": "RD",
    "LN": "LN", "LANE": "LN",
    "WY": "WAY", "WAY": "WAY",
    "CT": "CT", "COURT": "CT",
    "PL": "PL", "PLACE": "PL",
}
DIRECTION_PREFIX = {"N", "S", "E", "W", "NORTH", "SOUTH", "EAST", "WEST"}

# Obvious typos / missing suffixes / route numbers, applied AFTER suffix standardization.
# Keep this list conservative: only fixes that are unambiguous for Temple City.
ROAD_ALIASES = {
    # Route numbers: every RT 164 / RT 19 crash geocodes to lon ~-118.0735, i.e. Rosemead Blvd.
    "RT 164": "ROSEMEAD BLVD",
    "RT 19": "ROSEMEAD BLVD",
    "ROSEMEAD AVE": "ROSEMEAD BLVD",
    "LA TUNAS BLVD": "LAS TUNAS DR",
    "LAS TUNAS": "LAS TUNAS DR",
    "LASTUNAS DR": "LAS TUNAS DR",
    "ENCINITAS AVE": "ENCINITA AVE",
    "ENICINITA AVE": "ENCINITA AVE",
    "GARABALDI AVE": "GARIBALDI AVE",
    "GARIBPLDI AVE": "GARIBALDI AVE",
    "LOWE AZUSA RD": "LOWER AZUSA RD",
    "LOWER AZUSA": "LOWER AZUSA RD",
    "LOWER AZUSA AVE": "LOWER AZUSA RD",
    "SANTA ANTIA AVE": "SANTA ANITA AVE",
    "CLOVERY AVE": "CLOVERLY AVE",
    "CAMELIA AVE": "CAMELLIA AVE",
    "DANES DR": "DAINES DR",
    "GOLDEN WEST": "GOLDEN WEST AVE",
    "GOLDENWEST AVE": "GOLDEN WEST AVE",
    "LA RUSA DR": "LA ROSA DR",
    "ROWLAND": "ROWLAND AVE",
    "PALMAL AVE": "PAL MAL AVE",
    "DAINES AVE": "DAINES DR",
}


def normalize_road(name) -> str | float:
    """Uppercase, strip, collapse whitespace, drop parentheticals and leading
    direction, standardize street-type suffix, then apply known aliases."""
    if name is None or (isinstance(name, float) and np.isnan(name)):
        return np.nan
    s = str(name).upper().strip()
    if not s or s in {"-", "- "}:
        return np.nan
    s = re.sub(r"\(.*?\)", " ", s)              # "BOGUE ST (E)", "(5600 BLOCK)"
    s = re.sub(r"[.,]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    tokens = s.split(" ")
    if len(tokens) > 2 and tokens[0] in DIRECTION_PREFIX:
        tokens = tokens[1:]
    if len(tokens) > 1 and tokens[-1] in SUFFIX_MAP:
        tokens[-1] = SUFFIX_MAP[tokens[-1]]
    s = " ".join(tokens)
    return ROAD_ALIASES.get(s, s)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _read_raw(path: Path) -> pd.DataFrame:
    """Read every column as string; empty cells -> NaN; strip whitespace."""
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    df = df.apply(lambda col: col.str.strip())
    return df.replace({"": np.nan})


def _decode(series: pd.Series, mapping: dict) -> pd.Series:
    """Map codes to labels; unknown non-null codes become 'Unknown code (X)'."""
    out = series.map(mapping)
    unknown = out.isna() & series.notna()
    out[unknown] = "Unknown code (" + series[unknown].astype(str) + ")"
    return out


def _in_bbox(lat, lon) -> pd.Series:
    return (pd.Series(lat).between(TC_BBOX["lat_min"], TC_BBOX["lat_max"])
            & pd.Series(lon).between(TC_BBOX["lon_min"], TC_BBOX["lon_max"]))


def _to_num(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series, errors="coerce")


# ---------------------------------------------------------------------------
# Loaders
# ---------------------------------------------------------------------------
def load_crashes(path: Path = CRASHES_FILE) -> pd.DataFrame:
    df = _read_raw(path)

    # --- datetime ---------------------------------------------------------
    t = df["COLLISION_TIME"].str.zfill(4)
    hh = _to_num(t.str[:2])
    mm = _to_num(t.str[2:])
    valid_time = hh.between(0, 23) & mm.between(0, 59)
    df["collision_date"] = pd.to_datetime(df["COLLISION_DATE"], errors="coerce")
    df["hour"] = hh.where(valid_time).astype("Int64")
    df["collision_datetime"] = df["collision_date"] + pd.to_timedelta(
        (hh * 60 + mm).where(valid_time), unit="min")
    df["time_valid"] = valid_time
    df["year"] = df["collision_date"].dt.year.astype("Int64")
    df["month"] = df["collision_date"].dt.month.astype("Int64")
    df["weekday"] = _decode(df["DAY_OF_WEEK"], DAY_OF_WEEK)
    df["day_of_week_num"] = _to_num(df["DAY_OF_WEEK"]).astype("Int64")  # 1=Mon..7=Sun
    df["is_weekday"] = df["day_of_week_num"].between(1, 5)

    # --- decoded codes ----------------------------------------------------
    df["collision_severity_desc"] = _decode(df["COLLISION_SEVERITY"], COLLISION_SEVERITY)
    df["pcf_viol_category_desc"] = _decode(df["PCF_VIOL_CATEGORY"], PCF_VIOL_CATEGORY)
    df["type_of_collision_desc"] = _decode(df["TYPE_OF_COLLISION"], TYPE_OF_COLLISION)
    df["ped_action_desc"] = _decode(df["PED_ACTION"], PED_ACTION)
    df["lighting_desc"] = _decode(df["LIGHTING"], LIGHTING)
    df["weather_1_desc"] = _decode(df["WEATHER_1"], WEATHER)

    # --- numeric counts ---------------------------------------------------
    for col in ["NUMBER_KILLED", "NUMBER_INJURED", "PARTY_COUNT", "COUNT_SEVERE_INJ",
                "COUNT_VISIBLE_INJ", "COUNT_COMPLAINT_PAIN", "COUNT_PED_KILLED",
                "COUNT_PED_INJURED", "COUNT_BICYCLIST_KILLED", "COUNT_BICYCLIST_INJURED"]:
        df[col.lower()] = _to_num(df[col]).fillna(0).astype(int)

    # --- flags ------------------------------------------------------------
    df["is_pedestrian"] = df["PEDESTRIAN_ACCIDENT"].eq("Y")
    df["is_bicycle"] = df["BICYCLE_ACCIDENT"].eq("Y")
    df["is_motorcycle"] = df["MOTORCYCLE_ACCIDENT"].eq("Y")
    df["is_fatal"] = df["COLLISION_SEVERITY"].eq("1")
    df["is_ksi"] = df["COLLISION_SEVERITY"].isin(["1", "2"])
    df["is_intersection"] = df["INTERSECTION"].eq("Y")
    df["is_hit_and_run"] = df["HIT_AND_RUN"].isin(["F", "M"])
    df["is_alcohol"] = df["ALCOHOL_INVOLVED"].eq("Y")

    # --- roads ------------------------------------------------------------
    df["primary_rd_clean"] = df["PRIMARY_RD"].map(normalize_road)
    df["secondary_rd_clean"] = df["SECONDARY_RD"].map(normalize_road)
    a, b = df["primary_rd_clean"].fillna(""), df["secondary_rd_clean"].fillna("")
    df["road_pair"] = [" & ".join(sorted([x, y])) if x and y else (x or y or np.nan)
                       for x, y in zip(a, b)]

    # --- coordinates ------------------------------------------------------
    px, py = _to_num(df["POINT_X"]), _to_num(df["POINT_Y"])
    la, lo = _to_num(df["LATITUDE"]), _to_num(df["LONGITUDE"])
    has_point = px.notna() & py.notna() & (px != 0) & (py != 0)
    has_latlon = la.notna() & lo.notna() & (la != 0) & (lo != 0)
    # some SWITRS exports store longitude as positive; normalize sign
    lo = lo.where(lo <= 0, -lo)
    point_in = has_point & _in_bbox(py, px)
    latlon_in = has_latlon & _in_bbox(la, lo)
    # Prefer TIMS geocode (POINT_Y/POINT_X). If it lands outside Temple City but the
    # officer-reported LATITUDE/LONGITUDE is inside, the geocode is wrong -> use lat/lon.
    use_point = has_point & (point_in | ~latlon_in)
    use_latlon = ~use_point & has_latlon
    df["lat"] = np.where(use_point, py, np.where(use_latlon, la, np.nan))
    df["lon"] = np.where(use_point, px, np.where(use_latlon, lo, np.nan))
    df["coord_source"] = np.select(
        [use_point, use_latlon & has_point, use_latlon],
        ["POINT_XY", "LATLON_geocode_outside_city", "LATLON"], "none")
    df["in_tc_bbox"] = _in_bbox(df["lat"], df["lon"])
    df["coord_outlier"] = df["lat"].notna() & ~df["in_tc_bbox"]
    return df


def load_pedestrian_crashes(path: Path = PED_FILE) -> pd.DataFrame:
    """Pedestrian-only TIMS export. Same schema as crashes, same cleaning."""
    return load_crashes(path)


def load_parties(path: Path = PARTIES_FILE) -> pd.DataFrame:
    df = _read_raw(path)
    df["party_type_desc"] = _decode(df["PARTY_TYPE"], PARTY_TYPE)
    df["move_pre_acc_desc"] = _decode(df["MOVE_PRE_ACC"], MOVE_PRE_ACC)
    age = _to_num(df["PARTY_AGE"])
    df["party_age"] = age.where(age < 998).astype("Int64")   # 998 = not stated
    df["is_at_fault"] = df["AT_FAULT"].eq("Y")
    return df


def load_victims(path: Path = VICTIMS_FILE) -> pd.DataFrame:
    df = _read_raw(path)
    df["victim_role_desc"] = _decode(df["VICTIM_ROLE"], VICTIM_ROLE)
    df["victim_injury_desc"] = _decode(df["VICTIM_DEGREE_OF_INJURY"], VICTIM_DEGREE_OF_INJURY)
    age = _to_num(df["VICTIM_AGE"])
    df["victim_age"] = age.where(age < 998).astype("Int64")  # 998/999 = not stated
    deg = df["VICTIM_DEGREE_OF_INJURY"]
    df["is_injured"] = deg.notna() & deg.ne("0")             # includes killed
    df["is_killed"] = deg.eq("1")
    df["is_serious_injury"] = deg.isin(SERIOUS_INJURY_CODES)
    df["is_ksi"] = deg.isin(KSI_INJURY_CODES)
    return df


def main() -> None:
    PROCESSED.mkdir(parents=True, exist_ok=True)
    crashes = load_crashes()
    peds = load_pedestrian_crashes()
    parties = load_parties()
    victims = load_victims()

    # mark crashes that also appear in the pedestrian-only export
    crashes["in_ped_export"] = crashes["CASE_ID"].isin(peds["CASE_ID"])

    crashes.to_parquet(PROCESSED / "crashes.parquet", index=False)
    crashes.to_csv(PROCESSED / "crashes.csv", index=False)
    parties.to_parquet(PROCESSED / "parties.parquet", index=False)
    victims.to_parquet(PROCESSED / "victims.parquet", index=False)

    print(f"crashes : {len(crashes):>5} rows -> {PROCESSED / 'crashes.parquet'} (+ .csv)")
    print(f"parties : {len(parties):>5} rows -> {PROCESSED / 'parties.parquet'}")
    print(f"victims : {len(victims):>5} rows -> {PROCESSED / 'victims.parquet'}")
    print(f"coords  : {crashes['coord_source'].value_counts().to_dict()}, "
          f"outside bbox: {int(crashes['coord_outlier'].sum())}")


if __name__ == "__main__":
    main()

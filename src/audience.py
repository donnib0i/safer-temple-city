"""Numbers for the two audiences the public site is written for: families on the walk home from
school, and older adults (and the people who look after them).

Shared by build_map.py (map panel + filters) and build_site.py (landing page) so both always
show the same figures. Everything is computed from data/processed/; nothing is typed in.

Definitions
- After school: weekdays, 3:00–5:59 PM (hours 15, 16, 17). Same window as the school report
  (outputs/schools_crash_ranking.md) and the intersection popups.
- Kids: victims aged 0–17. Older adults: victims aged 65+. Victims with no recorded age are left out.
- Hurt: a victim who was injured or killed (is_injured | is_killed).
- Walking or biking: victim role Pedestrian or Bicyclist.
- Dark: LIGHTING C, D or E (dark with or without street lights). B (dusk/dawn) is not counted as dark.
- Totals (hurt, killed, walking or biking, killed or seriously hurt) come from the whole victims file, so
  they include the 16 orphan cases that have no crash record. Time-of-day figures (after school, daytime,
  dark) can only use victims whose crash has a recorded time; their denominators are the *_timed fields.
"""
from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PROC = ROOT / "data" / "processed"

AFTER_SCHOOL_HOURS = (15, 16, 17)
KID_MAX_AGE = 17
SENIOR_MIN_AGE = 65
DARK_LIGHTING = {"C", "D", "E"}
SCHOOL_RADIUS_FT = 1320  # 1/4 mile, same as the school report


def after_school_mask(c: pd.DataFrame) -> pd.Series:
    return c["is_weekday"].astype(bool) & c["hour"].isin(AFTER_SCHOOL_HOURS)


def hurt_victims(c: pd.DataFrame, v: pd.DataFrame) -> pd.DataFrame:
    """Hurt or killed victims, with their crash's time and lighting where the crash record exists."""
    cols = ["CASE_ID", "hour", "is_weekday", "LIGHTING"]
    hv = v[v["is_injured"] | v["is_killed"]].merge(c[cols], on="CASE_ID", how="left")
    hv["timed"] = hv["hour"].notna()
    hv["is_weekday"] = hv["is_weekday"].astype("boolean").fillna(False).astype(bool)
    hv["after_school"] = hv["is_weekday"] & hv["hour"].isin(AFTER_SCHOOL_HOURS)
    hv["walk_bike"] = hv["victim_role_desc"].isin(["Pedestrian", "Bicyclist"])
    hv["dark"] = hv["LIGHTING"].astype(str).isin(DARK_LIGHTING)
    return hv


def crash_age_flags(c: pd.DataFrame, v: pd.DataFrame) -> pd.DataFrame:
    """Per crash: did it hurt a kid / an older adult? Indexed by CASE_ID."""
    hv = v[v["is_injured"] | v["is_killed"]]
    kid = set(hv.loc[hv["victim_age"] <= KID_MAX_AGE, "CASE_ID"])
    senior = set(hv.loc[hv["victim_age"] >= SENIOR_MIN_AGE, "CASE_ID"])
    return pd.DataFrame({"kid": c["CASE_ID"].isin(kid).values, "senior": c["CASE_ID"].isin(senior).values},
                        index=c["CASE_ID"].values)


def _group(g: pd.DataFrame) -> dict:
    wb = g[g["walk_bike"]]
    return dict(
        hurt=len(g), killed=int(g["is_killed"].sum()), ksi=int(g["is_ksi"].sum()),
        hurt_timed=int(g["timed"].sum()), walk_bike_timed=int(wb["timed"].sum()),
        after_school=int(g["after_school"].sum()),
        walk_bike=len(wb), walk_bike_ksi=int(wb["is_ksi"].sum()), walk_bike_killed=int(wb["is_killed"].sum()),
        walk_bike_after_school=int(wb["after_school"].sum()),
        walk_bike_daytime=int(wb["hour"].between(7, 14).sum()),  # 7:00 AM – 2:59 PM
        walk_bike_dark=int(wb["dark"].sum()),
        weekday_by_hour=g[g["is_weekday"]]["hour"].astype(int).value_counts().reindex(range(24), fill_value=0).astype(int).tolist(),
    )


def school_hotspots(counts: pd.DataFrame, n: int = 5) -> list[dict]:
    """Intersections within 1/4 mile of a school, ranked by weekday 3–6 PM crashes."""
    p = PROC / "schools.parquet"
    if not p.exists():
        return []
    s = pd.read_parquet(p)
    s = s[s["lat"].notna() & s["name"].notna()]
    sg = gpd.GeoDataFrame(s[["name"]].rename(columns={"name": "school"}), geometry=gpd.points_from_xy(s["lon"], s["lat"]), crs=4326).to_crs(2229)
    k = counts[counts["crashes_wkday_3_6pm"] > 0]
    kg = gpd.GeoDataFrame(k[["intersection_id", "name", "crashes_wkday_3_6pm", "crashes_total", "crashes_ped", "crashes_bike"]],
                          geometry=gpd.points_from_xy(k["lon"], k["lat"]), crs=4326).to_crs(2229)
    near = gpd.sjoin_nearest(kg, sg, how="inner", max_distance=SCHOOL_RADIUS_FT, distance_col="school_ft")
    near = (near.sort_values("school_ft").drop_duplicates("intersection_id")
            .sort_values(["crashes_wkday_3_6pm", "crashes_total"], ascending=False).head(n))
    return [dict(name=r["name"], after_school=int(r["crashes_wkday_3_6pm"]), total=int(r["crashes_total"]),
                 school=r["school"], school_ft=int(round(r["school_ft"], -1))) for _, r in near.iterrows()]


def audience_stats(c: pd.DataFrame, v: pd.DataFrame, counts: pd.DataFrame | None = None) -> dict:
    asm = after_school_mask(c)
    wd = c[c["is_weekday"].astype(bool)]
    by_hour = wd["hour"].value_counts().reindex(range(24), fill_value=0).astype(int)
    windows = {h: int(by_hour[h:h + 3].sum()) for h in range(22)}  # 3-hour windows, no wrap past midnight
    best = max(windows, key=windows.get)
    assert best == AFTER_SCHOOL_HOURS[0], f"busiest weekday 3-hour window now starts at {best}:00, not 3 PM"

    hv = hurt_victims(c, v)
    kids = _group(hv[hv["victim_age"] <= KID_MAX_AGE])
    seniors = _group(hv[hv["victim_age"] >= SENIOR_MIN_AGE])
    kid_peak = max(range(24), key=lambda h: kids["weekday_by_hour"][h])
    out = dict(
        n=len(c), after_school=int(asm.sum()), after_school_ksi=int((asm & c["is_ksi"]).sum()),
        after_school_ped_bike=int((asm & (c["is_pedestrian"] | c["is_bicycle"])).sum()),
        week_hours=len(AFTER_SCHOOL_HOURS) * 5, weekday_by_hour=by_hour.tolist(),
        # busiest 3 hours that don't overlap 3-6 PM
        next_window=max(((h, n) for h, n in windows.items() if h + 2 < AFTER_SCHOOL_HOURS[0] or h > AFTER_SCHOOL_HOURS[-1]),
                        key=lambda t: t[1]),
        kids=kids, seniors=seniors, kid_peak_hour=kid_peak,
        all_walk_bike_ksi_pct=float(hv[hv["walk_bike"]]["is_ksi"].mean()),
    )
    if counts is not None:
        out["hotspots"] = school_hotspots(counts)
    return out


def pct(a, b, d=0) -> str:
    return f"{100 * a / b:.{d}f}%" if b else "–"


def hour_label(h: int) -> str:
    return f"{(h % 12) or 12} {'AM' if h < 12 else 'PM'}"


if __name__ == "__main__":
    c = pd.read_parquet(PROC / "crashes.parquet")
    v = pd.read_parquet(PROC / "victims.parquet")
    counts = pd.read_parquet(PROC / "intersection_crash_counts.parquet")
    s = audience_stats(c, v, counts)
    for k, val in s.items():
        print(k, val)

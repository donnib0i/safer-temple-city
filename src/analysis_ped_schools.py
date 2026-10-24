"""Pedestrian intersection ranking + crashes near schools (Safer Temple City).

Part A  (roadmap master checklist: "TIMS pedestrian-only ranking")
    Rank intersections by pedestrian crashes using the existing 250 ft crash -> intersection
    assignment (crashes_matched.parquet, built by src/match.py). Also lists the pedestrian
    crashes that matched no intersection (midblock / outside the study area).
Part B  (Project 2, step 1: "rank schools by nearby crashes, especially 3 to 6 PM")
    For every school with use_in_metrics, count crashes within 500 ft and 0.25 mi of the
    CDE school point, measured in EPSG:2229 (US survey feet).

Inputs  (data/processed/): crashes, crashes_matched, intersections, intersection_crash_counts,
                           victims, schools (parquet), temple_city_boundary.geojson
Outputs (data/processed/): pedestrian_ranking.csv, pedestrian_unmatched.csv,
                           schools_crash_ranking.csv
        (outputs/)       : pedestrian_ranking.md, schools_crash_ranking.md

Run:  .venv/bin/python src/analysis_ped_schools.py   (exit code 1 if a reconciliation fails)

Definitions (same as the rest of the pipeline)
    pedestrian crash   PEDESTRIAN_ACCIDENT = Y (is_pedestrian); 108 crashes
    KSI crash          COLLISION_SEVERITY 1 or 2 (is_ksi on the crash)
    injured victim     VICTIM_DEGREE_OF_INJURY != 0 (killed included); ages 998/999 = unknown
    pedestrian victim  VICTIM_ROLE = 3
    dark               LIGHTING C / D / E (dark with, without, or with broken street lights)
    driver failed to yield   PCF_VIOLATION 21950 (CVC: yield to pedestrian in crosswalk)
    school-commute window    weekday (Mon-Fri) and hour 7-8 (7:00-8:59 AM) or 14-15
                             (2:00-3:59 PM); after-school window = weekday hour 15-17 (3-6 PM)
"""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / "data" / "processed"
OUTPUTS = ROOT / "outputs"

CRS_FT = "EPSG:2229"
NEAR_FT = 500.0
LOWER_BOUND_SHARE = 0.9  # flag schools whose 1/4-mi circle is < 90% inside Temple City (counts = lower bound)
QMI_FT = 1320.0  # 0.25 mile
ORPHAN_PED_CASES = ["84902498", "9567462"]
EXPECTED = {"crashes": 1057, "ped": 108, "ped_matched": 96, "ped_ksi": 23, "ped_fatal": 2,
            "ped_ped_action_B": 73, "ped_21950": 68}
DARK = {"C", "D", "E"}
COMMUTE_HOURS = {7, 8, 14, 15}
AFTER_SCHOOL_HOURS = {15, 16, 17}

PED_ACTION_GROUPS = {"B": "xwalk_at_int", "C": "xwalk_not_at_int", "D": "not_in_xwalk"}


# --------------------------------------------------------------------------- formatting
def n(x) -> str:
    return f"{int(x):,}"


def pct(a, b) -> str:
    return "–" if not b else f"{100 * a / b:.1f}%"


def md_table(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    out = ["| " + " | ".join(cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    for _, r in df.iterrows():
        out.append("| " + " | ".join(str(r[c]) for c in cols) + " |")
    return "\n".join(out)


def title(s) -> str:
    """LAS TUNAS DR & ROSEMEAD BLVD -> Las Tunas Dr & Rosemead Blvd."""
    if s is None or (isinstance(s, float) and np.isnan(s)):
        return "–"
    return " ".join(w if w in {"&", "/"} else w.capitalize() for w in str(s).split())


# --------------------------------------------------------------------------- load
def load():
    c = pd.read_parquet(PROCESSED / "crashes.parquet")
    m = pd.read_parquet(PROCESSED / "crashes_matched.parquet")
    v = pd.read_parquet(PROCESSED / "victims.parquet")
    ints = pd.read_parquet(PROCESSED / "intersections.parquet")
    counts = pd.read_parquet(PROCESSED / "intersection_crash_counts.parquet")
    schools = gpd.read_parquet(PROCESSED / "schools.parquet")
    boundary = gpd.read_file(PROCESSED / "temple_city_boundary.geojson").to_crs(CRS_FT)
    c = c.merge(m[["CASE_ID", "intersection_id", "dist_ft", "match_method", "x_ft", "y_ft"]],
                on="CASE_ID", how="left", validate="1:1")
    c["is_dark"] = c["LIGHTING"].isin(DARK)
    c["is_21950"] = c["PCF_VIOLATION"].eq("21950")
    hr = c["hour"].astype("float")
    wk = c["is_weekday"].fillna(False).astype(bool)
    c["wk_commute"] = wk & hr.isin(COMMUTE_HOURS)
    c["wk_3_6pm"] = wk & hr.isin(AFTER_SCHOOL_HOURS)
    c["is_ped_or_bike"] = c["is_pedestrian"] | c["is_bicycle"]
    inj = v[v["is_injured"]].copy()  # drop degree 0 (not injured)
    return c, v, inj, ints, counts, schools, boundary


# --------------------------------------------------------------------------- part A
def ped_ranking(c, inj, ints, counts):
    ped = c[c["is_pedestrian"]].copy()
    pm = ped[ped["intersection_id"].notna()]
    pv = inj[(inj["VICTIM_ROLE"] == "3") & inj["CASE_ID"].isin(pm["CASE_ID"])].merge(
        pm[["CASE_ID", "intersection_id"]], on="CASE_ID")

    g = pm.groupby("intersection_id")
    r = pd.DataFrame({
        "ped_crashes": g.size(),
        "ped_ksi_crashes": g["is_ksi"].sum(),
        "ped_fatal_crashes": g["is_fatal"].sum(),
        "dark": g["is_dark"].sum(),
        "pcf_21950": g["is_21950"].sum(),
        "xwalk_at_int": g["PED_ACTION"].apply(lambda s: (s == "B").sum()),
        "xwalk_not_at_int": g["PED_ACTION"].apply(lambda s: (s == "C").sum()),
        "not_in_xwalk": g["PED_ACTION"].apply(lambda s: (s == "D").sum()),
        "ped_action_other": g["PED_ACTION"].apply(lambda s: (~s.isin(["B", "C", "D"])).sum()),
        "wk_3_6pm": g["wk_3_6pm"].sum(),
        "years": g["year"].apply(lambda s: ", ".join(str(int(y)) for y in sorted(s))),
    })
    gv = pv.groupby("intersection_id")
    r["ped_victims_injured_killed"] = gv.size()
    r["ped_victims_killed"] = gv["is_killed"].sum()
    r["ped_victims_ksi"] = gv["is_ksi"].sum()
    r["ped_victims_age_le14"] = gv["victim_age"].apply(lambda s: (s <= 14).sum())
    r["ped_victims_age_65plus"] = gv["victim_age"].apply(lambda s: (s >= 65).sum())
    r["ped_victims_age_unknown"] = gv["victim_age"].apply(lambda s: s.isna().sum())
    r = r.fillna(0)
    for col in r.columns.drop("years"):
        r[col] = r[col].astype(int)
    r["dark_share"] = (r["dark"] / r["ped_crashes"]).round(3)
    r["pcf_21950_share"] = (r["pcf_21950"] / r["ped_crashes"]).round(3)
    r = r.reset_index().merge(
        ints[["intersection_id", "name", "signalized", "marked_crosswalks", "crossings_nearby",
              "max_lanes", "max_speed_mph", "in_city", "lat", "lon"]], on="intersection_id", how="left")
    r = r.merge(counts[["intersection_id", "crashes_total"]], on="intersection_id", how="left")
    r = r.sort_values(["ped_crashes", "ped_ksi_crashes", "ped_victims_injured_killed", "crashes_total"],
                      ascending=False).reset_index(drop=True)
    r.insert(0, "rank", r["ped_crashes"].rank(method="min", ascending=False).astype(int))
    return ped, pm, pv, r


def nearest_intersections(pts: pd.DataFrame, ints: pd.DataFrame) -> pd.DataFrame:
    el = ints[ints["in_city"] | ints["on_boundary"]]
    xy = el[["x_ft", "y_ft"]].to_numpy()
    rows = []
    for _, p in pts.iterrows():
        d = np.hypot(xy[:, 0] - p["x_ft"], xy[:, 1] - p["y_ft"])
        i = int(np.argmin(d))
        rows.append((p["CASE_ID"], el.iloc[i]["name"], float(d[i])))
    return pd.DataFrame(rows, columns=["CASE_ID", "nearest_intersection", "nearest_int_ft"])


CORRIDORS = ["LAS TUNAS", "ROSEMEAD", "TEMPLE CITY BLVD", "BALDWIN", "LOWER AZUSA", "BROADWAY",
             "LONGDEN", "LIVE OAK", "GOLDEN WEST", "ENCINITA", "OLIVE"]


def corridor_table(c, ped):
    rows = []
    for k in CORRIDORS:
        on = lambda d: d["primary_rd_clean"].fillna("").str.contains(k) | d["secondary_rd_clean"].fillna("").str.contains(k)
        p, a = ped[on(ped)], c[on(c)]
        rows.append((k, len(p), int(p["is_ksi"].sum()), int(p["intersection_id"].isna().sum()), len(a)))
    t = pd.DataFrame(rows, columns=["key", "ped", "ped_ksi", "ped_midblock", "all"])
    return t.sort_values(["ped", "ped_ksi"], ascending=False).reset_index(drop=True)


def checks_line(checks, what) -> str:
    """One-line summary of the reconciliation checks (full detail prints to the console)."""
    failed = [r[0] for r in checks if r[3] != "PASS"]
    s = f"**Checks:** {len(checks) - len(failed)} of {len(checks)} reconciliation checks pass"
    return s + (f"; FAILED: {'; '.join(failed)}." if failed else
                f" ({what}; details print when the script runs).")


def write_ped_md(c, ped, pm, pv, r, um, inj, checks, ints):
    tot, matched = len(ped), len(pm)
    ksi_all = int(c["is_ksi"].sum())
    ped_ksi = int(ped["is_ksi"].sum())
    ped_fatal = int(ped["is_fatal"].sum())
    n_ints = len(r)
    sig_ped = int(r.loc[r["signalized"], "ped_crashes"].sum())
    elig = ints[ints["in_city"] | ints["on_boundary"]]  # the intersections a crash can be assigned to
    n_sig_elig = int(elig["signalized"].sum())
    pv_all = inj[(inj["VICTIM_ROLE"] == "3") & inj["CASE_ID"].isin(ped["CASE_ID"])]
    kids_all, old_all = int((pv_all["victim_age"] <= 14).sum()), int((pv_all["victim_age"] >= 65).sum())
    dark_all, b_all, y_all = int(ped["is_dark"].sum()), int((ped["PED_ACTION"] == "B").sum()), int(ped["is_21950"].sum())
    cor = corridor_table(c, ped)
    ksi_ints = int((r["ped_ksi_crashes"] > 0).sum())
    ksi_max = int(r["ped_ksi_crashes"].max())
    ksi_mid = int(um["is_ksi"].sum())
    ksi_unsig = int(((r["ped_ksi_crashes"] > 0) & ~r["signalized"]).sum())
    nout = int((~um["in_city_pt"]).sum())

    def word(k):  # "none" / "one" / "more than one" phrasing for the max-per-intersection claim
        return {1: "none had more than one"}.get(k, f"the most at one intersection was {k}")

    # --- intersection table: every intersection with 2+ pedestrian crashes or any KSI
    keep = r[(r["ped_crashes"] >= 2) | (r["ped_ksi_crashes"] > 0)].copy()
    n_rest = n_ints - len(keep)
    t = pd.DataFrame({
        "Rank": keep["rank"],
        "Intersection": keep["name"].map(title),
        "Ped crashes": keep["ped_crashes"].map(n),
        "Killed or severe": [f"{k:,} ({f:,} fatal)" if f else f"{k:,}"
                             for k, f in zip(keep["ped_ksi_crashes"], keep["ped_fatal_crashes"])],
        "Victims 65+": keep["ped_victims_age_65plus"].map(n),
        "Victims ≤14": keep["ped_victims_age_le14"].map(n),
        "Dark": keep["dark"].map(n),
        "Driver failed to yield": keep["pcf_21950"].map(n),
        "Signal": keep["signalized"].map({True: "Yes", False: "No"}),
        "Marked crosswalks (OSM)": keep["marked_crosswalks"].map(n),
    })

    # --- corridor table
    ct = pd.DataFrame({"Corridor": cor["key"].map(title),
                       "Ped crashes": cor["ped"].map(n),
                       "Killed or severe": cor["ped_ksi"].map(n),
                       "All crashes": cor["all"].map(n),
                       "Ped share": [pct(a, b) for a, b in zip(cor["ped"], cor["all"])]})

    # --- crashes not at an intersection
    u = um.sort_values("collision_date").copy()
    off = [("at intersection" if str(d).strip() in {".00", "0", "0.00"} else f"{float(d):,.0f} ft {dr}".strip())
           for d, dr in zip(u["DISTANCE"], u["DIRECTION"].fillna(""))]
    ut = pd.DataFrame({
        "Case ID": u["CASE_ID"],
        "Date": pd.to_datetime(u["collision_date"]).dt.strftime("%Y-%m-%d"),
        "Reported location": [f"{title(a)} / {title(b)} ({o})" for a, b, o in
                              zip(u["primary_rd_clean"], u["secondary_rd_clean"], off)],
        "Severity": u["collision_severity_desc"],
        "Pedestrian action": u["ped_action_desc"],
        "Map point in city": u["in_city_pt"].map({True: "Yes", False: "No ‡"}),
    })

    L = []
    L.append("# Pedestrian Crashes by Intersection")
    L.append("")
    L.append(f"*Temple City, CA · reported injury crashes, Jan 2015 – Jun 2026 (UC Berkeley TIMS / SWITRS) · "
             f"generated by `src/analysis_ped_schools.py` on {datetime.now():%Y-%m-%d}*")
    L.append("")
    L.append("## Key findings")
    L.append("")
    L.append(f"- **Pedestrian crashes are far more severe than average.** {n(tot)} crashes involved a pedestrian. {n(ped_ksi)} of them "
             f"({pct(ped_ksi, tot)}, including {n(ped_fatal)} fatal) killed or seriously injured someone (KSI), compared with "
             f"{pct(ksi_all, len(c))} of all {n(len(c))} crashes. That is about "
             f"{(ped_ksi / tot) / (ksi_all / len(c)):.0f} times the rate.")
    L.append(f"- **Severe pedestrian crashes are spread out.** The {n(ped_ksi)} KSI crashes happened at {n(ksi_ints)} different "
             f"intersections ({word(ksi_max)}) plus {n(ksi_mid)} away from any intersection. {n(ksi_unsig)} of the "
             f"{n(ksi_ints)} intersections have no signal. This points to citywide (systemic) crossing treatments rather "
             f"than a single hot-spot fix.")
    c1, c2 = cor.iloc[0], cor.iloc[1]
    top_ksi = cor.sort_values("ped_ksi", ascending=False).iloc[0]
    r1 = r.iloc[0]
    L.append(f"- **{title(c1['key'])} and {title(c2['key'])} lead.** {title(c1['key'])} has {n(c1['ped'])} pedestrian crashes and "
             f"{title(c2['key'])} has {n(c2['ped'])}; {title(top_ksi['key'])} has the most KSI ({n(top_ksi['ped_ksi'])}). "
             f"The top intersection is {title(r1['name'])} ({n(r1['ped_crashes'])} pedestrian crashes, "
             f"{n(r1['ped_ksi_crashes'])} KSI).")
    L.append(f"- **Most happen at signals.** {n(sig_ped)} of the {n(matched)} pedestrian crashes at intersections "
             f"({pct(sig_ped, matched)}) were at signalized intersections, though only {n(n_sig_elig)} of the "
             f"{n(len(elig))} intersections in the study ({pct(n_sig_elig, len(elig))}) have signals.")
    L.append(f"- **Drivers failing to yield is the top cause.** It was the primary factor in {n(y_all)} crashes "
             f"({pct(y_all, tot)}). In {n(b_all)} ({pct(b_all, tot)}) the pedestrian was in a crosswalk at an intersection. "
             f"{n(dark_all)} ({pct(dark_all, tot)}) happened after dark. Of {n(len(pv_all))} pedestrians hurt or killed, "
             f"{n(old_all)} ({pct(old_all, len(pv_all))}) were 65 or older and {n(kids_all)} ({pct(kids_all, len(pv_all))}) "
             f"were 14 or younger.")
    L.append("")
    L.append("## Pedestrian crashes by corridor")
    L.append("")
    L.append(f"A crash at the corner of two corridors counts for both, so rows add up to more than {n(tot)}. Rosemead Blvd "
             "includes records coded RT 164 or RT 19 (its route numbers; it is still signed SR-19, but the Temple City "
             "segment has been a city street since 2008).")
    L.append("")
    L.append(md_table(ct))
    L.append("")
    L.append("## Intersections with 2+ pedestrian crashes or any killed/severe crash")
    L.append("")
    L.append(f"{n(matched)} of the {n(tot)} pedestrian crashes ({pct(matched, tot)}) were within 250 ft of an intersection, "
             f"spread over {n(n_ints)} intersections. The table shows {n(len(keep))} of them. The other {n(n_rest)} each had one "
             "pedestrian crash with no death or severe injury; all {0} are in `data/processed/pedestrian_ranking.csv`. "
             "Tied intersections share a rank. Victim columns count pedestrians hurt or killed. *Marked crosswalks* is the "
             "number OpenStreetMap shows within 100 ft. **0 can mean they are not mapped, not that none exist.**"
             .format(n(n_ints)))
    L.append("")
    L.append(md_table(t))
    L.append("")
    L.append(f"## Pedestrian crashes not at an intersection ({n(len(um))})")
    L.append("")
    L.append("No intersection within 250 ft of the crash's map point. The distance in *Reported location* is the "
             "officer's distance from the cross street.")
    L.append("")
    L.append(md_table(ut))
    L.append("")
    far = um[~um["in_city_pt"] & (um["nearest_int_ft"] > 2000)]
    far_names = " and ".join(sorted({f"{title(a)} / {title(b)}" for a, b in zip(far["primary_rd_clean"], far["secondary_rd_clean"])}))
    L.append(f"‡ {n(nout)} map points fall outside the city line, though every record is coded to Temple City. "
             f"{far_names} are about 2,000 ft or more outside, so treat those locations as unverified"
             + (f" (this includes {n(far['is_ksi'].sum())} of the {n(ksi_mid)} KSI crashes above)." if far["is_ksi"].any() else "."))
    L.append("")
    L.append("**Two more pedestrian cases cannot be mapped.** Case 84902498 (2025, pedestrian aged 80, killed) and case "
             "9567462 (2023, pedestrian aged 67, minor injury) are in the TIMS victim file but not the crash file, so they "
             f"have no location and are not counted above. Including them, there are {n(tot + 2)} pedestrian cases.")
    L.append("")
    L.append("## Method and limitations")
    L.append("")
    L.append("- **Data:** reported injury crashes only (no property-damage-only crashes or near misses), 2015 through June "
             "2026. The pedestrian set is the TIMS pedestrian export (PEDESTRIAN_ACCIDENT = Y).")
    L.append("- **Location:** each crash is counted once, at the intersection `src/match.py` assigned (nearest within "
             "250 ft, or a slightly farther one when both road names match). TIMS's own ranking can count a crash at more "
             "than one intersection.")
    L.append("- **Codes:** KSI = COLLISION_SEVERITY 1 or 2. Driver failed to yield = PCF_VIOLATION 21950. In crosswalk at "
             "intersection = PED_ACTION B. Dark = LIGHTING C, D or E. Pedestrian victim = VICTIM_ROLE 3 with any injury; "
             "unknown ages (998/999) are left out.")
    L.append("- **Small numbers:** most intersections have 1 or 2 pedestrian crashes in 11.5 years, so a one-crash "
             "difference in rank means little. Use the ranking with the severity and crossing context, not on its own.")
    L.append("- **No exposure data:** these are counts, not rates. A busy downtown crossing and a quiet corner are compared "
             "on raw counts.")
    L.append("- **Signals and crosswalks** come from OpenStreetMap (2026) and may not match conditions when a crash happened.")
    L.append("")
    L.append(checks_line(checks, "crash, KSI and victim counts tie to the TIMS exports and to `intersection_crash_counts`"))
    L.append("")
    (OUTPUTS / "pedestrian_ranking.md").write_text("\n".join(L))


# --------------------------------------------------------------------------- part B
def school_counts(c, inj, ints, counts, schools, boundary):
    s = schools[schools["use_in_metrics"].astype(bool)].copy().reset_index(drop=True)
    city = boundary.geometry.union_all()
    cx, cy = c["x_ft"].to_numpy(), c["y_ft"].to_numpy()
    ix, iy = ints["x_ft"].to_numpy(), ints["y_ft"].to_numpy()
    cnt = counts.set_index("intersection_id")
    inj_by_case = inj.groupby("CASE_ID")["victim_age"].agg(list)
    rows = []
    for _, sc in s.iterrows():
        d = np.hypot(cx - sc["x_ft"], cy - sc["y_ft"])
        rec = {"source_id": sc["source_id"], "name": sc["name"], "school_type": sc["school_type"],
               "category": sc["category"], "grades": f"{sc['grade_low']}–{sc['grade_high']}",
               "enrollment": sc["enrollment"], "district": sc["district"], "address": sc["address"],
               "in_city": bool(sc["in_city"]), "x_ft": sc["x_ft"], "y_ft": sc["y_ft"]}
        circ = gpd.GeoSeries.from_xy([sc["x_ft"]], [sc["y_ft"]], crs=CRS_FT).buffer(QMI_FT).iloc[0]
        rec["qmi_area_in_city"] = round(circ.intersection(city).area / circ.area, 3)
        for tag, R in (("500ft", NEAR_FT), ("qmi", QMI_FT)):
            w = c[d <= R]
            rec[f"crashes_{tag}"] = len(w)
            rec[f"ksi_{tag}"] = int(w["is_ksi"].sum())
            rec[f"fatal_{tag}"] = int(w["is_fatal"].sum())
            rec[f"ped_bike_{tag}"] = int(w["is_ped_or_bike"].sum())
            rec[f"ped_{tag}"] = int(w["is_pedestrian"].sum())
            rec[f"bike_{tag}"] = int(w["is_bicycle"].sum())
            rec[f"commute_{tag}"] = int(w["wk_commute"].sum())
            rec[f"wk_3_6pm_{tag}"] = int(w["wk_3_6pm"].sum())
            if tag == "qmi":
                ages = pd.Series([a for lst in inj_by_case.reindex(w["CASE_ID"]).dropna() for a in lst], dtype="Float64")
                rec["victims_5_17_qmi"] = int(ages.between(5, 17).sum())
                rec["victims_le14_qmi"] = int((ages <= 14).sum())
                kid_cases = w[w["CASE_ID"].isin(inj[inj["victim_age"] <= 17]["CASE_ID"])]
                rec["ped_bike_victims_le17_qmi"] = int(inj[inj["CASE_ID"].isin(w["CASE_ID"]) &
                                                         inj["VICTIM_ROLE"].isin(["3", "4"]) &
                                                         (inj["victim_age"] <= 17)].shape[0])
                rec["crashes_with_victim_le17_qmi"] = len(kid_cases)
        di = np.hypot(ix - sc["x_ft"], iy - sc["y_ft"])
        near = ints[di <= QMI_FT][["intersection_id", "name"]].copy()
        near["dist"] = di[di <= QMI_FT]
        near = near.join(cnt[["crashes_total", "crashes_ksi", "crashes_ped", "crashes_wkday_3_6pm"]], on="intersection_id")
        near = near[near["crashes_total"] > 0].sort_values(["crashes_total", "crashes_ksi", "dist"],
                                                             ascending=[False, False, True]).head(3)
        rec["top3_intersections"] = "; ".join(
            f"{title(x.name)} ({x.crashes_total:,}, {x.dist:,.0f} ft)" for x in near.itertuples())
        rec["nearest_intersection"] = title(ints.iloc[int(np.argmin(di))]["name"])
        rec["nearest_int_ft"] = round(float(di.min()), 0)
        rows.append(rec)
    out = pd.DataFrame(rows)
    # same CDE point -> identical counts; group them into one site for ranking
    out["site_key"] = out["x_ft"].round(0).astype(str) + "," + out["y_ft"].round(0).astype(str)
    out = out.sort_values(["crashes_qmi", "ksi_qmi", "wk_3_6pm_qmi"], ascending=False).reset_index(drop=True)
    site_rank = out.drop_duplicates("site_key")[["site_key", "crashes_qmi"]].copy()
    site_rank["rank_all_qmi"] = site_rank["crashes_qmi"].rank(method="min", ascending=False).astype(int)
    out = out.merge(site_rank[["site_key", "rank_all_qmi"]], on="site_key")
    site_rank2 = out.drop_duplicates("site_key")[["site_key", "wk_3_6pm_qmi"]].copy()
    site_rank2["rank_3_6pm_qmi"] = site_rank2["wk_3_6pm_qmi"].rank(method="min", ascending=False).astype(int)
    out = out.merge(site_rank2[["site_key", "rank_3_6pm_qmi"]], on="site_key")
    return out, s


def write_school_md(c, sc, s_all, checks):
    # one row per physical site for display (co-located schools share one CDE point)
    g = sc.groupby("site_key", sort=False)
    disp = g.first().reset_index()
    disp["name"] = g["name"].apply(lambda x: " / ".join(x)).values
    sc = sc.assign(type_lbl=np.where(sc["category"].eq("K-12 private"), "Private", sc["school_type"]))
    g = sc.groupby("site_key", sort=False)
    disp["type_txt"] = g["type_lbl"].apply(lambda x: " / ".join(dict.fromkeys(x))).values
    disp["enroll_txt"] = g["enrollment"].apply(
        lambda x: " + ".join(f"{int(e):,}" for e in x if pd.notna(e)) or "–").values
    disp["enroll_sum"] = g["enrollment"].sum().values
    disp = disp.sort_values(["rank_all_qmi", "ksi_qmi", "wk_3_6pm_qmi"], ascending=[True, False, False]).reset_index(drop=True)
    n_sites = len(disp)
    lb = disp["qmi_area_in_city"] < LOWER_BOUND_SHARE
    nlb = int(lb.sum())

    t = pd.DataFrame({
        "Rank": disp["rank_all_qmi"],
        "School": [f"{nm}{' †' if b else ''}" for nm, b in zip(disp["name"], lb)],
        "Type": disp["type_txt"],
        "Enrollment": disp["enroll_txt"],
        "Circle in city": [f"{100 * a:.0f}%" if a >= 0.1 else f"{100 * a:.1f}%" for a in disp["qmi_area_in_city"]],
        "Crashes ≤500 ft": disp["crashes_500ft"].map(n),
        "Crashes ≤¼ mi": disp["crashes_qmi"].map(n),
        "Killed or severe": disp["ksi_qmi"].map(n),
        "Ped + bike": disp["ped_bike_qmi"].map(n),
        "Weekday 3–6 PM": disp["wk_3_6pm_qmi"].map(n),
        "Victims ≤14": disp["victims_le14_qmi"].map(n),
    })
    t3d = disp[disp["top3_intersections"].astype(bool)]
    t3 = pd.DataFrame({"School": t3d["name"],
                       "Highest-crash intersections within ¼ mi (crashes, distance)": t3d["top3_intersections"]})
    no_int = disp.loc[~disp["top3_intersections"].astype(bool), "name"].tolist()

    top = disp.iloc[0]
    k8 = disp[disp["category"].eq("K-12 public") & disp["school_type"].isin(["Elementary", "Middle"])]
    k8_top = k8.sort_values(["crashes_qmi", "ksi_qmi"], ascending=False).iloc[0]
    k8_kid = k8.sort_values(["victims_le14_qmi", "crashes_qmi"], ascending=False).iloc[0]
    k8_36 = k8.sort_values(["wk_3_6pm_qmi", "crashes_qmi"], ascending=False).iloc[0]
    d5 = disp.sort_values(["crashes_500ft", "ksi_500ft"], ascending=False).head(4)
    any_qmi = (np.hypot(c["x_ft"].to_numpy()[:, None] - disp["x_ft"].to_numpy()[None, :],
                        c["y_ft"].to_numpy()[:, None] - disp["y_ft"].to_numpy()[None, :]) <= QMI_FT).any(axis=1)
    cz = c[any_qmi]
    tot36 = int(c["wk_3_6pm"].sum())
    n_excl = int((~s_all["use_in_metrics"].astype(bool)).sum())

    k8_line = (f"- **Public elementary and middle schools:** {k8_top['name']} has the most crashes within ¼ mile "
               f"({n(k8_top['crashes_qmi'])}, {n(k8_top['ksi_qmi'])} killed or severe)")
    k8_line += (f" and the most on weekdays 3–6 PM ({n(k8_36['wk_3_6pm_qmi'])})." if k8_36["name"] == k8_top["name"] else
                f". {k8_36['name']} has the most on weekdays 3–6 PM ({n(k8_36['wk_3_6pm_qmi'])}).")
    k8_line += f" {k8_kid['name']} has the most victims aged 14 or younger ({n(k8_kid['victims_le14_qmi'])})."

    L = []
    L.append("# Crashes Near Schools")
    L.append("")
    L.append(f"*Temple City, CA · reported injury crashes, Jan 2015 – Jun 2026 (UC Berkeley TIMS / SWITRS) · "
             f"generated by `src/analysis_ped_schools.py` on {datetime.now():%Y-%m-%d}*")
    L.append("")
    L.append("## Key findings")
    L.append("")
    L.append(f"- **{pct(len(cz), len(c))} of crashes are near a school.** {n(len(cz))} of {n(len(c))} crashes happened within "
             f"¼ mile of at least one of the {n(n_sites)} school sites, including {n(cz['is_ksi'].sum())} of "
             f"{n(c['is_ksi'].sum())} killed-or-severe crashes and {n(cz['is_pedestrian'].sum())} of "
             f"{n(c['is_pedestrian'].sum())} pedestrian crashes.")
    head = ("The site with the most is near Las Tunas Dr." if "LAS TUNAS" in top["nearest_intersection"].upper()
            else "One site has the most.")
    L.append(f"- **{head}** {top['name']} ({top['address'].split(',')[0]}, about "
             f"{top['nearest_int_ft']:,.0f} ft from {top['nearest_intersection']}) has {n(top['crashes_qmi'])} crashes within ¼ mile, "
             f"{n(top['ksi_qmi'])} killed or severe and {n(top['wk_3_6pm_qmi'])} on weekdays 3–6 PM. With only "
             f"{n(top['enroll_sum'])} students combined, the count mostly reflects the busy streets around it, not student trips.")
    L.append(k8_line)
    L.append("- **Right next to the school (within 500 ft):** "
             + ", ".join(f"{x.name} {n(x.crashes_500ft)}" for x in d5.itertuples()) + ".")
    L.append(f"- **{n(nlb)} of {n(n_sites)} sites (marked †) are undercounted.** Less than 90% of their ¼-mile circle is "
             "inside Temple City, and the crash data covers Temple City only. Their counts are minimums and should not "
             "be compared directly with schools fully inside the city.")
    L.append("")
    L.append(f"## Schools ranked by crashes within ¼ mile ({n(n_sites)} sites, {n(len(sc))} schools)")
    L.append("")
    L.append("All columns after *Crashes ≤500 ft* count crashes within ¼ mile (1,320 ft). *Circle in city* is the share "
             "of the ¼-mile circle inside Temple City. *Victims ≤14* counts anyone aged 14 or younger who was hurt or "
             f"killed (driver, passenger, pedestrian or bicyclist). Citywide, {n(tot36)} of {n(len(c))} crashes "
             f"({pct(tot36, len(c))}) were on weekdays 3–6 PM.")
    L.append("")
    L.append(md_table(t))
    L.append("")
    L.append("† Less than 90% of the circle is inside Temple City, so the count is a minimum.")
    L.append("")
    L.append("## Highest-crash intersections near each school")
    L.append("")
    L.append("Intersections within ¼ mile of the school, by total crashes 2015–2026 (same counts as "
             "`outputs/top_intersections.md`).")
    L.append("")
    L.append(md_table(t3))
    L.append("")
    if no_int:
        L.append(f"No intersection within ¼ mile has a recorded crash for: {', '.join(no_int)}.")
        L.append("")
    L.append("## Method and limitations")
    L.append("")
    L.append(f"- **Schools:** {n(len(sc))} public (CDE 2025-26) and private (CDE 2024-25) schools within ¼ mile of the "
             f"city. {n_excl} records are left out: a homeschool program and 2 unverified OpenStreetMap-only schools. "
             "Temple City Alternative and Dr. Doug Sears Learning Center share one address, so they are one site.")
    L.append("- **Distance is to the school's address point, not its campus edge or gates.** On large campuses such as "
             "Temple City High and Oak Avenue Intermediate, a crash at a far gate can be more than 500 ft from the point. "
             "A crash near two schools counts for both.")
    L.append("- **Times:** weekday = Monday–Friday. 3–6 PM = 3:00–5:59 PM. There is no school calendar, so summer and "
             "holiday weekdays are included.")
    L.append("- **Victim ages are not linked to the school.** A child hurt near a school was not necessarily a student "
             "there or on the way to school.")
    L.append("- **Out-of-city crashes are missing.** The data is filtered to Temple City, so crashes in Arcadia, San "
             "Gabriel, Rosemead or El Monte near schools there are not counted (the † sites).")
    L.append("- **No exposure data** (walking counts, traffic volume), so these are counts, not rates. Killed or severe "
             "= COLLISION_SEVERITY 1 or 2.")
    L.append("")
    L.append(checks_line(checks, "all 1,057 crashes have a location, ¼-mile counts match an independent buffer join, "
                                 "and citywide 3–6 PM and child-victim totals match `pipeline_checks.md`"))
    L.append("")
    (OUTPUTS / "schools_crash_ranking.md").write_text("\n".join(L))


# --------------------------------------------------------------------------- main
def chk(rows, label, expected, found):
    ok = expected == found
    def f(x):
        if isinstance(x, (bool, np.bool_)):
            return "yes" if x else "no"
        return f"{x:,}" if isinstance(x, (int, np.integer)) else str(x)
    rows.append((label, f(expected), f(found), "PASS" if ok else "**FAIL**"))
    return ok


def main() -> int:
    c, v, inj, ints, counts, schools, boundary = load()

    # ---- Part A
    ped, pm, pv, r = ped_ranking(c, inj, ints, counts)
    um = ped[ped["intersection_id"].isna()].copy()
    um = um.merge(nearest_intersections(um, ints), on="CASE_ID", how="left")
    city = boundary.geometry.union_all()
    um["in_city_pt"] = gpd.GeoSeries.from_xy(um["x_ft"], um["y_ft"], crs=CRS_FT).within(city).to_numpy()
    ca = []
    ok = True
    ok &= chk(ca, "Crashes in crash file", EXPECTED["crashes"], len(c))
    ok &= chk(ca, "Pedestrian crashes (PEDESTRIAN_ACCIDENT = Y)", EXPECTED["ped"], len(ped))
    ok &= chk(ca, "Pedestrian crashes = TIMS pedestrian export", EXPECTED["ped"], int(c["in_ped_export"].sum()))
    ok &= chk(ca, "Matched ped crashes = sum(crashes_ped) in intersection_crash_counts",
              int(counts["crashes_ped"].sum()), len(pm))
    ok &= chk(ca, "Matched ped crashes (expected 96)", EXPECTED["ped_matched"], int(r["ped_crashes"].sum()))
    ok &= chk(ca, "Matched + midblock/unmatched = 108", EXPECTED["ped"], int(r["ped_crashes"].sum()) + len(um))
    per = counts.set_index("intersection_id")["crashes_ped"]
    mism = int((r.set_index("intersection_id")["ped_crashes"] != per.reindex(r["intersection_id"])).sum())
    ok &= chk(ca, "Per-intersection ped counts = intersection_crash_counts.crashes_ped (mismatches)", 0, mism)
    ok &= chk(ca, "Pedestrian KSI crashes", EXPECTED["ped_ksi"], int(ped["is_ksi"].sum()))
    ok &= chk(ca, "Fatal pedestrian crashes", EXPECTED["ped_fatal"], int(ped["is_fatal"].sum()))
    ok &= chk(ca, "PED_ACTION B (in crosswalk at intersection), 73/108 = 67.6%", EXPECTED["ped_ped_action_B"],
              int((ped["PED_ACTION"] == "B").sum()))
    ok &= chk(ca, "PCF 21950 driver failed to yield, 68/108 = 63.0%", EXPECTED["ped_21950"], int(ped["is_21950"].sum()))
    pv_all = inj[(inj["VICTIM_ROLE"] == "3")]
    ok &= chk(ca, "Injured/killed ped victims: crash-file cases + 2 orphan cases = all role-3 injured victims",
              len(pv_all), len(pv_all[pv_all["CASE_ID"].isin(ped["CASE_ID"])]) + 2)
    ok &= chk(ca, "Orphan ped cases absent from crash file", "84902498, 9567462",
              ", ".join(sorted(set(pv_all["CASE_ID"]) - set(c["CASE_ID"]), key=lambda x: -int(x))))
    write_ped_md(c, ped, pm, pv, r, um, inj, ca, ints)

    csv_cols = ["rank", "intersection_id", "name", "ped_crashes", "ped_ksi_crashes", "ped_fatal_crashes",
                "ped_victims_injured_killed", "ped_victims_killed", "ped_victims_ksi", "ped_victims_age_le14",
                "ped_victims_age_65plus", "ped_victims_age_unknown", "dark", "dark_share", "pcf_21950",
                "pcf_21950_share", "xwalk_at_int", "xwalk_not_at_int", "not_in_xwalk", "ped_action_other",
                "wk_3_6pm", "signalized", "marked_crosswalks", "crossings_nearby", "max_lanes", "max_speed_mph",
                "crashes_total", "in_city", "years", "lat", "lon"]
    r[csv_cols].to_csv(PROCESSED / "pedestrian_ranking.csv", index=False)
    um[["CASE_ID", "collision_date", "year", "PRIMARY_RD", "SECONDARY_RD", "primary_rd_clean", "secondary_rd_clean",
        "DISTANCE", "DIRECTION", "nearest_intersection", "nearest_int_ft", "collision_severity_desc", "is_ksi",
        "ped_action_desc", "lighting_desc", "PCF_VIOLATION", "lat", "lon"]].sort_values("collision_date").to_csv(
        PROCESSED / "pedestrian_unmatched.csv", index=False)

    # ---- Part B
    sc, s_used = school_counts(c, inj, ints, counts, schools, boundary)
    cb = []
    ok &= chk(cb, "Schools with use_in_metrics", int(schools["use_in_metrics"].astype(bool).sum()), len(sc))
    ok &= chk(cb, "Crashes with a coordinate (all used for distances)", EXPECTED["crashes"],
              int(c[["x_ft", "y_ft"]].notna().all(axis=1).sum()))
    ok &= chk(cb, "500 ft count ≤ ¼ mi count for every school", True, bool((sc["crashes_500ft"] <= sc["crashes_qmi"]).all()))
    ok &= chk(cb, "Sub-counts ≤ total (KSI, ped+bike, windows) for every school", True,
              bool(all((sc[f"{k}_qmi"] <= sc["crashes_qmi"]).all() for k in ["ksi", "ped_bike", "commute", "wk_3_6pm"])))
    le14 = int((inj["victim_age"] <= 14).sum())
    le14_cf = int(((inj["victim_age"] <= 14) & inj["CASE_ID"].isin(c["CASE_ID"])).sum())
    ok &= chk(cb, "Citywide injured/killed victims ≤14 (roadmap ~138)", 138, le14)
    ok &= chk(cb, "  of which on crash-file cases (pipeline_checks: 137)", 137, le14_cf)
    ok &= chk(cb, "Every school's victims ≤14 within ¼ mi ≤ 137", True, bool((sc["victims_le14_qmi"] <= le14_cf).all()))
    ok &= chk(cb, "Citywide weekday 3–6 PM crashes (pipeline_checks: 201)", 201, int(c["wk_3_6pm"].sum()))
    # independent recount with geopandas sjoin for one radius
    gc = gpd.GeoDataFrame(c[["CASE_ID"]], geometry=gpd.points_from_xy(c["x_ft"], c["y_ft"]), crs=CRS_FT)
    gs = gpd.GeoDataFrame(sc[["source_id"]], geometry=gpd.points_from_xy(sc["x_ft"], sc["y_ft"]), crs=CRS_FT)
    gs["geometry"] = gs.buffer(QMI_FT, quad_segs=64)
    sj = gpd.sjoin(gc, gs, predicate="within").groupby("source_id").size()
    diff = int((sc.set_index("source_id")["crashes_qmi"] - sj.reindex(sc["source_id"]).fillna(0)).abs().max())
    ok &= chk(cb, "¼-mi counts = independent geopandas buffer join (max abs diff)", 0, diff)
    write_school_md(c, sc, schools, cb)

    keep = ["rank_all_qmi", "rank_3_6pm_qmi", "source_id", "name", "school_type", "category", "grades", "enrollment",
            "district", "address", "in_city", "qmi_area_in_city",
            "crashes_500ft", "ksi_500ft", "fatal_500ft", "ped_500ft", "bike_500ft", "ped_bike_500ft", "commute_500ft", "wk_3_6pm_500ft",
            "crashes_qmi", "ksi_qmi", "fatal_qmi", "ped_qmi", "bike_qmi", "ped_bike_qmi", "commute_qmi", "wk_3_6pm_qmi",
            "victims_5_17_qmi", "victims_le14_qmi", "ped_bike_victims_le17_qmi", "crashes_with_victim_le17_qmi",
            "nearest_intersection", "nearest_int_ft", "top3_intersections", "x_ft", "y_ft"]
    sc[keep].sort_values(["rank_all_qmi", "name"]).to_csv(PROCESSED / "schools_crash_ranking.csv", index=False)

    for label, rows in (("Part A", ca), ("Part B", cb)):
        for row in rows:
            print(f"[{row[3].strip('*')}] {label}: {row[0]}: expected {row[1]}, found {row[2]}")
    print("wrote outputs/pedestrian_ranking.md, outputs/schools_crash_ranking.md, data/processed/"
          "pedestrian_ranking.csv, pedestrian_unmatched.csv, schools_crash_ranking.csv")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

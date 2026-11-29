"""Validation report for a city's cleaned crash data (default Temple City).

Run:  .venv/bin/python src/validate.py [--city "El Monte"]
Prints the report and writes <outputs>/validation_report.md.
Rebuilds data/processed/ first if the parquet files are missing.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cities  # noqa: E402
import load_data as ld  # noqa: E402

CITY = ld.CITY
IS_TC = CITY is cities.TEMPLE_CITY
OUT = ld.OUTPUTS / "validation_report.md"

EXPECTED = CITY.expected_rows    # None for a new city: no known counts to check against yet
ROADMAP = CITY.roadmap
# TIMS rankings (250 ft radius around intersection). Temple City keeps its original name order
# (it's printed in the report); other cities use whatever their config lists.
TIMS_TOP_INTERSECTIONS = [
    ("ENCINITA AVE", "LAS TUNAS DR", 39),
    ("LAS TUNAS DR", "TEMPLE CITY BLVD", 37),
    ("LAS TUNAS DR", "ROSEMEAD BLVD", 33),
] if IS_TC else list(CITY.tims_top)


def pct(n, d):
    return f"{100 * n / d:.1f}%" if d else "n/a"


def md_table(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    lines = ["| " + " | ".join(map(str, cols)) + " |", "|" + "---|" * len(cols)]
    for row in df.itertuples(index=False):
        lines.append("| " + " | ".join(map(str, row)) + " |")
    return "\n".join(lines)


def load_all():
    proc = ld.PROCESSED
    if not all((proc / f).exists() for f in ["crashes.parquet", "parties.parquet", "victims.parquet"]):
        ld.main()
    crashes = pd.read_parquet(proc / "crashes.parquet")
    parties = pd.read_parquet(proc / "parties.parquet")
    victims = pd.read_parquet(proc / "victims.parquet")
    peds = ld.load_pedestrian_crashes()
    return crashes, peds, parties, victims


def build_report() -> str:
    c, peds, pa, v = load_all()
    L: list[str] = [f"# Validation report - Safer {CITY.name} crash data", ""]
    src = CITY.raw / "source.json"   # CCRS-built cities (src/sources/ccrs.py)
    L.append(f"Source: {'CHP CCRS (data.ca.gov), converted to TIMS columns' if src.exists() else 'TIMS / SWITRS export'}, collision dates "
             f"{c['collision_date'].min():%Y-%m-%d} to {c['collision_date'].max():%Y-%m-%d}.")
    L.append("")

    # ------------------------------------------------------------------ counts
    L += ["## 1. Row counts", ""]
    actual = {"crashes": len(c), "pedestrian": len(peds), "parties": len(pa), "victims": len(v)}
    if EXPECTED:
        L.append(md_table(pd.DataFrame(
            [(k, EXPECTED[k], actual[k], "OK" if EXPECTED[k] == actual[k] else "MISMATCH")
             for k in EXPECTED], columns=["file", "expected", "actual", "status"])))
    else:  # first run for this city: record the counts so the next export can be compared
        L.append(md_table(pd.DataFrame(list(actual.items()), columns=["file", "rows"])))
    L.append("")

    # --------------------------------------------------------------- integrity
    L += ["## 2. Keys and joins", ""]
    crash_ids = set(c["CASE_ID"])
    dup_c = int(c["CASE_ID"].duplicated().sum())
    dup_p = int(peds["CASE_ID"].duplicated().sum())
    dup_party = int(pa.duplicated(["CASE_ID", "PARTY_NUMBER"]).sum())
    dup_vic = int(v.duplicated(["CASE_ID", "PARTY_NUMBER", "VICTIM_NUMBER"]).sum())
    ped_missing = sorted(set(peds["CASE_ID"]) - crash_ids)
    ped_flag = int(c["is_pedestrian"].sum())
    ped_flag_not_in_export = int((c["is_pedestrian"] & ~c["CASE_ID"].isin(peds["CASE_ID"])).sum())
    orphan_pa = pa[~pa["CASE_ID"].isin(crash_ids)]
    orphan_v = v[~v["CASE_ID"].isin(crash_ids)]
    no_party = c[~c["CASE_ID"].isin(pa["CASE_ID"])]
    no_victim = c[~c["CASE_ID"].isin(v["CASE_ID"])]
    no_injured_victim = c[~c["CASE_ID"].isin(v.loc[v["is_injured"], "CASE_ID"])]
    pc_mismatch = int((pa.groupby("CASE_ID").size()
                       .reindex(c["CASE_ID"]).fillna(0).values != c["party_count"].values).sum())
    L += [
        f"- Duplicate CASE_IDs in crashes file: **{dup_c}**; in pedestrian file: **{dup_p}**",
        f"- Duplicate (CASE_ID, PARTY_NUMBER) in parties: **{dup_party}**; "
        f"duplicate (CASE_ID, PARTY_NUMBER, VICTIM_NUMBER) in victims: **{dup_vic}**",
        f"- Pedestrian CASE_IDs missing from crashes file: **{len(ped_missing)}**"
        + (f" ({', '.join(ped_missing)})" if ped_missing else " (pedestrian file is a strict subset)"),
        f"- Crashes with PEDESTRIAN_ACCIDENT = Y: **{ped_flag}**; of those not in the pedestrian export: "
        f"**{ped_flag_not_in_export}**",
        f"- Orphan parties (CASE_ID not in crashes): **{len(orphan_pa)} rows / "
        f"{orphan_pa['CASE_ID'].nunique()} cases**",
        f"- Orphan victims (CASE_ID not in crashes): **{len(orphan_v)} rows / "
        f"{orphan_v['CASE_ID'].nunique()} cases**",
        f"- Crashes with no party records: **{len(no_party)}**; with no victim records: "
        f"**{len(no_victim)}**; with no injured victim: **{len(no_injured_victim)}**",
        f"- Crashes where PARTY_COUNT != number of party rows: **{pc_mismatch}**",
    ]
    if len(orphan_v) or len(orphan_pa):
        oc = sorted(set(orphan_pa["CASE_ID"]) | set(orphan_v["CASE_ID"]))
        yrs = pd.concat([orphan_pa[["CASE_ID", "ACCIDENT_YEAR"]], orphan_v[["CASE_ID", "ACCIDENT_YEAR"]]]) \
            .drop_duplicates("CASE_ID")["ACCIDENT_YEAR"].value_counts().sort_index()
        L.append(f"- Orphan case IDs ({len(oc)}), by ACCIDENT_YEAR: "
                 + ", ".join(f"{y}: {n}" for y, n in yrs.items()))
        ov_deg = orphan_v["victim_injury_desc"].value_counts()
        L.append("- Orphan victims by injury: " + ", ".join(f"{k}: {n}" for k, n in ov_deg.items()))
    L.append("")

    # ---------------------------------------------------------------- victims
    L += ["## 3. Injury / fatality totals", ""]
    v_in = v[v["CASE_ID"].isin(crash_ids)]
    inj_all, inj_in = int(v["is_injured"].sum()), int(v_in["is_injured"].sum())
    killed_all, killed_in = int(v["is_killed"].sum()), int(v_in["is_killed"].sum())
    ser_all, ser_in = int(v["is_serious_injury"].sum()), int(v_in["is_serious_injury"].sum())
    nk = int(c["number_killed"].sum())
    fatal_crashes = int(c["is_fatal"].sum())
    ksi_crashes = int(c["is_ksi"].sum())
    sev = c["collision_severity_desc"].value_counts()
    deg = v["victim_injury_desc"].value_counts()
    victim_cases = v["CASE_ID"].nunique()
    injured_cases = v.loc[v["is_injured"], "CASE_ID"].nunique()
    L += [
        "| metric | all victim rows | victims joined to crash file | crash file |",
        "|---|---|---|---|",
        f"| injured victims (degree != 0, incl. killed) | {inj_all} | {inj_in} | "
        f"NUMBER_INJURED + NUMBER_KILLED = {int(c['number_injured'].sum()) + nk} |",
        f"| killed (degree 1) | {killed_all} | {killed_in} | sum NUMBER_KILLED = {nk} "
        f"({fatal_crashes} fatal crashes) |",
        f"| seriously injured (degree 2 or 5) | {ser_all} | {ser_in} | sum COUNT_SEVERE_INJ = "
        f"{int(c['count_severe_inj'].sum())} |",
        f"| distinct CASE_IDs | {victim_cases} (injured: {injured_cases}) | - | {len(c)} |",
        "",
        f"- Victims with degree 0 (not injured, excluded from counts): {int((~v['is_injured']).sum())}",
        "- Victim injury breakdown: " + ", ".join(f"{k}: {n}" for k, n in deg.items()),
        "- Crash severity breakdown: " + ", ".join(f"{k}: {n}" for k, n in sev.items()),
        f"- KSI crashes (severity 1 or 2): {ksi_crashes} ({pct(ksi_crashes, len(c))})",
        "",
    ]
    if ROADMAP:
        L += [
            "**Roadmap figures check**",
            "",
            f"- Killed = {ROADMAP['killed']}: victims file gives **{killed_all}** "
            f"({'reproduced' if killed_all == ROADMAP['killed'] else 'NOT reproduced'}); "
            f"crash file NUMBER_KILLED gives **{nk}**"
            + (f" - the difference is {killed_all - killed_in} killed victim(s) on orphan case(s) "
               f"not present in the crash export." if killed_all != nk else "."),
            f"- Seriously injured = {ROADMAP['seriously_injured']}: victims (degree 2+5) **{ser_all}**, "
            f"crash COUNT_SEVERE_INJ **{int(c['count_severe_inj'].sum())}** "
            f"({'reproduced' if ser_all == ROADMAP['seriously_injured'] else 'NOT reproduced'}).",
            f"- Injury crashes = {ROADMAP['injury_crashes']}: crash file has **{len(c)}** crashes "
            f"(all severity 1-4, so all are injury crashes). The victims file spans **{victim_cases}** "
            f"distinct CASE_IDs ({injured_cases} with an injured victim)"
            + (" - which matches 1,073. So the roadmap figure appears to count cases in the "
               "party/victim export, which includes cases absent from the crash export "
               "(likely exported with a different date/filter or crash-level geography filter)."
               if victim_cases == ROADMAP["injury_crashes"] or injured_cases == ROADMAP["injury_crashes"]
               else f" - neither reproduces {ROADMAP['injury_crashes']}; likely a different export date/filter."),
            "",
        ]

    # --------------------------------------------------------------- findings
    L += ["## 4. Key findings reproduced", ""]
    # intersections (raw road-name pairs, cleaned names, order-independent)
    pairs = c[c["primary_rd_clean"].notna() & c["secondary_rd_clean"].notna()]
    top_any = pairs["road_pair"].value_counts().head(10)
    top_at = pairs[pairs["DISTANCE"].astype(float).fillna(0).eq(0)]["road_pair"].value_counts()
    L.append("**Top road pairs (PRIMARY_RD / SECONDARY_RD, cleaned, any distance)**")
    L.append("")
    tbl = pd.DataFrame({"road pair": top_any.index, "crashes (any distance)": top_any.values,
                        "at intersection (DISTANCE = 0)": [int(top_at.get(p, 0)) for p in top_any.index]})
    L.append(md_table(tbl))
    L.append("")
    if TIMS_TOP_INTERSECTIONS:
        L.append("TIMS-published rankings (250 ft radius) vs raw road-name pair counts:")
        L.append("")
    for a, b, n in TIMS_TOP_INTERSECTIONS:
        key = " & ".join(sorted([a, b]))
        L.append(f"- {a.title()} & {b.title()}: TIMS {n}; road-name pair {int(top_any.get(key, pairs['road_pair'].eq(key).sum()))}"
                 f" (DISTANCE = 0: {int(top_at.get(key, 0))})")
    L += ["", "Road-name pairs are not the same as a 250 ft spatial buffer (crashes coded to a "
          "different cross street, or mid-block within 250 ft, are counted differently). "
          "The spatial version belongs to the intersection module.", ""]

    # weekday 3-6 PM
    wk = c["is_weekday"] & c["hour"].between(15, 17)
    L.append(f"- Weekday (Mon-Fri) 3-6 PM (hour 15-17): **{int(wk.sum())} of {len(c)} crashes = "
             f"{pct(int(wk.sum()), len(c))}** (that 3-hour window is {pct(15, 168)} of weekly hours)")
    # pedestrian 21950
    pv = peds["PCF_VIOLATION"].eq("21950")
    pv_xw = pv & peds["PED_ACTION"].isin(["B", "C"])
    L.append(f"- Pedestrian crashes (n={len(peds)}) with PCF violation 21950 (driver failed to yield to "
             f"pedestrian in crosswalk): **{int(pv.sum())} = {pct(int(pv.sum()), len(peds))}**; "
             f"of those with PED_ACTION coded as in a crosswalk (B/C): {int(pv_xw.sum())} "
             f"= {pct(int(pv_xw.sum()), len(peds))}")
    ped_cat = peds["pcf_viol_category_desc"].value_counts().head(5)
    L.append("  - Ped crash PCF categories: " + ", ".join(f"{k}: {n}" for k, n in ped_cat.items()))
    pa_act = peds["ped_action_desc"].value_counts()
    L.append("  - Ped action: " + ", ".join(f"{k}: {n}" for k, n in pa_act.items()))
    # children
    kids_inj = v["is_injured"] & v["victim_age"].le(14)
    kids_all = v["victim_age"].le(14)
    kids_ped_bike = kids_inj & v["VICTIM_ROLE"].isin(["3", "4"])
    L.append(f"- Victims age <= 14: **{int(kids_inj.sum())} injured/killed** "
             f"({int(kids_all.sum())} incl. uninjured; {int(kids_ped_bike.sum())} injured as pedestrians "
             f"or bicyclists; ages 998/999 = unknown excluded)")
    seniors = v["is_injured"] & v["victim_age"].ge(65)
    L.append(f"- Victims age >= 65 injured/killed: {int(seniors.sum())}")
    L.append(f"- Pedestrian crashes: {int(c['is_pedestrian'].sum())}, bicycle crashes: "
             f"{int(c['is_bicycle'].sum())}")
    by_year = c["year"].value_counts().sort_index()
    last = c["collision_date"].max()
    partial = f" ({last.year} is Jan-{last:%b} only)" if last.month < 12 else ""
    L.append("- Crashes by year: " + ", ".join(f"{y}: {n}" for y, n in by_year.items()) + partial)
    L.append("")

    # ------------------------------------------------------------------ coords
    L += ["## 5. Coordinate coverage", ""]
    raw_point = c["POINT_X"].notna() & c["POINT_Y"].notna()
    raw_ll = c["LATITUDE"].notna() & c["LONGITUDE"].notna()
    src = c["coord_source"].value_counts()
    L += [
        f"- POINT_X/POINT_Y (TIMS geocode) present: **{int(raw_point.sum())} / {len(c)}** "
        f"({pct(int(raw_point.sum()), len(c))})",
        f"- LATITUDE/LONGITUDE (officer-reported) present: **{int(raw_ll.sum())} / {len(c)}** "
        f"({pct(int(raw_ll.sum()), len(c))})",
        f"- Neither present: **{int((~raw_point & ~raw_ll).sum())}**",
        "- Best-coordinate source used: " + ", ".join(f"{k}: {n}" for k, n in src.items()),
        f"- Bounding box check ({ld.TC_BBOX}): **{int(c['in_tc_bbox'].sum())}** inside, "
        f"**{int(c['coord_outlier'].sum())}** flagged outside (kept, `coord_outlier = True`)",
    ]
    out = c[c["coord_outlier"]][["CASE_ID", "PRIMARY_RD", "SECONDARY_RD", "lat", "lon",
                                 "LATITUDE", "LONGITUDE"]].fillna("")
    if len(out):
        L += ["", md_table(out.round(5))]
    fixed = c[c["coord_source"].eq("LATLON_geocode_outside_city")]
    if len(fixed):
        L += ["", f"- {len(fixed)} crash(es) had a TIMS geocode outside the city but officer lat/lon "
              f"inside it; officer lat/lon used: " + ", ".join(
                  f"{r.CASE_ID} ({r.PRIMARY_RD} & {r.SECONDARY_RD}, geocode {float(r.POINT_Y):.3f},{float(r.POINT_X):.3f})"
                  for r in fixed.itertuples())]
    L.append("")

    # ---------------------------------------------------------------- quality
    L += ["## 6. Other data-quality notes", ""]
    L += [
        f"- Invalid COLLISION_TIME values: {int((~c['time_valid']).sum())}",
        f"- Distinct raw road names: {pd.concat([c['PRIMARY_RD'], c['SECONDARY_RD']]).nunique()} -> "
        f"cleaned: {pd.concat([c['primary_rd_clean'], c['secondary_rd_clean']]).nunique()}",
        f"- Route-number road names in raw data: "
        + ", ".join(f"{k}: {n}" for k, n in pd.concat([c['PRIMARY_RD'], c['SECONDARY_RD']])
                    .loc[lambda s: s.str.startswith('RT ', na=False)].value_counts().items())
        + (" (RT 164 and RT 19 mapped to ROSEMEAD BLVD - they geocode onto Rosemead's longitude; "
           "RT 134 left as-is)" if IS_TC else " (left as-is; add aliases in src/cities.py if they map to one street)"),
        f"- PCF category not stated/unknown: {int(c['PCF_VIOL_CATEGORY'].isin(['00', '-']).sum())}",
        f"- INTERSECTION flag: Y {int(c['INTERSECTION'].eq('Y').sum())}, N "
        f"{int(c['INTERSECTION'].eq('N').sum())}, not stated {int(c['INTERSECTION'].isin(['-']).sum() + c['INTERSECTION'].isna().sum())}",
    ]
    return "\n".join(L) + "\n"


def main() -> None:
    report = build_report()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(report)
    print(report)
    print(f"[saved to {OUT}]")


if __name__ == "__main__":
    main()

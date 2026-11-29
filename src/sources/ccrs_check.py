"""Is public CCRS data a fair stand-in for a TIMS export? Test it on Temple City, where we have both.

Compares Temple City's TIMS build (data/processed) with the same city rebuilt from CCRS through the
new-city code path (data/cities/temple-city-ccrs/processed), over the window both cover.

Build the CCRS side first:
    .venv/bin/python src/sources/ccrs_fetch.py --city temple-city-ccrs
    .venv/bin/python src/intersections.py     --city temple-city-ccrs
    .venv/bin/python src/sources/ccrs.py      --city temple-city-ccrs --end 2026-06-27
    .venv/bin/python src/load_data.py         --city temple-city-ccrs   (then match.py, same flag)

Run:  .venv/bin/python src/sources/ccrs_check.py
Out:  data/cities/temple-city-ccrs/outputs/ccrs_vs_tims.md  (gitignored; lists case ids)
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cities  # noqa: E402

TIMS = cities.TEMPLE_CITY
CCRS = cities.get("temple-city-ccrs")
START = "2016-01-01"   # CCRS has no 2015 table


def load(city):
    c = pd.read_parquet(city.processed / "crashes.parquet")
    v = pd.read_parquet(city.processed / "victims.parquet")
    m = pd.read_parquet(city.processed / "crashes_matched.parquet")
    ic = pd.read_parquet(city.processed / "intersection_crash_counts.parquet")
    return c, v, m, ic


def main() -> None:
    tc, tv, tm, tic = load(TIMS)
    cc, cv, cm, cic = load(CCRS)
    end = min(tc["collision_date"].max(), cc["collision_date"].max())
    win = lambda c: c[(c["collision_date"] >= START) & (c["collision_date"] <= end)].copy()
    tc, cc = win(tc), win(cc)
    tv, cv = tv[tv["CASE_ID"].isin(tc["CASE_ID"])], cv[cv["CASE_ID"].isin(cc["CASE_ID"])]
    L = ["# CCRS vs TIMS - Temple City", "",
         f"Window: {START} to {end:%Y-%m-%d} (CCRS starts 2016). TIMS = UC Berkeley TIMS SWITRS export; "
         "CCRS = CHP CCRS on data.ca.gov, injury crashes only, run through the new-city code path "
         "(no Temple City aliases).", ""]

    # --- one-to-one case match on date + minute
    key = lambda c: c["COLLISION_DATE"].astype(str) + " " + c["COLLISION_TIME"].astype(str).str.strip().str.zfill(4)
    tc["k"], cc["k"] = key(tc), key(cc)
    dup_t, dup_c = int(tc["k"].duplicated().sum()), int(cc["k"].duplicated().sum())
    pair = tc[["CASE_ID", "k", "COLLISION_SEVERITY", "pcf_viol_category_desc", "is_pedestrian", "is_bicycle",
               "is_hit_and_run", "primary_rd_clean", "secondary_rd_clean"]].merge(
        cc[["CASE_ID", "k", "COLLISION_SEVERITY", "pcf_viol_category_desc", "is_pedestrian", "is_bicycle",
            "is_hit_and_run"]], on="k", suffixes=("_t", "_c"))
    only_t = tc[~tc["k"].isin(cc["k"])]
    only_c = cc[~cc["k"].isin(tc["k"])]
    agree = lambda a: f"{int((pair[a + '_t'] == pair[a + '_c']).sum())} / {len(pair)}"
    L += ["## 1. Same crashes?", "",
          f"- TIMS crashes: **{len(tc)}**, CCRS crashes: **{len(cc)}**",
          f"- Matched one to one on date + minute: **{len(pair)}** ({len(pair) / len(tc):.1%} of TIMS); "
          f"duplicate date+minute keys: TIMS {dup_t}, CCRS {dup_c}",
          f"- In TIMS only: {len(only_t)}; in CCRS only: {len(only_c)}",
          f"- Same severity: {agree('COLLISION_SEVERITY')}; same PCF category: {agree('pcf_viol_category_desc')}; "
          f"same pedestrian flag: {agree('is_pedestrian')}; bicycle flag: {agree('is_bicycle')}; "
          f"hit-and-run flag: {agree('is_hit_and_run')}", ""]
    if len(only_c):
        L += ["CCRS-only crashes:", "", "| date time | primary | secondary | severity |", "|---|---|---|---|"]
        L += [f"| {r.k} | {r.PRIMARY_RD} | {r.SECONDARY_RD} | {r.COLLISION_SEVERITY} |" for r in only_c.itertuples()]
        L.append("")
    if len(only_t):
        L += ["TIMS-only crashes:", "", "| date time | primary | secondary | severity |", "|---|---|---|---|"]
        L += [f"| {r.k} | {r.PRIMARY_RD} | {r.SECONDARY_RD} | {r.COLLISION_SEVERITY} |" for r in only_t.itertuples()]
        L.append("")
    bad = pair[pair["pcf_viol_category_desc_t"] != pair["pcf_viol_category_desc_c"]]
    if len(bad):
        L.append("PCF category disagreements (TIMS -> CCRS): " + ", ".join(
            f"{a} -> {b}: {n}" for (a, b), n in bad.groupby(
                ["pcf_viol_category_desc_t", "pcf_viol_category_desc_c"]).size().sort_values(ascending=False).items()))
        L.append("")

    # --- headline numbers by year
    def yearly(c, v):
        y = c.groupby("year").agg(crashes=("CASE_ID", "size"), ksi_crashes=("is_ksi", "sum"),
                                  fatal_crashes=("is_fatal", "sum"), ped=("is_pedestrian", "sum"),
                                  bike=("is_bicycle", "sum"))
        vy = v.merge(c[["CASE_ID", "year"]], on="CASE_ID").groupby("year").agg(
            killed=("is_killed", "sum"), serious=("is_serious_injury", "sum"), hurt=("is_injured", "sum"))
        return y.join(vy).fillna(0).astype(int)
    yt, yc = yearly(tc, tv), yearly(cc, cv)
    cols = ["crashes", "ksi_crashes", "fatal_crashes", "killed", "serious", "hurt", "ped", "bike"]
    L += ["## 2. Counts by year (TIMS / CCRS)", "",
          "| year | " + " | ".join(cols) + " |", "|---|" + "---|" * len(cols)]
    for y in yt.index.union(yc.index):
        L.append(f"| {y} | " + " | ".join(f"{yt.at[y, k] if y in yt.index else 0} / "
                                          f"{yc.at[y, k] if y in yc.index else 0}" for k in cols) + " |")
    st, sc = yt.sum(), yc.sum()
    L.append("| **total** | " + " | ".join(f"**{st[k]} / {sc[k]}** ({(sc[k] - st[k]) / st[k]:+.1%})"
                                           if st[k] else f"{st[k]} / {sc[k]}" for k in cols) + " |")
    L += ["", "hurt = people injured or killed in the victims file (TIMS also lists uninjured drivers as "
          "victims; CCRS doesn't, so only injured people are compared).", ""]

    # --- where: top intersections over the same window
    def top(m, c, ic):
        m = m[m["CASE_ID"].isin(c["CASE_ID"]) & m["intersection_id"].notna()]
        n = m.groupby("intersection_id").size().rename("n")
        names = ic.set_index("intersection_id")["name"]
        return n.to_frame().join(names).sort_values("n", ascending=False)
    t10, c10 = top(tm, tc, tic), top(cm, cc, cic)
    L += ["## 3. Top intersections, same window, 250 ft, each crash counted once", "",
          f"- Crashes placed at an intersection: TIMS {int(t10['n'].sum())} / {len(tc)}, "
          f"CCRS {int(c10['n'].sum())} / {len(cc)}", "",
          "| rank | TIMS | n | CCRS | n |", "|---|---|---|---|---|"]
    for i in range(10):
        a, b = t10.iloc[i], c10.iloc[i]
        L.append(f"| {i + 1} | {a['name']} | {a['n']} | {b['name']} | {b['n']} |")
    same = len(set(t10.head(10).index) & set(c10.head(10).index))
    L += ["", f"- Same intersections in both top 10s: **{same} of 10** "
          "(ids match because both builds use the same OSM data and TC- prefix)", ""]

    out = CCRS.outputs / "ccrs_vs_tims.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(L) + "\n")
    print("\n".join(L))
    print(f"[saved {out}]")


if __name__ == "__main__":
    main()

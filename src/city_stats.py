"""Headline numbers for one city: the stats a reel or a city page would quote.

Inputs  (<processed>/): crashes.parquet, victims.parquet, intersection_crash_counts.parquet
                        (run load_data.py and match.py for the city first)
Outputs (<outputs>/)  : key_stats.md (readable), key_stats.json (for later pages / reels)

Run:  .venv/bin/python src/city_stats.py [--city "El Monte"]

Same definitions as the Temple City site (README "How the numbers are made"):
  - people killed / seriously injured come from the victims file (it includes cases missing
    from the crash file); seriously injured = degree 2 or 5, KSI = degree 1, 2 or 5
  - time-of-day shares use crashes with a recorded time as the denominator
  - "after school" = weekdays 3:00-5:59 PM
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cities  # noqa: E402

CITY = cities.current()
PROCESSED = CITY.processed
OUTPUTS = CITY.outputs

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def hour_label(h: int) -> str:
    return f"{(h % 12) or 12} {'AM' if h < 12 else 'PM'}"


def window_label(h: int, width: int = 3) -> str:
    return f"{hour_label(h)}–{hour_label((h + width) % 24)}"


def _title(s) -> str:
    return " ".join(w if w == "&" else w.capitalize() for w in str(s).split())


def compute() -> dict:
    c = pd.read_parquet(PROCESSED / "crashes.parquet")
    v = pd.read_parquet(PROCESSED / "victims.parquet")
    ic = pd.read_parquet(PROCESSED / "intersection_crash_counts.parquet")

    n = len(c)
    timed = c[c["time_valid"] & c["day_of_week_num"].notna()].copy()
    nt = len(timed)
    src = CITY.raw / "source.json"   # written by src/sources/ccrs.py; TIMS exports have none
    source = (json.loads(src.read_text())["source"] if src.exists()
              else "UC Berkeley TIMS / SWITRS (reported injury crashes)")
    S: dict = {"city": CITY.name, "source": source,
               "first_date": f"{c['collision_date'].min():%Y-%m-%d}",
               "last_date": f"{c['collision_date'].max():%Y-%m-%d}"}

    # --- counts
    orphan = v[~v["CASE_ID"].isin(c["CASE_ID"])]
    S["counts"] = {
        "crashes": n,
        "crashes_with_time": nt,
        "orphan_cases_in_victims_file": int(orphan["CASE_ID"].nunique()),
        "people_hurt_or_killed": int(v["is_injured"].sum()),
        "people_killed": int(v["is_killed"].sum()),
        "people_killed_crash_file": int(c["number_killed"].sum()),
        "people_seriously_injured": int(v["is_serious_injury"].sum()),
        "people_ksi": int(v["is_ksi"].sum()),
        "fatal_crashes": int(c["is_fatal"].sum()),
        "ksi_crashes": int(c["is_ksi"].sum()),
        "pedestrian_crashes": int(c["is_pedestrian"].sum()),
        "bicycle_crashes": int(c["is_bicycle"].sum()),
        "hit_and_run_crashes": int(c["is_hit_and_run"].sum()),
        "by_year": {int(y): int(k) for y, k in c["year"].value_counts().sort_index().items()},
    }
    walkbike = v["VICTIM_ROLE"].isin(["3", "4"])
    S["counts"]["walk_bike_ksi_people"] = int((v["is_ksi"] & walkbike).sum())
    S["counts"]["walk_bike_killed_people"] = int((v["is_killed"] & walkbike).sum())

    # --- when
    by_day = timed["day_of_week_num"].astype(int).value_counts().reindex(range(1, 8), fill_value=0)
    by_hour = timed["hour"].astype(int).value_counts().reindex(range(24), fill_value=0)
    wk = timed[timed["is_weekday"]]
    wk_hour = wk["hour"].astype(int).value_counts().reindex(range(24), fill_value=0)
    # busiest 3-hour window on weekdays (Mon-Fri pooled), windows inside one day
    wins = {h: int(wk_hour[h:h + 3].sum()) for h in range(0, 22)}
    best_h = max(wins, key=lambda h: (wins[h], -h))
    # busiest single day+hour slot of the week
    slot = timed.groupby([timed["day_of_week_num"].astype(int), timed["hour"].astype(int)]).size()
    (sd, sh), sn = slot.idxmax(), int(slot.max())
    ksi_t = timed[timed["is_ksi"]]
    ksi_hour = ksi_t["hour"].astype(int).value_counts().reindex(range(24), fill_value=0)
    dark = c["LIGHTING"].isin(["C", "D", "E"])
    after_school = int((wk["hour"].between(15, 17)).sum())
    S["when"] = {
        "worst_day": DAYS[int(by_day.idxmax()) - 1], "worst_day_crashes": int(by_day.max()),
        "by_day": {DAYS[d - 1]: int(k) for d, k in by_day.items()},
        "worst_hour": hour_label(int(by_hour.idxmax())), "worst_hour_crashes": int(by_hour.max()),
        "by_hour": {int(h): int(k) for h, k in by_hour.items()},
        "busiest_weekday_3h_window": window_label(best_h), "busiest_weekday_3h_crashes": wins[best_h],
        "busiest_weekday_3h_share": round(wins[best_h] / nt, 4),
        "weekday_3_6pm_crashes": after_school, "weekday_3_6pm_share": round(after_school / nt, 4),
        "busiest_slot": f"{DAYS[sd - 1]} {window_label(sh, 1)}", "busiest_slot_crashes": sn,
        "ksi_worst_hour": hour_label(int(ksi_hour.idxmax())), "ksi_worst_hour_crashes": int(ksi_hour.max()),
        "ksi_crashes_with_time": len(ksi_t),
        "dark_crashes": int(dark.sum()), "dark_ksi_crashes": int((dark & c["is_ksi"]).sum()),
    }

    # --- where (each crash counted at one intersection, see match.py)
    top = ic[ic["crashes_total"] > 0].sort_values(["crashes_total", "crashes_ksi"], ascending=False)
    top_ksi = ic[ic["crashes_ksi"] > 0].sort_values(["crashes_ksi", "crashes_total"], ascending=False)
    cols = ["name", "crashes_total", "crashes_ksi", "crashes_fatal", "crashes_ped", "crashes_bike",
            "crashes_wkday_3_6pm", "crashes_within_250_nonexclusive", "in_city", "on_boundary"]
    rec = lambda df: [{k: (bool(r[k]) if k in ("in_city", "on_boundary") else
                           (str(r[k]) if k == "name" else int(r[k]))) for k in cols} for _, r in df.iterrows()]
    S["where"] = {
        "crashes_at_intersections": int(ic["crashes_total"].sum()),
        "top10": rec(top.head(10)),
        "top5_ksi": rec(top_ksi.head(5)),
    }

    # --- why (primary collision factor) and how
    pcf = c["pcf_viol_category_desc"].value_counts().head(5)
    S["why"] = {"top_factors": {k: int(x) for k, x in pcf.items()}}
    return S


def to_md(S: dict) -> str:
    k, w, g = S["counts"], S["when"], S["where"]
    pct = lambda a, b: f"{100 * a / b:.0f}%" if b else "n/a"
    L = [f"# Key stats - {S['city']}", "",
         f"*{S['source']}, {S['first_date']} to {S['last_date']} · generated by `src/city_stats.py`*", "",
         "## Counts", "",
         f"- Injury crashes: **{k['crashes']:,}** ({k['crashes_with_time']:,} with a recorded time)",
         f"- People hurt or killed: **{k['people_hurt_or_killed']:,}**; killed **{k['people_killed']}** "
         f"(crash file: {k['people_killed_crash_file']}); seriously injured **{k['people_seriously_injured']}**; "
         f"KSI people **{k['people_ksi']}**",
         f"- Fatal crashes {k['fatal_crashes']}, KSI crashes {k['ksi_crashes']} ({pct(k['ksi_crashes'], k['crashes'])})",
         f"- Pedestrian crashes {k['pedestrian_crashes']}, bicycle crashes {k['bicycle_crashes']}, "
         f"hit-and-run {k['hit_and_run_crashes']}",
         f"- People walking or biking killed or seriously injured: {k['walk_bike_ksi_people']} "
         f"({k['walk_bike_killed_people']} killed)",
         f"- Cases in the victims file but not the crash file: {k['orphan_cases_in_victims_file']}",
         "- By year: " + ", ".join(f"{y}: {x}" for y, x in k["by_year"].items()), "",
         "## When", "",
         f"- Worst day: **{w['worst_day']}** ({w['worst_day_crashes']} crashes). "
         + ", ".join(f"{d[:3]} {x}" for d, x in w["by_day"].items()),
         f"- Worst hour: **{w['worst_hour']}** hour ({w['worst_hour_crashes']} crashes)",
         f"- Busiest 3-hour weekday window: **{w['busiest_weekday_3h_window']}**, "
         f"{w['busiest_weekday_3h_crashes']} crashes ({w['busiest_weekday_3h_share']:.0%} of timed crashes, "
         f"{15 / 168:.0%} of the week's hours)",
         f"- Weekdays 3–6 PM (after school): {w['weekday_3_6pm_crashes']} ({w['weekday_3_6pm_share']:.0%})",
         f"- Busiest single slot: {w['busiest_slot']} ({w['busiest_slot_crashes']} crashes)",
         f"- Killed-or-severe crashes peak at {w['ksi_worst_hour']} ({w['ksi_worst_hour_crashes']} of "
         f"{w['ksi_crashes_with_time']} with a time)",
         f"- After dark: {w['dark_crashes']} crashes, {w['dark_ksi_crashes']} of them KSI", "",
         "## Where", "",
         f"Crashes within 250 ft of an intersection, each counted once: {g['crashes_at_intersections']:,} of "
         f"{k['crashes']:,}.", "",
         "| # | Intersection | Crashes | KSI | Fatal | Ped | Bike | Wkday 3–6 PM | Within 250 ft (any) | Note |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for i, r in enumerate(g["top10"], 1):
        note = "on city line" if r["on_boundary"] else ("" if r["in_city"] else "outside")
        L.append(f"| {i} | {_title(r['name'])} | {r['crashes_total']} | {r['crashes_ksi']} | {r['crashes_fatal']} | "
                 f"{r['crashes_ped']} | {r['crashes_bike']} | {r['crashes_wkday_3_6pm']} | "
                 f"{r['crashes_within_250_nonexclusive']} | {note} |")
    L += ["", "Most killed-or-severe crashes: " + "; ".join(
        f"{_title(r['name'])} ({r['crashes_ksi']})" for r in g["top5_ksi"]), "",
          "## Why (primary collision factor)", ""]
    L += [f"- {f}: {x}" for f, x in S["why"]["top_factors"].items()]
    return "\n".join(L) + "\n"


def main() -> None:
    S = compute()
    OUTPUTS.mkdir(parents=True, exist_ok=True)
    (OUTPUTS / "key_stats.json").write_text(json.dumps(S, indent=2, ensure_ascii=False) + "\n")
    md = to_md(S)
    (OUTPUTS / "key_stats.md").write_text(md)
    print(md)
    print(f"[saved {OUTPUTS / 'key_stats.md'} + key_stats.json]")


if __name__ == "__main__":
    main()

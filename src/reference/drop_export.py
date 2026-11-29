"""File a TIMS download into the right city folder, so `make city` finds it.

TIMS names its downloads generically, so this looks inside each CSV instead of at the filename:
  crashes     has COLLISION_SEVERITY + PRIMARY_RD; the city comes from its CITY column
  pedestrian  a crashes file where every row has PEDESTRIAN_ACCIDENT = Y
  victims     has VICTIM_NUMBER; city from its CITY column
  parties     has PARTY_NUMBER + PARTY_TYPE, no city column: matched to a crash file by CASE_ID
Then it copies (never moves) each file to data/cities/<slug>/raw/<stem>_{crashes_all,...}.csv and
prints the `make city` line. Refuses to overwrite unless --force. Temple City is never touched
(its files live in data/raw and feed the live site).

Run:  .venv/bin/python src/reference/drop_export.py ~/Downloads/*.csv          # file them
      .venv/bin/python src/reference/drop_export.py --dry-run ~/Downloads/*.csv
"""
from __future__ import annotations

import argparse
import csv
import shutil
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cities  # noqa: E402

SUFFIX = {"crashes": "crashes_all", "pedestrian": "crashes_pedestrian",
          "parties": "parties", "victims": "victims"}


def sniff(path: Path) -> dict | None:
    try:
        with open(path, newline="", encoding="utf-8-sig") as fh:
            rows = list(csv.DictReader(fh))
    except (UnicodeDecodeError, csv.Error):
        return None
    if not rows:
        return None
    cols = set(rows[0])
    if {"COLLISION_SEVERITY", "PRIMARY_RD", "CASE_ID"} <= cols:
        ped = all((r.get("PEDESTRIAN_ACCIDENT") or "").strip() == "Y" for r in rows)
        kind = "pedestrian" if ped else "crashes"
    elif {"VICTIM_NUMBER", "CASE_ID"} <= cols:
        kind = "victims"
    elif {"PARTY_NUMBER", "PARTY_TYPE", "CASE_ID"} <= cols:
        kind = "parties"
    else:
        return None
    city = Counter((r.get("CITY") or "").strip().upper() for r in rows) if "CITY" in cols else Counter()
    return {"path": path, "kind": kind, "rows": len(rows), "city": city,
            "cases": {r["CASE_ID"].strip() for r in rows}}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+", type=Path)
    ap.add_argument("--force", action="store_true", help="overwrite files already in the city folder")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    found = [s for s in (sniff(p) for p in a.files if p.suffix.lower() == ".csv") if s]
    if not found:
        raise SystemExit("no TIMS crash / party / victim CSVs in those files")

    by_name = {c.tims_city: c for c in cities.CITIES.values() if c.slug == cities._slug(c.name)}
    crash_sets = []  # (city, cases) for parties matching
    plan = []
    for s in found:
        if s["kind"] == "parties":
            continue
        if len(s["city"]) != 1:
            raise SystemExit(f"{s['path'].name}: rows from more than one city {dict(s['city'])}. "
                             "Re-export one city per query.")
        name = next(iter(s["city"]))
        if name not in by_name:
            raise SystemExit(f"{s['path'].name}: city {name!r} is not in src/cities.py")
        s["to"] = by_name[name]
        plan.append(s)
        if s["kind"] in ("crashes", "pedestrian"):
            crash_sets.append((by_name[name], s["cases"]))
    for s in found:
        if s["kind"] != "parties":
            continue
        hits = [(c, len(s["cases"] & cases) / max(len(s["cases"]), 1)) for c, cases in crash_sets]
        hits = [h for h in hits if h[1] > 0.9]
        if len({c.slug for c, _ in hits}) != 1:
            raise SystemExit(f"{s['path'].name}: parties file; pass it together with its crash file "
                             "(matched by CASE_ID, none or several matched)")
        s["to"] = hits[0][0]
        plan.append(s)

    kinds = Counter((s["to"].slug, s["kind"]) for s in plan)
    dup = [k for k, n in kinds.items() if n > 1]
    if dup:
        raise SystemExit(f"two files of the same kind for one city: {dup}")

    done = set()
    for s in plan:
        c = s["to"]
        if c is cities.TEMPLE_CITY:
            raise SystemExit("Temple City's export lives in data/raw (live site); file it by hand.")
        dest = c.raw / f"{c.file_stem}_{SUFFIX[s['kind']]}.csv"
        if dest.exists() and not a.force:
            raise SystemExit(f"{dest} already exists (use --force to replace it)")
        print(f"{s['path'].name:<40} {s['kind']:<10} {s['rows']:>6} rows -> {dest.relative_to(cities.ROOT)}")
        if not a.dry_run:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(s["path"], dest)
        done.add(c.slug)

    for slug in sorted(done):
        c = cities.CITIES[slug]
        have = {k for (sl, k) in kinds if sl == slug}
        missing = {"crashes", "parties", "victims"} - have
        if missing and not all((c.raw / f"{c.file_stem}_{SUFFIX[m]}.csv").exists() for m in missing):
            print(f"[{c.name}] still missing: {', '.join(sorted(missing))}")
        else:
            print(f'[{c.name}] ready: make city CITY="{c.name}"')


if __name__ == "__main__":
    main()

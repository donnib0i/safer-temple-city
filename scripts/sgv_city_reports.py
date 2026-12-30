"""Rebuild one city's published reports (site/sgv/<city>/) and its row on the /sgv/ table after its crash data changed.

    python scripts/sgv_city_reports.py irwindale        # run scripts/sgv_city_data.sh for the city first

build_site.py makes these for every city at once but needs files that are only on the Mac. This does one city the same way:
top 50 corners, 10 streets, its own out-of-time test, fonts from the page already published. Nothing goes live until a deploy.
"""
import re
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]

import pandas as pd

import risk_model as rm
import risk_report as rr
import sgv_city_pages as pages

MOVED = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>This corner's page moved</title><meta name="robots" content="noindex">
<meta http-equiv="refresh" content="0;url=/sgv/{slug}/">
<script defer src="/_vercel/insights/script.js"></script></head><body><nav aria-label="Main"></nav><p><a href="/sgv/{slug}/">See every ranked corner in {city}</a></p></body></html>
"""
PAGES, CORRIDORS = 50, 10       # build_site.py SGV_PAGES, SGV_CORRIDORS
ANALYTICS = '<script defer src="/_vercel/insights/script.js"></script>'
GOOGLE = re.compile(r'<link rel="(?:preconnect|stylesheet)" href="https://fonts\.(?:googleapis|gstatic)\.com[^"]*"(?: crossorigin)?>\n?')


def main(slug: str) -> None:
    live = ROOT / "site" / "sgv" / slug
    old = (live / "index.html").read_text(encoding="utf-8")
    faces = "\n".join(re.findall(r"@font-face\s*{[^}]*}", old))
    assert faces and "/fonts/" in faces, "no self-hosted fonts in the published page"
    city = rm.load_city(slug)
    v = rm.validate(city)
    val = dict(auc=v["models"][rm.SCORE]["auc"], auc_naive=v["models"]["Naive: past crash count"]["auc"], train=v["train"], test=v["test"],
               test_ksi=v["test_ksi"])
    tmp = Path(tempfile.mkdtemp()) / slug
    s = rr.build(slug, tmp, f"/sgv/{slug}", val, max_pages=PAGES, max_corridors=CORRIDORS, keep_table=True,
                 unsure=pages.load(ROOT / "data" / "sgv" / f"{slug}.js").get("unsure"))
    ids = set(pd.read_parquet(city.processed / "crashes.parquet", columns=["CASE_ID"])["CASE_ID"].astype(str))
    for p in tmp.rglob("index.html"):
        t = p.read_text(encoding="utf-8")
        t = GOOGLE.sub("", t).replace("<style>", "<style>\n" + faces + "\n", 1).replace("</head>", ANALYTICS + "\n</head>", 1)
        assert "fonts.googleapis" not in t and "fonts.gstatic" not in t and faces in t, f"{p}: fonts"
        assert not set(re.findall(r"\b\d{7,9}\b", t)) & ids, f"{p}: police case number on a public page"
        p.write_text(t, encoding="utf-8", newline="\n")
    before = {p.parent.name for p in live.rglob("index.html")}
    shutil.copytree(tmp, live, dirs_exist_ok=True)
    after = {p.parent.name for p in tmp.rglob("index.html")}
    for gone in before - after - {slug}:         # an address someone may have saved: send it to the city's list
        for p in live.rglob(f"{gone}/index.html"):
            p.write_text(MOVED.format(slug=slug, city=city.name), encoding="utf-8", newline="\n")
    top = s["table"].sort_values("rank").iloc[0]
    hub = ROOT / "site" / "sgv" / "index.html"
    h = hub.read_text(encoding="utf-8")
    h, n = re.subn(rf'<a href="/sgv/{slug}/[^"/]+/">[^<]*</a><span class="sub">score \d+ · [\d.]+ expected',
                   f'<a href="{top["url"]}">{top["title"].replace("&", "&amp;")}</a><span class="sub">score {int(top["score"])} · {top["eb_per_yr"]:.1f} expected', h)
    assert n == 1, f"{n} rows for {slug} on /sgv/"
    hub.write_text(h, encoding="utf-8", newline="\n")
    print(f"{city.name}: {s['pages']} corner pages, #1 {top['title']}; test AUC {val['auc']:.3f} vs {val['auc_naive']:.3f} for a plain count")
    print("new pages:", sorted(after - before), "| pages no longer made (now forward to the list):", sorted(before - after))


if __name__ == "__main__":
    main(sys.argv[1])

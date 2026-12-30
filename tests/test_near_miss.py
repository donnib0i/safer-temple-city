"""Near-miss reports: the API (node), the page builder, and the promises the words make."""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import build_sgv_site as B
import near_miss_pages as N

API = (ROOT / "api" / "near-miss.js").read_text(encoding="utf-8")
SQL = (ROOT / "db" / "near_misses.sql").read_text(encoding="utf-8")
COPY = N.read("copy/en.json")
PLACES = json.loads(N.PLACES.read_text(encoding="utf-8"))


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_api():
    r = subprocess.run(["node", "--test", str(ROOT / "tests" / "near_miss_api.test.mjs")], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stdout[-4000:] + r.stderr[-2000:]
    assert int(re.search(r"pass (\d+)", r.stdout)[1]) >= 30


@pytest.mark.parametrize("start,end", [("const EMOJI_GLUE", "const letters"), ("function clientIp", "async function readForm"),
                                       ("async function readForm", "function supabase"), ("function send(", "// What the page gets")])
def test_shared_helpers_match_reviews(start, end):
    src = (ROOT / "api" / "reviews.js").read_text(encoding="utf-8")
    code = src[src.index(start):src.index(end, src.index(start))].rstrip()
    assert code in API


def test_answers_are_the_same_list_everywhere():
    js = {k: re.findall(r"'([a-z-]+)'", re.search(rf"const {k} = (.*);", API)[1]) for k in ("KINDS", "WHO", "TIMES", "DAYS")}
    sql = {k: re.findall(r"'([a-z-]+)'", re.search(rf"\b{c}\b[^\n]*check \({c} (?:in|<@)([^\n]*)", SQL)[1])
           for k, c in dict(KINDS="kind", WHO="who", TIMES="time_of_day", DAYS="day_type").items()}
    form = dict(KINDS=list(COPY["kinds"]), WHO=list(COPY["who"]), TIMES=list(COPY["times"]), DAYS=list(COPY["days"]))
    assert js == sql == form
    errors = set(re.findall(r"error: '([a-z-]+)'", API)) - {"forbidden", "encoding"}      # those two never come from our form
    assert errors == set(COPY["js"]["errors"])


def test_what_we_say_we_keep_is_what_the_sql_does():
    said = " ".join(COPY["page"]["privacy"])
    assert "erased after 6 months" in said and "interval '180 days'" in SQL and "NOTE_DAYS = 180" in API
    assert "erased after about a day" in said and "interval '1 day'" in SQL
    assert "enable row level security" in SQL and "create policy" not in SQL.lower()
    assert "revoke all on public.near_misses from anon, authenticated" in SQL
    assert SQL.index("pg_advisory_xact_lock") < SQL.index("return 'duplicate'") < SQL.index("return 'limit'") < SQL.index("insert into")


def test_city_contacts():
    d = N.read("city_contacts.json")
    assert set(d["cities"]) == set(PLACES) and len(PLACES) == 21 and re.fullmatch(r"\d{4}-\d\d-\d\d", d["checked"])
    for slug, c in d["cities"].items():
        assert c["url"].startswith("https://") and c["source"].startswith("https://") and c["how"], slug
        assert "phone" not in c or re.fullmatch(r"\(626\) \d{3}-\d{4}", c["phone"]), slug
        assert c["confirmed"] or "phone" not in c, f"{slug}: a number we couldn't confirm"


def test_off_means_no_trace(monkeypatch):
    assert json.loads((ROOT / "config" / "near_miss.json").read_text())["on"] in (True, False)
    monkeypatch.setattr(sys, "argv", ["build_sgv_site.py"])
    monkeypatch.setattr(N, "ROOT", ROOT)
    v = B.vercel_json(["el-monte"])
    assert "functions" not in v and "geolocation=()" in json.dumps(v)
    on = N.vercel(v)
    assert "geolocation=(self)" in json.dumps(on["headers"][-2]) and on["headers"][-2]["source"] == "/report/(.*)"
    assert v == B.vercel_json(["el-monte"])


def test_button_is_hidden_until_the_api_answers():
    page = f'<html><head></head><body><main><section>map</section>{N.MAP_PAGE}</section></main></body></html>'
    s = N.add_button(page, "el-monte", "/x.js", COPY)
    assert re.search(r'<section id="nm-ask"[^>]* hidden>', s) and 'href="/report/#el-monte"' in s
    assert s.index("nm-ask") < s.index(N.MAP_PAGE)
    with pytest.raises(AssertionError, match="nowhere to put"):
        N.add_button("<html><head></head></html>", "el-monte", "/x.js", COPY)


def test_report_page(tmp_path):
    N.report_page(tmp_path, PLACES, COPY, N.read("city_contacts.json")["cities"])
    s = (tmp_path / "report" / "index.html").read_text(encoding="utf-8")
    assert '<form id="nm" hidden' in s and 'href="tel:911"' in s and s.index("tel:911") < s.index("<form")
    assert s.count("<option value=") == 21 + 3 and 'name="website"' in s
    assert not re.search(r"<script(?![^>]*(?:src=|application/json))", s) and not re.search(r"\son[a-z]+=", s)     # CSP
    d = json.loads(re.search(r'id="nm-data">(.*?)</script>', s, flags=re.S)[1])
    for c in d["cities"].values():
        assert (tmp_path / c["data"].lstrip("/")).is_file()


def test_safer_temple_city_build_leaves_near_miss_out():
    assert 'ignore_patterns("*near-miss*")' in (ROOT / "src" / "build_site.py").read_text(encoding="utf-8")
    assert not list((ROOT / "site").rglob("*near-miss*"))

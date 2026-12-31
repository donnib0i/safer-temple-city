"""/route/ : the page's route finder (node), the street file, the switch, and what the words may say. Synthetic town + the committed totals."""
import gzip
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import build_sgv_site as B
import route_pages as P

RAW = gzip.decompress((P.DATA / "graph.bin").read_bytes())
HEAD = json.loads(RAW[8:8 + int.from_bytes(RAW[4:8], "little")])


def arr(name):
    k, t, at, n = next(a for a in HEAD["arrays"] if a[0] == name)
    return np.frombuffer(RAW, "<" + t, n, 8 + int.from_bytes(RAW[4:8], "little") + at)


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_route_finder():
    r = subprocess.run(["node", "--test", str(ROOT / "tests" / "route_core.test.mjs")], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stdout[-4000:] + r.stderr[-2000:]
    assert int(re.search(r"pass (\d+)", r.stdout)[1]) == 6


def test_street_file():
    assert (P.DATA / "graph.bin").stat().st_size < 3e6
    assert len(HEAD["cities"]) == 21 and "temple-city" in HEAD["cities"]
    assert arr("s_a").max() < len(arr("node_lon")) and arr("node_j").max() < len(arr("j_n"))
    assert (arr("j_risk") > 0).all(), "a corner with no crashes on record must not count as zero risk"
    assert (HEAD["cap_share"], HEAD["cap_s"]) == (.2, 240)
    # totals per place only: nothing that dates or describes a single crash
    assert {a[0] for a in HEAD["arrays"] if a[0].endswith("_n") or "crash" in a[0] or "year" in a[0]} == {"j_n", "s_n"}


@pytest.fixture(scope="module")
def html(tmp_path_factory):
    out = tmp_path_factory.mktemp("site")
    P.page(out)
    s = (out / "route" / "index.html").read_text(encoding="utf-8")
    d = json.loads(re.search(r'id="rt-data">(.*?)</script>', s, flags=re.S)[1])
    for f in (d["core"], d["worker"], d["file"]):
        assert (out / f.lstrip("/")).is_file()
    return s


def test_page_fits_the_security_policy_and_calls_nobody(html):
    assert not re.search(r"<script(?![^>]*(?:src=|application/json))", html) and not re.search(r"\son[a-z]+=", html)
    code = "".join((P.SRC / f).read_text(encoding="utf-8") for f in ("core.js", "worker.js", "route.js"))
    assert "http" not in code.replace("https://", "http") and "geolocation" not in code and "localStorage" not in code
    assert re.findall(r"fetch\((.*?)\)", code) == ["m.file"]


def test_never_promises_safety(html):
    words = html + (P.SRC / "route.js").read_text(encoding="utf-8")
    assert not re.search(r"\bsafe(st|ly|ty)?\b", re.sub(r"<style>.*?</style>", "", words, flags=re.S), flags=re.I)
    assert "safer" not in re.sub(r"Safer SGV|safer-sgv", "", words).lower()
    for must in ("isn't a prediction", "closures", "not for use while driving", "OpenStreetMap", "TIMS", "No freeways"):
        assert must in html.replace("&#39;", "'"), must


def test_numbers_on_the_page_are_the_tested_ones(html):
    t = json.loads((P.DATA / "tested.json").read_text())
    for say in (f"{t['fewer']}% fewer crashes per trip", f"{t['lo']} to {t['hi']}%", f"{t['least']} to {t['most']}%", f"worse on {t['worse']}%"):
        assert say in html
    doc = (ROOT / "docs" / "safer_route.md").read_text(encoding="utf-8")
    assert f"-{t['fewer']}" in doc


def test_off_by_default_and_no_trace(monkeypatch):
    assert json.loads((ROOT / "config" / "route.json").read_text()) == {"on": False}
    monkeypatch.setattr(sys, "argv", ["build_sgv_site.py"])
    assert not P.is_on()
    v = B.vercel_json(["el-monte"])
    assert ".bin" not in json.dumps(v) and ".bin" in json.dumps(P.vercel(v)) and v == B.vercel_json(["el-monte"])
    monkeypatch.setattr(sys, "argv", ["build_sgv_site.py", "--route"])
    assert P.is_on()
    assert P.HOME in (ROOT / "site_src" / "sgv_city" / "home.html.j2").read_text(encoding="utf-8")

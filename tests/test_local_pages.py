"""School and road page figures: recounted from the rows the city maps show, and broken on purpose to see the build stop."""
import copy
import json
import re
import sys
from pathlib import Path

import networkx as nx
import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import local_pages as lp                        # noqa: E402
import local_pages_data as L                    # noqa: E402
from public_place import public_place           # noqa: E402

SCHOOLS = json.loads((ROOT / "data/local/schools.json").read_text(encoding="utf-8"))["schools"]
ROADS = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((ROOT / "data/local/roads").glob("*.json"))]
HOURS = 15


def school(**over):
    """Five crashes about 100 m from the school and one about 600 m away (ring 2 only)."""
    z = dict(n=5, ksi=1, killed=0, after=2, kid=2, after_kid=1, arrive=1)
    h = dict(z, n=6)
    hours, kids = [0] * HOURS, [0] * HOURS
    hours[1], hours[8], hours[9], hours[13] = 1, 1, 1, 3
    kids[8], kids[13] = 1, 1
    return dict(dict(slug="test", published=False, lat=34.0, lon=-118.0, q=z, h=h, hours=hours, hours_kid=kids, corners=[]), **over)


def points():
    near = [(34.0009, -118.0, 1 if i == 0 else 3, lp.KID if i < 2 else 0) for i in range(5)]
    return np.array(near + [(34.0054, -118.0, 3, 0), (34.02, -118.0, 1, lp.KID)], float)


def test_school_figures_match_the_map_rows():
    lp.check_school(school(), points())


@pytest.mark.parametrize("ring, key, value", [("q", "n", 9), ("h", "n", 3), ("h", "ksi", 4), ("h", "kid", 6), ("h", "arrive", 2), ("h", "after", 5)])
def test_a_wrong_school_figure_stops_the_build(ring, key, value):
    s = school()
    s[ring][key] = value
    with pytest.raises(AssertionError):
        lp.check_school(s, points())


def corner(title, x, wb, crashes, city="alhambra"):
    return dict(title=title, city=city, x_ft=float(x), y_ft=0.0, lat=34.0, lon=-118.0, straight=float(x), node=None, wb=wb, crashes=crashes, ksi=0, kid=0)


def test_corners_to_watch_order(monkeypatch):
    monkeypatch.setattr(L, "report_url", lambda *a: None)
    k = pd.DataFrame([corner("Most crashes", 400, 0, 30), corner("Walkers hit", 900, 3, 5), corner("Same spot", 950, 2, 4, "rosemead"),
                      corner("One crash", 100, 1, 1), corner("Some", 1500, 1, 9)])
    got = L.watch(k, {}, nx.Graph(), {"alhambra": "Alhambra", "rosemead": "Rosemead"})
    assert [c["title"] for c in got] == ["Walkers hit", "Some", "Most crashes"]     # not the lone crash, not the twin
    assert got[0]["feet"] == 900 and not got[0]["walk"]                             # no walking route found: straight line, and says so


def test_corner_on_a_city_line_is_counted_once(monkeypatch):
    monkeypatch.setattr(L, "report_url", lambda *a: None)
    row = lambda city, x, n, cross: dict(corner("A & B", x, 1, n, city), street_names=["VALLEY BLVD", cross], ft=100.0)
    out = L.same_corners(pd.DataFrame([row("alhambra", 0, 7, "GARFIELD AVE"), row("rosemead", 50, 4, "GARFIELD AVE"), row("rosemead", 60, 2, "OTHER ST")]), {"VALLEY BLVD"})
    assert [(o["crashes"], o["cities"]) for o in out] == [(11, ["alhambra", "rosemead"]), (2, ["rosemead"])]


def test_unsure_irwindale_corner_is_never_named():
    unsure = lambda t: "Arrow Hwy" in t and "Live Oak" in t
    assert not [c["title"] for s in SCHOOLS for c in s["corners"] if unsure(c["title"])]
    assert not [c["title"] for r in ROADS for c in r["corners"] if unsure(c["title"])]


def test_every_road_adds_up():
    assert 10 <= len(ROADS) <= 15
    for r in ROADS:
        everything = {"x": {"rows": r["rows"]}}
        lp.check_road(r, everything)
        broken = copy.deepcopy(r)
        broken["figures"]["crashes"] += 1
        with pytest.raises(AssertionError):
            lp.check_road(broken, everything)


def test_road_corners_are_on_the_road():
    for r in ROADS:
        ends = [n.rsplit(" ", 1)[0] for n in r["names"]]
        for c in r["corners"]:
            assert any(e in c["title"] for e in ends), (r["slug"], c["title"])


def test_nothing_private_in_the_road_rows():
    for r in ROADS:
        assert all(public_place(p) == p for p in r["places"]), r["slug"]
        assert all(re.fullmatch(r"[A-Z][a-z]{2} \d{4} · .*", x[4]) for x in r["rows"]), r["slug"]
    for p in (ROOT / "data/local").rglob("*.json"):
        assert not re.search(r"\d{4}-\d\d-\d\d|\d{1,2}/\d{1,2}/\d{2,4}", p.read_text(encoding="utf-8")), p.name


def test_school_list_is_whole():
    slugs = [s["slug"] for s in SCHOOLS]
    assert len(slugs) == len(set(slugs)) == 326
    for s in SCHOOLS:
        assert s["q"]["n"] <= s["h"]["n"] and s["q"]["kid"] <= s["h"]["kid"] <= s["h"]["n"], s["slug"]
        assert all(c["crashes"] >= 2 for c in s["corners"]), s["slug"]

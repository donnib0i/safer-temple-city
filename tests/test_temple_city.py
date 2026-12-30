"""Temple City on Safer SGV: built from the published map, never guessing what that map doesn't have. A made-up town, plus one
check that the committed file still says what the published pages say."""
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import build_sgv_site as B
import sgv_city_pages as P
import temple_city_public as T
from public_place import public_place
from test_sgv_city_pages import city, words

SAYS = ("<p>42 Injury crashes 3 People killed 5 Seriously injured</p><p>6 of the 42 crashes killed or seriously injured someone.</p>"
        "<p>8 crashes on weekdays from 3 to 6 PM, more than any other 3 hours of the week</p>"
        "<p>2 crashes have a recorded location far outside the city (likely a data-entry error), so the map shows 40 of the 42.</p>"
        "<p>3 people were killed. The map shows 2: 1 more death is in the records.</p>"
        "<p>Serious-injury counts before 2018 are low because of a change in how injuries were recorded.</p>")


def map_rows():
    """40 crashes in the published map's own shape: 2 fatal, 4 severe (all 6 hit someone walking), 8 after school, 2 more on a bike."""
    out = []
    for i in range(40):
        fatal, severe = i < 2, i < 6
        flags = (1 if severe else 2 if i < 8 else 0) | (32 if i % 5 == 0 else 0)
        out.append([34.0 + .001 * (i % 4 == 0), -118.0, 0 if fatal else 1 if severe else 3, flags, f"{'Jan' if i else 'Jun'} {2026 - i % 12} · {'4 PM–5' if i % 5 == 0 else '11 AM–12'} PM",
                    0, i % 2, "Oak St & Pine St" if i % 4 == 0 else "Oak St & Elm St", int(fatal), int(not fatal)])
    return out


def town():
    f, rows = T.figures(map_rows(), ["Broadside", "Rear end"], T.published(SAYS))
    places = sorted({r[5] for r in rows})
    base = city()
    return dict(name="Temple City", slug="temple-city", source="TIMS", tims=True, who_label="Kind of collision", school_first="Jan 2016", figures=f,
                rows=[r[:5] + [places.index(r[5])] + r[6:] for r in rows], who=["Broadside", "Rear end"], places=places, major=[], minor=[], freeway=[],
                boundary=base["boundary"], corridors=[dict(name="Oak St", slug="oak-st", corners=2, crashes=40, ksi=6)],
                corners=[dict(name="Oak St & Elm St", slug="oak-st-and-elm-st", score=99, crashes=30, ksi=5, wb=6, lat=34.0, lon=-118.0)])


def render(tmp_path, d):
    P.check_data(d)
    C = P.context(d, {"temple-city": [dict(slug="s", name="Oak School", kind="Public", kids=3, lat=34.0, lon=-118.0)]}, {})
    (tmp_path / "temple-city").mkdir()
    P.city_page(tmp_path, C, ["/a.js", "/b.js"])
    return C, (tmp_path / "temple-city" / "index.html").read_text(encoding="utf-8")


def test_figures_are_counted_from_the_rows():
    f, rows = T.figures(map_rows(), ["Broadside", "Rear end"], T.published(SAYS))
    assert (f["crashes"], f["mapped"], f["unmapped"]) == (42, 40, 2)
    assert (f["killed"], f["killed_mapped"], f["serious"], f["ksi"]) == (3, 2, 5, 8)               # people
    assert (f["fatal_crashes"], f["serious_crashes"], f["ksi_crashes"]) == (2, 4, 6)               # crashes
    assert (f["wb"], f["wb_ksi_crashes"], f["after"]) == (8, 6, 8)
    assert (f["first"], f["last"]) == ("Jan 2015", "Jun 2026") and sum(f["by_year"]) == 40 and f["by_hour"][16] == 8 and f["by_hour"][11] == 32
    assert "dark" not in f and rows[0][8] == 0 and rows[0][9] == 2026                               # collision type, then the year


@pytest.mark.parametrize("text,out", [("Jan 2015 · 4 PM–5 PM", (2015, 1, 16)), ("Dec 2020 · 12 AM–1 AM", (2020, 12, 0)), ("Jul 2019 · 12 PM–1 PM", (2019, 7, 12))])
def test_month_and_hour(text, out):
    assert T.when(text) == out


@pytest.mark.parametrize("text", ["Jan 14, 2015 · 4 PM–5 PM", "Jan 2015", "Jan 2015 · 4:12 PM"])
def test_exact_dates_and_missing_times_stop_the_build(text):
    with pytest.raises(AssertionError, match="not month"):
        T.when(text)


@pytest.mark.parametrize("change", [lambda r: r.pop(), lambda r: r[0].__setitem__(8, 2), lambda r: r[7].__setitem__(2, 1), lambda r: r[5].__setitem__(3, 1),
                                    lambda r: r[9].__setitem__(3, 64)])
def test_rows_that_disagree_with_the_published_page_stop_the_build(change):
    rows = map_rows()
    change(rows)        # a crash lost, one more death, one more severe crash, one fewer after school, an after-dark flag nobody published
    with pytest.raises(AssertionError):
        T.figures(rows, ["Broadside", "Rear end"], T.published(SAYS))


def test_a_corner_needs_its_name_and_its_counts_to_match():
    c = [dict(name="Oak St & Elm St", crashes=30, ksi=5)]
    T.corner_points(c, [[34.1, -118.1, "Oak St & Elm St", 1, 0], [34.0, -118.0, "Oak St & Elm St", 30, 5]])
    assert (c[0]["lat"], c[0]["lon"]) == (34.0, -118.0)
    with pytest.raises(AssertionError, match="0 intersections"):
        T.corner_points(c, [[34.0, -118.0, "Oak St & Elm St", 29, 5]])


@pytest.mark.parametrize("key", ["killed_mapped", "serious_crashes", "wb", "wb_ksi_crashes", "after", "ksi"])
def test_the_page_build_recounts_too(key):
    d = town()
    d["figures"][key] += 1
    with pytest.raises(AssertionError):
        P.check_data(d)


def test_page_says_what_it_has_and_nothing_else(tmp_path):
    C, page = render(tmp_path, town())
    t = words(page)
    assert "3 people were killed. 5 were seriously injured." in t
    assert "2 crashes killed someone and 4 more left someone seriously injured" in t and "The lights show 2 of the 3 deaths" in t
    assert "8 of the crashes here hit someone walking or biking" in t                # 6 severe crashes: too few for percentages
    assert 'data-view="dark"' not in page and 'data-view="after"' in page
    assert re.findall(r"[^.]*\bdark\b[^.]*\.", t) == [" Our Temple City records don't say which crashes happened after dark, so there's no filter for it."]
    assert "TIMS" in t and "don't compare them" in t and "can't be compared directly" in t and "no usable location" not in t
    assert "California Highway Patrol crash records" not in t                        # that's the other cities' source line
    assert "2 to 6 PM, Jan 2016 to Jun 2026" in t and "42 crashes from Jan 2015 to Jun 2026" in t      # school counts start later
    js = next((tmp_path / "data").glob("temple-city.*.js")).read_text(encoding="utf-8")
    assert '"who_label":"Kind of collision"' in js


def test_percentages_only_with_enough_severe_crashes(tmp_path, monkeypatch):
    monkeypatch.setattr(P, "SMALL", 6)
    _, page = render(tmp_path, town())
    assert "20% of the lights here, but 100% of the ones that killed or seriously injured someone" in words(page)


def test_other_cities_keep_their_wording(tmp_path):
    C = P.context(city(), {}, {"el-monte": dict(starred=False)})
    (tmp_path / "el-monte").mkdir()
    P.city_page(tmp_path, C, ["/a.js", "/b.js"])
    page = (tmp_path / "el-monte" / "index.html").read_text(encoding="utf-8")
    assert 'data-view="dark"' in page and "TIMS" not in page and "California Highway Patrol crash records" in page
    assert "who_label" not in next((tmp_path / "data").glob("el-monte.*.js")).read_text(encoding="utf-8")


def test_home_counts_temple_city_on_its_own(tmp_path):
    cities = {"el-monte": P.context(city(), {}, {"el-monte": dict(starred=False)}), "temple-city": P.context(town(), {}, {})}
    P.home_page(tmp_path, cities, {"el-monte": "El Monte", "temple-city": "Temple City"}, {})
    page = (tmp_path / "index.html").read_text(encoding="utf-8")
    t = words(page)
    assert "62 crashes in 1 San Gabriel Valley cities, Jan 2016 to Jun 2026" in t               # 62, not 62 + 42
    assert "Temple City has 42 more since Jan 2015, counted from a different source" in t and "Temple City is not in those totals." in t
    assert "Temple City42 crashes since Jan 20158 people killed or seriously hurtDifferent source and dates" in t
    assert "Map coming" not in t and 'class="soon"' not in page


def test_only_temple_city_may_differ():
    other = P.context(dict(town(), slug="el-monte", name="El Monte"), {}, {})
    with pytest.raises(AssertionError, match="only Temple City"):
        P.home_page(Path("unused"), {"el-monte": other}, {"el-monte": "El Monte"}, {})
    late = city()
    late["figures"]["first"] = "Jan 2017"
    with pytest.raises(AssertionError, match="different months"):       # the rule for the 20 still holds
        P.home_page(Path("unused"), {"a": P.context(city(), {}, {"el-monte": dict(starred=False)}), "b": P.context(late, {}, {"el-monte": dict(starred=False)})},
                    {"a": "A", "b": "B"}, {})


def test_old_temple_city_links_go_to_the_ranked_list():
    s = B.rewrite('<nav aria-label="Main"><a href="/risk/">Risk scores</a><a href="/map/">Crash map</a></nav><a href="/risk/a-and-b/">r</a>', temple_city=True)
    t = B.to_corners(s, ["temple-city"], "temple-city")
    assert t.startswith('<nav aria-label="Main"><a href="/temple-city/">Crash map</a><a href="/temple-city/corners/">Risk scores</a></nav>')
    assert '"/temple-city/a-and-b/"' in t


def test_the_committed_file_matches_the_published_pages():
    d = P.load(P.DATA / "temple-city.js")
    P.check_data(d)
    p = T.payload(T.MAP.read_text(encoding="utf-8"))
    f, rows = T.figures(p["crashes"]["rows"], p["crashes"]["types"], T.published(T.MAP.read_text(encoding="utf-8")))
    assert json.loads(json.dumps(f)) == d["figures"] and [r[:5] + r[6:] for r in rows] == [r[:5] + r[6:] for r in d["rows"]]
    assert [public_place(r[5]) for r in rows] == [d["places"][r[5]] for r in d["rows"]]

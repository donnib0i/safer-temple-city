"""Safer SGV design A: the page generator. A made-up city, no crash data needed."""
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import build_sgv_site as B
import sgv_city_pages as P


def city(n=60, fatal=1, unmapped=2):
    """A square town: every crash at Oak & Elm except a few at Oak & Pine. Row = what src/city_map_data.py writes."""
    rows, years = [], list(range(2016, 2027))
    for i in range(n):
        dead = i < fatal
        rows.append([34.0 + .001 * (i % 5 == 0), -118.0, 0 if dead else 3, 64 * (i % 2) + (i % 4 == 0),
                     "Jan 2016 · 4 PM–5 PM", int(i % 5 == 0), int(dead), int(not dead), 0, years[i % 11]])
    by = [sum(r[9] == y for r in rows) for y in years]
    by[0] += unmapped
    dark, wb = sum(bool(r[3] & 64) for r in rows), sum(bool(r[3] & 1) for r in rows)
    f = dict(crashes=n + unmapped, mapped=n, unmapped=unmapped, killed=fatal, serious=0, ksi=fatal, hurt=n + unmapped, wb_ksi=fatal,
             wb_hurt=max(wb, fatal), ksi_crashes=fatal, dark=dark, dark_ksi=sum(r[2] == 0 and bool(r[3] & 64) for r in rows), after=0, ped=wb, bike=0, kids_hurt=0, seniors_hurt=0,
             by_year=by, years=years, by_hour=[0] * 16 + [n] + [0] * 7, first="Jan 2016", last="Jun 2026")
    return dict(name="El Monte", slug="el-monte", source="x", figures=f, rows=rows, who=["2 drivers"], places=["Oak St & Elm St", "Oak St & Pine St"],
                boundary=[[-118.01, 33.99, -117.99, 33.99, -117.99, 34.01, -118.01, 34.01]], major=[], minor=[], freeway=[],
                corners=[dict(name="Oak St & Elm St", slug="oak-st-and-elm-st", score=100, crashes=48, ksi=1, wb=12),
                         dict(name="Fir St & Ash St", slug=None, score=90, crashes=1, ksi=0, wb=0)],
                corridors=[dict(name="Elm St", slug="elm-st", corners=1, crashes=48, ksi=1), dict(name="Oak St", slug="oak-st", corners=2, crashes=60, ksi=1)])


def render(tmp_path, d, schools=None):
    P.check_data(d)
    C = P.context(d, schools or {}, {"el-monte": dict(starred=False)})
    (tmp_path / "el-monte").mkdir()
    P.city_page(tmp_path, C, ["/a.js", "/b.js"])
    return C, (tmp_path / "el-monte" / "index.html").read_text(encoding="utf-8")


def words(page):
    body = re.sub(r"<(style|svg|script)\b.*?</\1>", "", page[page.index("<body>"):], flags=re.S)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", body))


def test_page_text_is_in_the_html_and_counts_are_labelled(tmp_path):
    C, page = render(tmp_path, city())
    t = words(page)
    assert "62 crashes from Jan 2016 to Jun 2026" in t and "60 crashes on the map" in t and "2 more have no usable location" in t
    assert "1 person was killed." in t and "Of those" not in t
    assert "1 crashNone hit someone walking or biking" in t                    # one crash, not "1 crashes"
    assert [c["name"] for c in C["corridors"]] == ["Oak St", "Elm St"] and "--w:100.0%" in page     # busiest street first, longest bar
    assert "After-school crashes near schools" not in t and 'name="schools"' not in page              # no schools: no empty section, no dead switch
    assert "<b>" not in C["say"]["dark_h"] and "%" not in t                     # 1 severe crash: counts, not percentages


def test_plural_people(tmp_path):
    _, page = render(tmp_path, city(fatal=3))
    assert "Of those 3 people, 3 were walking or on a bike." in words(page) and "3 people were hurt in 3 crashes." in words(page)


def test_no_deaths_and_nothing_unmapped(tmp_path):
    _, page = render(tmp_path, city(fatal=0, unmapped=0))
    t = words(page)
    assert "No one was killed." in t and "no usable location" not in t


def test_build_fails_when_a_figure_and_the_data_disagree(tmp_path):
    C, page = render(tmp_path, city())
    assert P.check_page(page, C, "x") > 10
    with pytest.raises(AssertionError, match="figures.crashes shows 63"):
        P.check_page(page.replace(">62<", ">63<", 1), C, "x")
    with pytest.raises(AssertionError, match="no source"):
        P.check_page(page.replace("These streets can be", "These 412 streets can be"), C, "x")


@pytest.mark.parametrize("key,by", [("crashes", 1), ("mapped", -1), ("dark", -1), ("ksi", 1), ("ksi_crashes", 5)])
def test_build_fails_when_the_rows_dont_add_up(key, by):
    d = city()
    d["figures"][key] += by
    with pytest.raises(AssertionError):
        P.check_data(d)


def test_build_fails_on_an_exact_date():
    d = city()
    d["rows"][0][4] = "Jan 14, 2016"
    with pytest.raises(AssertionError, match="exact date"):
        P.check_data(d)


@pytest.mark.parametrize("report,shown", [
    ("1505 Dove Ct, 50 ft N of Villa Highlands Dr", "1500 block of Dove Ct, 50 ft N of Villa Highlands Dr"),
    ("Virginia Rd & Virginia Rd 1115", "Virginia Rd, 1100 block"),
    ("8640 Rush St Rosemead- Ca 91770, 35 ft S of Rush St", "8600 block of Rush St, 35 ft S of Rush St"),
    ("3818 Peck Rd & Not Stated", "3800 block of Peck Rd"),
    ("Rte 66 & Rte 66 422", "Rte 66, 400 block"),
    ("Peck Rd & Valley Blvd", "Peck Rd & Valley Blvd"), ("Lone Hill Ave, 100 ft N of Rt 210", "Lone Hill Ave, 100 ft N of Rt 210"),
    ("Avenue 64 & La Loma Rd", "Avenue 64 & La Loma Rd"), ("Ramona Blvd & 710 S On Ramp", "Ramona Blvd & 710 S On Ramp"),
])
def test_no_house_numbers(report, shown):
    assert P.public_place(report) == shown and P.public_place(shown) == shown      # cleaning twice changes nothing


def test_corner_is_placed_where_its_reports_are():
    d = city()
    assert P.locate("Oak St & Elm St", d) == (34.0, -118.0)
    assert P.locate("Oak St & Nowhere Ave", d) is None          # never guess a spot
    d["places"] += ["Oak St, 20 ft N of Fir St", "Oak St, 900 ft N of Ash St"]
    d["rows"] += [[34.005, -118.0, 3, 0, "", 2, 0, 1, 0, 2020], [34.006, -118.0, 3, 0, "", 3, 0, 1, 0, 2020]]
    assert P.locate("Oak St & Fir St", d) == (34.005, -118.0)
    assert P.locate("Oak St & Ash St", d) is None
    d["rows"] += [[34.0, -117.992, 3, 0, "", 0, 0, 1, 0, 2020]] * 3     # the two streets meet again, further east
    assert P.locate("Oak St & Elm St (east end)", d)[1] == -117.992 and P.locate("Oak St & Elm St (west end)", d)[1] == -118.0


def test_under_counted_years():
    by = {y: 100 for y in range(2016, 2027)} | {2023: 50}
    assert P.under_counted(by, False) == [2023]
    small = {y: 12 for y in range(2016, 2027)} | {2024: 8}
    assert P.under_counted(small, False) == [] and P.under_counted(small, True) == [2024]
    assert P.years_text([2016]) == "2016" and P.years_text([2023, 2024]) == "2023 and 2024"
    assert P.years_text([2019, 2022, 2023]) == "2019, 2022 and 2023"
    assert P.years_text([2016, 2017, 2018, 2023]) == "2016 to 2018 and 2023"


def test_old_links_go_to_the_ranked_list():
    s = '<nav aria-label="Main"><a href="/el-monte/">Risk scores</a></nav><a class="city" href="/el-monte/">x</a>' \
        '<a href="/el-monte/a-and-b/">r</a><a href="/azusa/">z</a>'
    t = B.to_corners(s, ["el-monte"], "el-monte")
    assert '<a href="/el-monte/">Crash map</a><a href="/el-monte/corners/">Risk scores</a>' in t
    assert 'class="city" href="/el-monte/"' in t and '"/el-monte/a-and-b/"' in t and '"/azusa/"' in t


def test_home_has_no_crash_rows_and_marks_missing_cities(tmp_path):
    C = P.context(city(), {}, {"el-monte": dict(starred=False)})
    P.home_page(tmp_path, {"el-monte": C}, {"el-monte": "El Monte", "temple-city": "Temple City"}, {"temple-city": C["boundary"]})
    page = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "window.CITY" not in page and "34.0" not in page and "/data/" not in page
    assert "Temple CityMap coming" in words(page) and "Temple City is not in these totals yet" in words(page)


def test_every_city_file_in_the_repo_adds_up():
    files = sorted(P.DATA.glob("*.js"))
    assert files
    for js in files:
        d = P.load(js)
        P.check_data(d)
        # Temple City used to be kept out by name: its source isn't the others'. It has a page now, so it must carry the mark
        # that keeps it out of their totals (test_temple_city.py checks the totals), and no other city may.
        assert d["slug"] == js.stem and bool(d.get("tims")) == (js.stem == "temple-city")


def test_schools_file_matches_the_published_briefs():
    s = json.loads((P.SRC / "schools.json").read_text(encoding="utf-8"))
    assert sum(map(len, s.values())) == sum(p.is_dir() for p in (ROOT / "site" / "schools").iterdir())


def test_the_scored_intersection_beats_the_guess(tmp_path):
    d = city()
    d["corners"][0].update(lat=34.002, lon=-118.001)
    C, _ = render(tmp_path, d)
    assert (C["corners"][0]["lat"], C["corners"][0]["lon"]) == (34.002, -118.001)
    assert C["corners"][1]["lat"] is None                       # nothing places it: listed, but no map button


def test_short_house_numbers_are_dropped():
    from public_place import public_place
    assert public_place("49 S Rosemead Blvd, 42 ft W of Rosemead Blvd") == "S Rosemead Blvd, 42 ft W of Rosemead Blvd"
    for same in ("10 Off Ramp & New Ave", "5th Ave & Main St", "1500 block of Dove Ct"):
        assert public_place(same) == same


def test_streets_that_cross_twice():
    """Irwindale's Arrow Hwy & Live Oak Ave: the pin goes to the named end, and unplaceable crashes are counted once, apart."""
    import pandas as pd
    import sgv_corner_points as cp
    west, east = (34.113, -117.991), (34.107, -117.963)
    assert cp.far_end([west, east], "east") == east and cp.far_end([west, east], "west") == west
    assert cp.far_end([west, east], "north") == west and cp.far_end([west, east], "south") == east
    df = pd.DataFrame(dict(PRIMARY_RD=["ARROW HWY", "LIVE OAK AV", "ARROW HWY", "ARROW HWY", "ARROW HWY"],
                           SECONDARY_RD=["LIVE OAK AV", "ARROW HWY", "LIVE OAK AV", "MAINE AV", None],
                           GEOCODE_METHOD=["pair_ambiguous", "pair_ambiguous", "name_pair", "pair_ambiguous", "pair_ambiguous"],
                           lat=[None, 34.1, 34.107, None, None], coord_outlier=[False, True, False, False, False]))
    assert cp.unsure(df, [{"name": "Arrow Hwy & Live Oak Ave (east end)"}]) == dict(name="Arrow Hwy & Live Oak Ave", crashes=2)
    assert cp.unsure(df, [{"name": "Arrow Hwy & Maine Ave"}]) is None

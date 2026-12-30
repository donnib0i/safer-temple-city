"""Following a road across city lines (src/corridors.py), on made-up streets."""
import pytest
from shapely.geometry import LineString

import corridors as co
import local_pages_data as L


def st(a, b, *pts):
    return a, b, LineString(pts)


@pytest.mark.parametrize("raw, name", [
    ("1301 W VALLEY BLVD", "VALLEY BLVD"), ("Valley Boulevard", "VALLEY BLVD"), ("1200 BLOCK OF S PECK ROAD", "PECK RD"),
    ("HUNTINGTON DR E/B", "HUNTINGTON DR"), ("RT 10 WB", "RT 10"), ("STATE ROUTE 39", "RT 39"), ("nan", ""), (None, ""),
])
def test_road_name(raw, name):
    assert co.road_name(raw) == name


def test_says_accepts_the_short_name_only():
    assert co.says("VALLEY", {"VALLEY BLVD"}) and co.says("500 E VALLEY BL", {"VALLEY BLVD"})
    assert not co.says("VALLEY VIEW AVE", {"VALLEY BLVD"}) and not co.says("", {"VALLEY BLVD"})
    assert not co.says("SAN GABRIEL RIVER PKWY", {"SAN GABRIEL BLVD"})


def test_street_with_two_names():
    assert co.has_name("LAS TUNAS DR / MAIN ST", {"MAIN ST"}) and not co.has_name("MAIN ST EAST", {"MAIN ST"}) and not co.has_name(None, {"MAIN ST"})


def test_pieces_join_in_order_whichever_way_they_were_drawn():
    line = co.centerline([st("c", "b", (2000, 0), (1000, 0)), st("a", "b", (0, 0), (1000, 0)), st("c", "d", (2000, 0), (3000, 0))], "we", 500)
    assert line.feet == pytest.approx(3000) and line.gaps == []
    assert line.point(0).x == 0 and line.point(3000).x == 3000
    assert line.at(1500, 40) == (pytest.approx(1500), pytest.approx(40))


def test_south_to_north():
    line = co.centerline([st("t", "m", (0, 2000), (0, 1000)), st("m", "b", (0, 1000), (0, 0))], "sn", 500)
    assert (line.point(0).y, line.point(line.feet).y) == (0, 2000)


def test_a_missing_stretch_is_bridged_and_kept_as_a_gap():
    line = co.centerline([st("a", "b", (0, 0), (1000, 0)), st("c", "d", (3000, 0), (5000, 0))], "we", 2500)
    assert line.feet == pytest.approx(5000) and line.gaps == [(pytest.approx(1000), pytest.approx(3000))]


def test_a_far_road_with_the_same_name_is_left_out():
    line = co.centerline([st("a", "b", (0, 0), (5000, 0)), st("x", "y", (20000, 9000), (22000, 9000))], "we", 2500)
    assert line.feet == pytest.approx(5000) and line.gaps == []


def test_a_divided_road_is_one_road_not_there_and_back():
    top = [st(f"n{i}", f"n{i+1}", (i * 1000, 80), (i * 1000 + 1000, 80)) for i in range(4)]
    low = [st(f"s{i+1}", f"s{i}", (i * 1000 + 1000, 0), (i * 1000, 0)) for i in range(4)]
    assert co.centerline(top + low, "we", 500).feet == pytest.approx(4000, abs=100)


def test_no_pieces_fails_loudly():
    with pytest.raises(AssertionError):
        co.centerline([], "we", 500)


def test_cut_at_city_lines_without_slivers():
    line = co.Line(LineString([(0, 0), (10000, 0)]))
    area = lambda x, y: "b" if 3000 < x < 3300 or x > 6000 else "a"      # a short weave over the border, then a real crossing
    legs = co.runs(line, area)
    assert [r["area"] for r in legs] == ["a", "b"]
    assert legs[0]["a"] == 0 and legs[0]["b"] == legs[1]["a"] == pytest.approx(6100, abs=101) and legs[1]["b"] == pytest.approx(10000)


def leg(area, a, b):
    return dict(area=area, a=a, b=b)


def test_road_page_starts_and_ends_inside_a_city():
    assert L.trim([leg("outside", 0, 900), leg("alhambra", 900, 9000), leg("outside", 9000, 9500)]) == (900, 9000)
    # a scrap past a long break isn't the same road any more; a long stretch past a short break is
    assert L.trim([leg("a", 0, 9000), leg("break", 9000, 12000), leg("a", 12000, 13000)]) == (0, 9000)
    assert L.trim([leg("a", 0, 9000), leg("break", 9000, 11000), leg("a", 11000, 19000)]) == (0, 19000)


def test_a_break_is_only_called_one_when_it_is_long_and_between_known_streets():
    long, short = L.BREAK_MIN_FT + 500, L.BREAK_MIN_FT - 500
    assert [r["area"] for r in L.no_false_breaks([leg("a", 0, 5000), leg("break", 5000, 5000 + long), leg("b", 5000 + long, 20000)])] == ["a", "break", "b"]
    joined = L.no_false_breaks([leg("a", 0, 5000), leg("break", 5000, 5000 + short), leg("a", 5000 + short, 20000)])
    assert joined == [leg("a", 0, 20000)]
    assert [r["area"] for r in L.no_false_breaks([leg("a", 0, 5000), leg("break", 5000, 5000 + long), leg("outside", 5000 + long, 20000)])] == ["a", "outside"]

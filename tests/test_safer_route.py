"""Lower-crash route: routing on a tiny made-up town, cost math, the train/test split and the detour cap. No real records."""
import numpy as np
import pandas as pd
import pytest

import safer_route_graph as G
import safer_route_model as M
import safer_route_paths as R

# A 3 x 3 grid of corners about 1,000 ft apart. Middle row is a big one, top row is one-way to the east.
#   7 - 8 - 9
#   4 - 5 - 6
#   1 - 2 - 3
STEP_LAT, STEP_LON = 0.00275, 0.0033


def town(relations=(), extra=()):
    nodes = [dict(type="node", id=1 + c + 3 * r, lat=34.05 + r * STEP_LAT, lon=-118.05 + c * STEP_LON) for r in range(3) for c in range(3)]
    way = lambda i, ns, cls, **t: dict(type="way", id=i, nodes=ns, tags=dict(highway=cls, name=f"Street {i}") | t)
    ways = [way(11, [1, 2, 3], "residential"), way(12, [4, 5, 6], "primary"), way(13, [7, 8, 9], "residential", oneway="yes"),
            way(21, [1, 4, 7], "residential"), way(22, [2, 5, 8], "residential"), way(23, [3, 6, 9], "residential")]
    return dict(elements=nodes + ways + list(extra) + [dict(type="relation", id=900 + i, tags=dict(type="restriction", restriction=k), members=[
        dict(type="way", ref=a, role="from"), dict(type="node", ref=n, role="via"), dict(type="way", ref=b, role="to")]) for i, (k, a, n, b) in enumerate(relations)])


def route(g, a, b, arc=None, turn=None):
    arcs = g.arcs()
    t = G.turns(g, arcs)
    sec, tsec = G.drive_seconds(g, arcs, t)
    r = R.Router(arcs["u"].to_numpy(), arcs["v"].to_numpy(), t["i"].to_numpy(), t["j"].to_numpy())
    at = {int(o): i for i, o in enumerate(g.osm)}
    p = r.routes(sec if arc is None else arc(arcs, sec), tsec, np.array([at[a]]), np.array([at[b]]))[0]
    return None if p is None else [int(g.osm[arcs["u"][p[0]]])] + [int(g.osm[arcs["v"][x]]) for x in p]


def test_fastest_route_and_one_way():
    g = G.build(town(), None)
    assert route(g, 7, 9) == [7, 8, 9]                    # with the one-way
    back = route(g, 9, 7)
    assert back[0] == 9 and back[-1] == 7 and (9, 8) not in zip(back, back[1:]) and (8, 7) not in zip(back, back[1:])
    assert route(g, 4, 6) == [4, 5, 6]                    # the big road is the quick way across


def test_turn_restrictions():
    assert route(G.build(town(), None), 4, 2) == [4, 5, 2]
    no_right = G.build(town([("no_right_turn", 12, 5, 22)]), None)     # no turning off the big road at 5
    assert route(no_right, 4, 2) == [4, 1, 2]
    only = G.build(town([("only_straight_on", 12, 5, 12)]), None)
    assert route(only, 4, 2) == [4, 1, 2] and route(only, 4, 6) == [4, 5, 6]


def test_a_restriction_we_cannot_apply_changes_nothing():
    g = G.build(town([("only_right_turn", 12, 5, 777)]), None)         # leads onto a road that isn't in the graph
    assert route(g, 4, 2) == [4, 5, 2]


def test_no_freeways_in_the_download():
    import safer_route_fetch as F
    import inspect
    assert "motorway" not in inspect.getsource(F.osm) and "motorway" not in G.STREETS


def test_divided_road_crossing_is_one_junction():
    legs = np.array([3, 3, 3, 3, 3, 1])
    j = G.join_junctions(6, legs, [(0, 1, 40), (1, 2, 40), (2, 3, 40), (3, 0, 40), (3, 4, 900), (4, 5, 30)])
    assert len(set(j[:4])) == 1 and j[4] != j[0] and j[5] == -1


def test_more_weight_on_risk_moves_the_route_off_a_risky_corner():
    g = G.build(town(), None)
    at5 = lambda arcs: (g.osm[arcs["v"].to_numpy()] == 5).astype(float)
    assert route(g, 4, 6) == [4, 5, 6]
    assert 5 not in route(g, 4, 6, arc=lambda a, s: R.total_cost(s, 10 * at5(a), 100))
    assert route(g, 4, 6, arc=lambda a, s: R.total_cost(s, 10 * at5(a), 0)) == [4, 5, 6]


def test_cost_math():
    assert R.total_cost([60, 30], [2, 0], 15).tolist() == [90, 30]
    assert M.per_trip([3.65], [10000])[0] == pytest.approx(1.0)         # 3.65 a year / 3.65 million trips = 1 per million


def test_detour_cap_is_the_smaller_of_20_percent_and_4_minutes():
    fast = np.array([600.0, 3000.0])
    assert R.allowed(np.array([720.0, 3240.0]), fast).all()
    assert not R.allowed(np.array([721.0, 3241.0]), fast).any()
    sec = np.array([[600.0, 700.0, 800.0]])
    assert R.choose(sec, np.array([[9.0, 5.0, 1.0]]), np.array([600.0]))[0] == 1     # the lowest one is too slow
    assert R.choose(sec, np.array([[4.0, 5.0, 6.0]]), np.array([600.0]))[0] == 0     # never swaps for a worse one


def frame(rows, low=()):
    C = pd.DataFrame(rows, columns=["city", "year", "el", "is_pedestrian"])
    C.attrs["share"] = [dict(city=c, year=y, n=2, placed=1, low=(c, y) in low) for c, y in {(r[0], r[1]) for r in rows}]
    return C


def test_split_never_mixes_years_and_drops_low_years():
    E = pd.DataFrame(dict(el=["J0", "S1"]), index=["J0", "S1"])
    C = frame([("a", y, "J0", False) for y in range(2016, 2027)] + [("a", 2022, "S1", True)], low={("a", 2016)})
    tr, te = M.counts(C, E, M.TRAIN), M.counts(C, E, M.TEST)
    assert M.TRAIN[1] < M.TEST[0] and M.INNER_TEST[1] <= M.TRAIN[1] and M.INNER_TRAIN[1] < M.INNER_TEST[0]
    assert tr.tolist() == [5, 0] and te.tolist() == [5, 1]
    later = C.copy()
    later.attrs = C.attrs
    later.loc[later["year"] >= 2022, "el"] = "S1"                       # change the future: the fit's counts don't move
    assert M.counts(later, E, M.TRAIN).tolist() == tr.tolist()
    assert M.counts(C, E, M.TEST, walkers=True).tolist() == [0, 1]
    y = M.exposure_years(C.attrs["share"], M.TRAIN)
    assert y["a"] == pytest.approx(5 * .5)                               # 5 good years, half of the crashes have a place


def test_zero_crashes_is_not_zero_risk():
    rng = np.random.default_rng(1)
    n = 400
    kind = np.array(["J"] * n + ["S"] * n)
    E = pd.DataFrame(dict(el=[f"{k}{i}" for i, k in enumerate(kind)], kind=kind, vol=rng.uniform(500, 30000, 2 * n), rank=rng.integers(2, 7, 2 * n), lanes=2.0,
                          vol_minor=500.0, legs=4, signal=False, oneway=False, ft=600.0, city="a"))
    obs = rng.poisson(E["vol"] / 8000)
    r = M.fit_rates(E, obs.astype(float), {"a": 6.0})
    zero = obs == 0
    assert zero.any() and (r["eb"][zero] > 0).all()
    assert (r["eb"][zero] < r["spf"][zero]).all()                       # a clean record helps, it doesn't erase

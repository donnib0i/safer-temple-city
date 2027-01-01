"""Tests for the code behind the public numbers: crash -> intersection matching,
per-intersection counts, and the risk model's fit + scoring metric.

Synthetic data only: real crash records are gitignored (row-level police data).
"""
import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
from shapely.geometry import Point

import match as M
import risk_model as R


# --------------------------------------------------------------------------- matching
def test_base_name_drops_suffix_and_applies_aliases():
    # Suffix-only differences must compare equal, or crashes lose their intersection
    assert M.base_name("FREER AVE") == M.base_name("FREER ST") == "FREER"
    assert M.base_name("LAS TUNAS DR") == "LAS TUNAS"
    assert M.base_name("BROADWAY") == "BROADWAY"           # single token: nothing to drop
    assert M.base_name("RIO HONDA RIVER") == "RIO HONDO"   # typo alias, then suffix drop
    assert M.base_name(None) is None and M.base_name(float("nan")) is None


def _inters(rows):
    df = pd.DataFrame(rows, columns=["intersection_id", "x", "y", "streets", "eligible"])
    df["bases"] = df["streets"].map(lambda ns: frozenset(M.base_name(n) for n in ns))
    return gpd.GeoDataFrame(df, geometry=[Point(x, y) for x, y in zip(df.x, df.y)], crs=M.CRS_FT)


def _crashes(rows):
    df = pd.DataFrame(rows, columns=["CASE_ID", "x_ft", "y_ft", "primary_rd_clean", "secondary_rd_clean"])
    for col in ["DISTANCE", "DIRECTION", "INTERSECTION", "lat", "lon"]:
        df[col] = None
    df["year"], df["coord_outlier"] = 2020, False
    df["prim_base"] = df["primary_rd_clean"].map(M.base_name)
    df["sec_base"] = df["secondary_rd_clean"].map(M.base_name)
    return gpd.GeoDataFrame(df, geometry=[Point(x, y) for x, y in zip(df.x_ft, df.y_ft)], crs=M.CRS_FT)


def test_match_follows_the_documented_rules():
    inter = _inters([
        ("A", 0, 0, ["MAIN ST", "OAK AVE"], True),
        ("B", 200, 0, ["MAIN ST", "ELM AVE"], True),
        ("C", 3, 0, ["MAIN ST", "OAK AVE"], False),   # closest to c2, but outside the city
    ])
    cg = _crashes([
        ("c1", 50, 0, "MAIN ST", "ELM AVE"),     # nearest A agrees on one name; B (150 ft) on both
        ("c2", 5, 0, "MAIN ST", "OAK AVE"),      # nearest *eligible* is A, names agree
        ("c3", 1000, 0, "MAIN ST", "OAK AVE"),   # nothing within 250 ft
        ("c4", 60, 0, "PINE ST", "FIR ST"),      # names match nothing: keeps its spatial match
    ])
    out, _ = M.match(cg, inter)
    got = out.set_index("CASE_ID")[["intersection_id", "match_method"]]
    assert tuple(got.loc["c1"]) == ("B", "name_reassigned")
    assert tuple(got.loc["c2"]) == ("A", "spatial")
    assert pd.isna(got.loc["c3", "intersection_id"]) and got.loc["c3", "match_method"] == "unmatched"
    assert tuple(got.loc["c4"]) == ("A", "spatial")
    assert out.set_index("CASE_ID").loc["c1", "dist_ft"] == 150.0


def test_crash_counts_split_years_and_count_victims():
    cg = pd.DataFrame({
        "CASE_ID": ["k1", "k2", "k3", "k4"],
        "is_ksi": [True, False, False, True], "is_fatal": [True, False, False, False],
        "is_pedestrian": [True, False, True, False], "is_bicycle": [False] * 4,
        "is_weekday": [True, True, False, True], "hour": [16, 9, 16, 15],
        "year": [2021, 2022, 2015, 2026],
    })
    matched = pd.DataFrame({"CASE_ID": ["k1", "k2", "k3", "k4"], "intersection_id": ["A", "A", "A", None]})
    v = pd.DataFrame({"CASE_ID": ["k1", "k1", "k2", "k3"],
                      "VICTIM_DEGREE_OF_INJURY": ["1", "2", "0", None]})
    inter = pd.DataFrame({"intersection_id": ["A", "Z"], "name": ["a", "z"], "street_names": [[], []],
                          "in_city": True, "on_boundary": False, "eligible": True, "signalized": False,
                          "lat": 0.0, "lon": 0.0, "x_ft": 0.0, "y_ft": 0.0})
    out = M.crash_counts(cg, v, inter, matched).set_index("intersection_id")
    a = out.loc["A"]
    assert a.crashes_total == 3                                   # k4 is unmatched
    assert (a.crashes_2015_2021, a.crashes_2022_2026) == (2, 1)   # 2015 + 2021 train, 2022 test
    assert (a.crashes_ksi, a.crashes_fatal, a.crashes_ped) == (1, 1, 2)
    assert (a.victims_killed, a.victims_injured) == (1, 2)       # "0" and missing = not injured
    assert a.crashes_wkday_3_6pm == 1                             # k3 is 4pm but a weekend
    assert out.loc["Z"].crashes_total == 0                        # no crashes -> 0, not dropped


# --------------------------------------------------------------------------- risk model
def test_auc_known_values():
    y = np.array([0, 0, 1, 1])
    assert R.auc(y, np.array([1, 2, 3, 4])) == 1.0
    assert R.auc(y, np.array([4, 3, 2, 1])) == 0.0
    assert R.auc(y, np.array([5, 5, 5, 5])) == 0.5   # ties get no credit
    assert np.isnan(R.auc(np.array([1, 1]), np.array([1, 2])))


def test_fit_nb_recovers_known_coefficients():
    # If the NB2 fit is off, every risk score on the site is off
    rng = np.random.default_rng(0)
    n, beta, alpha = 4000, np.array([0.5, 0.8, -0.6]), 0.4
    X = rng.normal(size=(n, 2))
    offset = np.log(rng.uniform(5, 10, n))   # years of exposure
    mu = np.exp(beta[0] + X @ beta[1:] + offset)
    y = rng.negative_binomial(1 / alpha, 1 / (1 + alpha * mu)).astype(float)
    b, a = R.fit_nb(X, y, offset)
    assert b == pytest.approx(beta, abs=0.06)
    assert a == pytest.approx(alpha, abs=0.06)


def test_ramp_corner_takes_its_biggest_city_street():
    import pandas as pd
    import risk_model as rm
    inters = pd.DataFrame({"highest_class": ["motorway", "motorway", "tertiary"], "osm_node_ids": [[1, 2], [9], [5]]})
    streets = pd.DataFrame({"u": [1, 2, 9, 5], "v": [7, 8, 10, 6], "highway": ["residential", "primary", "motorway", "primary"]})
    # ramp + Peck Rd -> primary; freeway meeting freeway stays; corners without a freeway aren't touched
    assert rm.city_street_class(inters, streets).tolist() == ["primary", "motorway", "tertiary"]

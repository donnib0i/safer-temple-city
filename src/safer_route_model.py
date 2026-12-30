"""Expected injury crashes for every street segment and junction, and the risk one trip through it carries.

Same method as src/risk_model.py (negative binomial "typical rate for a place like this" + empirical Bayes shrinkage), with
traffic volume added, and for street segments too. Zero recorded crashes never means zero risk: the estimate falls back to
what places like it see.

    risk per trip = expected crashes a year / (365 * vehicles a day)        in crashes per million trips ("micro")

Row-level crash records are read from ../safer-sgv-wt (not in git). Nothing row-level is written anywhere but cache/.
"""
from __future__ import annotations

import pickle
import sys
from dataclasses import dataclass
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely import STRtree
from shapely.geometry import LineString, Point

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]

import risk_model as rm
import safer_route_graph as G

CACHE = G.CACHE
TRAIN, TEST = (2016, 2021), (2022, 2026)
INNER_TRAIN, INNER_TEST = (2016, 2019), (2020, 2021)
SNAP_FT = 150.0
CLASSES = ("primary", "secondary", "tertiary")


# ---------------------------------------------------------------- crashes -> places
def assign(g: G.Graph) -> pd.DataFrame:
    """One row per crash with a usable location: city, year, element ('J12' / 'S345'), walker hurt or not."""
    import local_pages_data as L
    import sgv_city_pages as pages
    node_of = {int(o): i for i, o in enumerate(g.osm)}
    street = g.seg.index[g.seg["drive"] & ~g.seg["inside"]].to_numpy()
    tree = STRtree([LineString(g.geom[s]) for s in street])
    from scipy.spatial import cKDTree
    jt = cKDTree(g.junc[["x", "y"]].to_numpy())

    def nearest_segment(x, y, names):
        k = tree.query(Point(x, y).buffer(SNAP_FT))
        best = None
        for i in k:
            d = tree.geometries[i].distance(Point(x, y))
            if d <= SNAP_FT:
                key = (g.seg.at[street[i], "name"] not in names, d)
                best = min(best, (key, street[i])) if best else (key, street[i])
        return None if best is None else f"S{best[1]}"

    out, share = [], []
    for slug in L.slugs():
        P = rm.load_city(slug).processed
        c = pd.read_parquet(P / "crashes_matched.parquet", columns=["CASE_ID", "intersection_id", "year", "x_ft", "y_ft", "coord_outlier", "primary_rd_clean", "secondary_rd_clean"])
        flags = pd.read_parquet(P / "crashes.parquet", columns=["CASE_ID", "is_pedestrian", "is_ksi"])
        c = c.merge(flags, on="CASE_ID")
        it = pd.read_parquet(P / "intersections.parquet", columns=["intersection_id", "osm_node_ids", "x_ft", "y_ft"]).set_index("intersection_id")
        j_of = {}
        for k, r in it.iterrows():
            js = [g.node_j[node_of[int(n)]] for n in r["osm_node_ids"] if int(n) in node_of]
            js = [j for j in js if j >= 0]
            if js:
                j_of[k] = max(set(js), key=js.count)
            else:
                d, j = jt.query([r["x_ft"], r["y_ft"]])
                if d <= 100:
                    j_of[k] = int(j)
        el = []
        for r in c.itertuples():
            j = j_of.get(r.intersection_id)
            ok = r.x_ft == r.x_ft and not r.coord_outlier
            el.append(f"J{j}" if j is not None else nearest_segment(r.x_ft, r.y_ft, {r.primary_rd_clean, r.secondary_rd_clean}) if ok else None)
        c["el"], c["city"] = el, slug
        low = L.low_text(slug)
        for y, q in c.groupby("year"):
            share.append(dict(city=slug, year=int(y), n=len(q), placed=int(q["el"].notna().sum()), low=int(y) in low))
        out.append(c.loc[c["el"].notna(), ["city", "year", "el", "is_pedestrian", "is_ksi"]])
    # Temple City: only the published rows, another source (TIMS). Marked, and the test is also run without it.
    d = pages.load(pages.DATA / "temple-city.js")
    pts = gpd.GeoSeries(gpd.points_from_xy([r[1] for r in d["rows"]], [r[0] for r in d["rows"]]), crs=4326).to_crs(2229)
    tc = []
    for r, p in zip(d["rows"], pts):
        if r[-1] < 2016:
            continue
        dd, j = jt.query([p.x, p.y])
        tc.append(dict(city="temple-city", year=int(r[-1]), el=f"J{j}" if dd <= 200 else nearest_segment(p.x, p.y, set()), is_pedestrian=bool(r[3] & 1), is_ksi=r[2] <= 1))
    tc = pd.DataFrame(tc)
    for y, q in tc.groupby("year"):
        share.append(dict(city="temple-city", year=int(y), n=len(q), placed=int(q["el"].notna().sum()), low=False))
    C = pd.concat(out + [tc[tc["el"].notna()]], ignore_index=True)
    C.attrs["share"] = share
    return C


# ---------------------------------------------------------------- places
def elements(g: G.Graph, scale_small: float = 1.0, typical_only: bool = False, trust: float = 1.0) -> pd.DataFrame:
    """Every junction and street segment with what it IS (no crash history) and its daily vehicles.
    trust: 1 = the counted volume as it is, 0 = the typical one for that kind of road, .5 = halfway (on a log scale)."""
    s = g.seg[g.seg["drive"] & ~g.seg["inside"]]
    v = "vol_typ" if typical_only else "vol"
    small = ["residential", "unclassified", "living_street"]
    base = s[v] if typical_only else s["vol"] ** trust * s["vol_typ"] ** (1 - trust)
    sv = base * np.where(s["cls"].isin(small) & ((s["vol_src"] == "typical") | typical_only), scale_small, 1.0)
    mid = np.array([LineString(g.geom[i]).interpolate(.5, normalized=True).coords[0] for i in s.index])
    S = pd.DataFrame(dict(el=[f"S{i}" for i in s.index], kind="S", x=mid[:, 0], y=mid[:, 1], vol=sv.to_numpy(), ft=s["ft"].to_numpy(),
                          rank=s["cls"].map({c: 7 - i for i, c in enumerate(G.STREETS)}).to_numpy(), lanes=s["lanes"].to_numpy(),
                          oneway=s["oneway"].to_numpy(), legs=0, signal=False, vol_minor=0.0))
    # junction volume re-added from its legs so a changed street volume carries through
    legs = pd.concat([pd.DataFrame(dict(j=s[k], v=sv, name=s["name"])) for k in ("ja", "jb")])
    legs = legs[legs["j"] >= 0]
    jv = (legs.groupby("j")["v"].sum() / 2).reindex(g.junc.index).fillna(G.TYPICAL_VOL["residential"])
    top = (legs.groupby(["j", "name"])["v"].sum() / 2).groupby("j").max().reindex(g.junc.index).fillna(0)
    J = pd.DataFrame(dict(el=[f"J{i}" for i in g.junc.index], kind="J", x=g.junc["x"], y=g.junc["y"], vol=jv, ft=0.0, rank=g.junc["rank"],
                          lanes=g.junc["lanes"], oneway=False, legs=g.junc["legs"], signal=g.junc["signal"], vol_minor=(jv - top).clip(lower=0)))
    E = pd.concat([J, S], ignore_index=True)
    c = gpd.read_file(CACHE / "cities.gpkg").to_crs(2229)
    p = gpd.GeoDataFrame(E[["el"]], geometry=gpd.points_from_xy(E["x"], E["y"]), crs=2229)
    q = p.sjoin_nearest(c, max_distance=100, how="left").drop_duplicates("el")
    E["city"] = q.set_index("el")["slug"].reindex(E["el"]).to_numpy()
    E["city"] = E["city"].astype(object).where(E["city"].notna(), "outside")
    return E.set_index("el", drop=False)


def exposure_years(share: list[dict], window: tuple[int, int], last_year: int = 2026, last_part: float = .5) -> dict[str, float]:
    """Years of records a city really gives in a window: low years out, times the share of crashes with a usable place."""
    out = {}
    for city, q in pd.DataFrame(share).groupby("city"):
        q = q[q["year"].between(*window) & ~q["low"]]
        yrs = sum(last_part if y == last_year else 1.0 for y in q["year"])
        out[city] = yrs * q["placed"].sum() / max(q["n"].sum(), 1)
    return out


def counts(C: pd.DataFrame, E: pd.DataFrame, window: tuple[int, int], walkers: bool = False) -> np.ndarray:
    """Crashes per element in the window, low city-years left out. A place on a city line can have crashes from two police."""
    low = {(d["city"], d["year"]) for d in C.attrs["share"] if d["low"]}
    m = C["year"].between(*window) & ~pd.Series([k in low for k in zip(C["city"], C["year"].astype(int))], index=C.index)
    if walkers:
        m &= C["is_pedestrian"].astype(bool)
    return C.loc[m, "el"].value_counts().reindex(E["el"]).fillna(0).to_numpy(float)


# ---------------------------------------------------------------- typical rate + shrinkage
def features(E: pd.DataFrame) -> pd.DataFrame:
    X = pd.DataFrame(index=E.index)
    X["log_vol"] = np.log(E["vol"].clip(lower=50))
    for c, r in zip(CLASSES, (6, 5, 4)):
        X[c] = (E["rank"] == r).astype(float)
    X["lanes"] = E["lanes"].fillna(2.0).clip(1, 8)
    if (E["kind"] == "J").all():
        X["log_minor"] = np.log1p(E["vol_minor"] / 100)
        X["four"] = (E["legs"] >= 4).astype(float)
        X["signal"] = E["signal"].astype(float)
    else:
        X["oneway"] = E["oneway"].astype(float)
    return X


def fit_rates(E: pd.DataFrame, n: np.ndarray, years: dict[str, float]) -> pd.DataFrame:
    """Expected crashes a year: `spf` (places like this) and `eb` (blended with its own record)."""
    yrs = E["city"].map(years).fillna(0).to_numpy(float)
    out = pd.DataFrame(dict(spf=0.0, eb=0.0), index=E.index)
    info = {}
    for kind in ("J", "S"):
        k = (E["kind"] == kind).to_numpy()
        X = features(E[k])
        m, s = X.mean(), X.std().replace(0, 1)
        Z = ((X - m) / s).to_numpy()
        size = np.ones(k.sum()) if kind == "J" else E.loc[k, "ft"].to_numpy() / 5280
        fit = yrs[k] > 0
        beta, alpha = rm.fit_nb(Z[fit], n[k][fit], np.log(yrs[k][fit] * size[fit]))
        spf = np.exp(np.column_stack([np.ones(len(Z)), Z]) @ beta) * size
        mu = spf * yrs[k]
        w = 1 / (1 + alpha * mu)
        eb = np.where(yrs[k] > 0, (w * mu + (1 - w) * n[k]) / np.maximum(yrs[k], 1e-9), spf)
        out.loc[k, "spf"], out.loc[k, "eb"] = spf, eb
        info[kind] = dict(alpha=alpha, effect={c: float(np.exp(b / v)) for c, b, v in zip(X, beta[1:], s)})
    out.attrs["info"] = info
    return out


def per_trip(rate: np.ndarray, vol: np.ndarray) -> np.ndarray:
    """Crashes a year -> crashes per million trips through the place."""
    return np.asarray(rate, float) / (365.0 * np.asarray(vol, float)) * 1e6


@dataclass
class Data:
    g: G.Graph
    arcs: pd.DataFrame
    turns: pd.DataFrame
    C: pd.DataFrame


def load() -> Data:
    with open(CACHE / "graph.pkl", "rb") as f:
        d = pickle.load(f)
    p = CACHE / "assigned.pkl"
    if not p.exists():
        with open(p, "wb") as f:
            C = assign(d["g"])
            pickle.dump((C, C.attrs["share"]), f)
    with open(p, "rb") as f:
        C, share = pickle.load(f)
    C.attrs["share"] = share
    return Data(d["g"], d["arcs"], d["turns"], C)


if __name__ == "__main__":
    D = load()
    E = elements(D.g)
    print(len(D.C), "crashes placed;", D.C["el"].str[0].value_counts().to_dict())
    print("crash places not in the element table:", (~D.C["el"].isin(E["el"])).sum())
    q = pd.DataFrame(D.C.attrs["share"]).groupby("city")[["n", "placed"]].sum()
    print((q.placed / q.n).round(2).to_dict())
    yr = exposure_years(D.C.attrs["share"], INNER_TRAIN)
    n = counts(D.C, E, INNER_TRAIN)
    r = fit_rates(E, n, yr)
    print(r.attrs["info"])
    E["r_spf"], E["r_eb"], E["n"] = per_trip(r["spf"], E["vol"]), per_trip(r["eb"], E["vol"]), n
    cov = E[E["city"] != "outside"]
    print(cov.groupby(["kind", "rank"]).agg(places=("n", "size"), crashes=("n", "sum"), vol=("vol", "median"), spf=("r_spf", "mean"), eb=("r_eb", "mean"), ft=("ft", "sum")).round(3).to_string())

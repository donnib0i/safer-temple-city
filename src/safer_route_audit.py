"""Checks asked for by the independent audit of src/safer_route_test.py. Nothing here changes the route method.

    python -X utf8 src/safer_route_audit.py saved     # rescoring the saved held-out routes: turns, odd volumes, big squares, footpaths
    python -X utf8 src/safer_route_audit.py null      # how big a "win" would wrong volumes alone produce?
    python -X utf8 src/safer_route_audit.py robust    # other trips, stronger baselines, refits, fewer map features
Writes outputs/safer_route_audit_<mode>.json (totals only).
"""
from __future__ import annotations

import copy
import json
import pickle
import sys
import time

import numpy as np
import pandas as pd

import safer_route_model as M
import safer_route_paths as R
import safer_route_test as X

NAME, TYPE = "lower-crash route", "road type only (no crash history)"
KEYS = ("fastest", "avoid big roads", "fewest left turns", "stay on big roads")


def ready(window=M.TEST):
    D = M.load()
    E = M.elements(D.g)
    y = E["city"].map(M.exposure_years(D.C.attrs["share"], window)).fillna(0).to_numpy(float)
    return D, E, y


def rate(n, y, vol, index):
    return pd.Series(np.where(y > 0, M.per_trip(n / np.maximum(y, 1e-9), vol), 0), index=index)


def cells(E, ft):
    return pd.factorize(pd.Series(list(zip((E["x"] // ft).astype(int), (E["y"] // ft).astype(int)))))[0]


def change(P, v, against=KEYS):
    m = {k: X.value(P[k], v).sum() for k in (NAME, *against)}
    return {k: round(float(m[NAME] / m[k] - 1), 4) for k in against}


def saved() -> dict:
    D, E, y = ready()
    P = pickle.load(open(M.CACHE / "paths_final.pkl", "rb"))["P"]
    n = M.counts(D.C, E, M.TEST)
    real = rate(n, y, E["vol"], E.index)
    v = X.arc_values(D, E, real)
    out = {"as published": change(P, v), "years checked per city": {c: round(float(k), 2) for c, k in E.assign(y=y).groupby("city")["y"].first().items()}}
    # 1. wider squares in the bootstrap
    for ft in (4000, 8000):
        c = cells(E, ft)
        H = {k: X.cell_matrix(P[k], D, E, real, c, c.max() + 1) for k in (NAME, *KEYS)}
        out[f"squares of {ft} ft"] = X.boot(H, [(NAME, k) for k in KEYS], np.random.default_rng(X.SEED))
    # 2. the places that carry the result, dropped for both routes
    c = cells(E, X.CELL_FT)
    H = {k: np.asarray(X.cell_matrix(P[k], D, E, real, c, c.max() + 1).sum(0)).ravel() for k in (NAME, *KEYS)}
    gap = np.abs(H["fastest"] - H[NAME])
    for k in (10, 50):
        keep = np.ones(len(gap), bool)
        keep[np.argsort(-gap)[:k]] = False
        out[f"without the {k} squares that move the result most, either way"] = {b: round(float(H[NAME][keep].sum() / H[b][keep].sum() - 1), 4) for b in KEYS}
    out["risk per place capped at its 99th percentile"] = change(P, X.arc_values(D, E, real.clip(upper=real[real > 0].quantile(.99))))
    # 3. implausibly low counts on bigger roads -> the typical volume instead
    g = copy.copy(D.g)
    g.seg = D.g.seg.copy()
    odd = g.seg["cls"].isin(["primary", "secondary", "tertiary"]) & (g.seg["vol_src"] == "counted") & (g.seg["vol"] < 1000)
    g.seg.loc[odd, "vol"] = g.seg.loc[odd, "vol_typ"]
    out["bigger-road pieces with a count under 1,000"] = dict(pieces=int(odd.sum()), share_of_feet=round(float(g.seg.ft[odd].sum() / g.seg.ft[g.seg["cls"].isin(["primary", "secondary", "tertiary"])].sum()), 4),
                                                              values=D.g.seg.loc[odd, "vol"].round().value_counts().head(6).to_dict())
    out["those pieces set to the typical volume"] = change(P, X.arc_values(D, E, rate(n, y, M.elements(g)["vol"], E.index)))
    # 4. turns: a left, or coming out of a side street, may cost more than driving straight through
    a, t = D.arcs, D.turns
    T = R.Router(a["u"].to_numpy(), a["v"].to_numpy(), t["i"].to_numpy(), t["j"].to_numpy(), X.inside_cities(D, E))
    kind = {(i, j): k for i, j, k in zip(t["i"], t["j"], t["kind"])}
    jr = real.reindex([f"J{i}" for i in range(len(D.g.junc))]).to_numpy()
    ent, rank = a["enter"].to_numpy(), D.g.seg["cls"].map({c: 7 - i for i, c in enumerate(M.G.STREETS)}).to_numpy()[a["seg"]]
    jrank = D.g.junc["rank"].to_numpy()

    def turny(p, w_left, w_side):
        tot, j, w = v[p].sum(), -1, 1.0
        for x, z in zip(p, p[1:] + [None]):
            if ent[x] >= 0:
                j, side = ent[x], rank[x] < jrank[ent[x]] and jrank[ent[x]] >= 4
                w = w_side if side else 1.0
                tot += (w - 1) * jr[j]
            if z is not None and kind[x, z] == 2 and j >= 0:
                tot += (max(w_left, w) - w) * jr[j]
                w = max(w_left, w)
        return tot
    for wl, ws in ((2, 1), (3, 1), (2, 2), (3, 3)):
        m = {k: sum(turny(p, wl, ws) for p in P[k]) for k in (NAME, *KEYS)}
        out[f"corner risk x{wl} on lefts, x{ws} from a smaller street"] = {b: round(m[NAME] / m[b] - 1, 4) for b in KEYS}
    # 5. crashes with no location, by kind of road, can't be seen; what can: low years flagged with 2016-2021 only
    s = pd.DataFrame(D.C.attrs["share"])
    chp = s[s["city"] != "temple-city"]
    early = chp[chp["year"] <= 2021]
    ref = early.groupby("city")["n"].transform("median")
    out["fit years left out as under-counted"] = sorted(f"{c} {y_}" for c, y_ in early.loc[early["low"], ["city", "year"]].to_numpy())
    out["the same with 2016-2021 only (under 60% of the city's median)"] = sorted(f"{c} {y_}" for c, y_ in early.loc[early["n"] < .6 * ref, ["city", "year"]].to_numpy())
    return out


def lowest(T, risk):
    ps = [T.fast] + [T.paths(l * risk) for l in X.LAMBDAS]
    fs = T.seconds(T.fast)
    pick = R.choose(np.column_stack([T.seconds(p) for p in ps]), np.column_stack([X.value(p, risk) for p in ps]), fs)
    return [ps[c][t] for t, c in enumerate(pick)]


def setup(D, E, n, seed):
    keep = X.inside_cities(D, E)
    O, T_, _ = X.sample_trips(D, E, keep, np.random.default_rng(seed), n, 2.5, .7, 10)
    return X.Trips(D, E, keep, O, T_)


def model_risk(D, V, n, years, col="eb"):
    r = M.fit_rates(V, n, years)
    return X.arc_values(D, V, pd.Series(M.per_trip(r[col], V["vol"]), index=V.index)), r


def null() -> dict:
    """A made-up world where crash history tells NOTHING new: every place has the risk per trip of its road type, but the volumes we
    hold are wrong by a hidden factor per street. Whatever the route 'wins' there over road type alone is fake.
    Crashes grow in step with the hidden traffic (the hardest case). Spread .8 already explains ALL the unexplained spread in the real counts."""
    D, E, y = ready()
    share = D.C.attrs["share"]
    yf = M.exposure_years(share, M.TRAIN)
    yfit = E["city"].map(yf).fillna(0).to_numpy(float)
    V = M.elements(D.g, trust=X.CHOSEN)
    T = setup(D, E, 1000, X.SEED)
    spf = M.fit_rates(E, M.counts(D.C, E, M.TRAIN), yf)["spf"].to_numpy()
    base = {b: X.under_cap(T, {b: c}, {})[b] for b, c in simple(T).items()}
    out = {}

    def measure(nf, nc, true=None):
        rv, _ = model_risk(D, V, nf, yf)
        ts, _ = model_risk(D, V, nf, yf, "spf")
        P = {NAME: lowest(T, rv), TYPE: lowest(T, ts), "fastest": T.fast, **base}
        m = {}
        for nm, vol in (("counted", E["vol"]), ("typical", M.elements(D.g, typical_only=True)["vol"])):
            m[nm] = change(P, X.arc_values(D, E, rate(nc, y, vol, E.index)), ("fastest", TYPE, *base))
        if true is not None:
            m["really"] = change(P, X.arc_values(D, E, true), ("fastest", TYPE, *base))
        return m
    out["real crashes, same 1,000 trips"] = measure(M.counts(D.C, E, M.TRAIN), M.counts(D.C, E, M.TEST))
    street = D.g.seg["name"].where(D.g.seg["name"] != "", D.g.seg.index.astype(str))
    ids = pd.factorize(street)[0]
    for sd in (.5, .8):
        for rep in range(3):
            rng = np.random.default_rng(1000 * rep + int(sd * 10))
            g = copy.copy(D.g)
            g.seg = D.g.seg.copy()
            f = np.exp(rng.normal(0, sd, ids.max() + 1))[ids]
            g.seg["vol"] *= f
            err = (M.elements(g)["vol"].reindex(E["el"]) / E["vol"]).to_numpy()
            mean = spf * err
            out[f"made-up world, volumes off by sd {sd}, run {rep + 1}"] = measure(rng.poisson(mean * yfit), rng.poisson(mean * y), pd.Series(M.per_trip(spf, E["vol"]), index=E.index))
            print(sd, rep, out[f"made-up world, volumes off by sd {sd}, run {rep + 1}"], flush=True)
    return out


def simple(T) -> dict:
    cls = T.D.g.seg["cls"].to_numpy()[T.D.arcs["seg"]]
    big = np.select([np.isin(cls, ["trunk", "primary", "secondary"]), cls == "tertiary"], [1.0, .5], 0.0)
    return {"avoid big roads": [T.paths(p * big * T.sec) for p in X.BIG], "stay on big roads": [T.paths(p * (1 - big) * T.sec) for p in X.MAIN]}


def robust() -> dict:
    D, E, y = ready()
    share = D.C.attrs["share"]
    yf = M.exposure_years(share, M.TRAIN)
    nf, nc = M.counts(D.C, E, M.TRAIN), M.counts(D.C, E, M.TEST)
    V = M.elements(D.g, trust=X.CHOSEN)
    marks = {"counted": X.arc_values(D, E, rate(nc, y, E["vol"], E.index)), "typical": X.arc_values(D, E, rate(nc, y, M.elements(D.g, typical_only=True)["vol"], E.index))}
    past = X.arc_values(D, E, rate(nf, E["city"].map(yf).fillna(0).to_numpy(float), E["vol"], E.index))
    rv, _ = model_risk(D, V, nf, yf)
    out = {}
    T = setup(D, E, 1000, X.SEED)
    main = lowest(T, rv)
    # stronger baselines. Strength picked on 2016-2021 crashes, one strength for all trips, same cap
    ent = (D.arcs["enter"].to_numpy() >= 0)
    sig = ent & D.g.junc["signal"].to_numpy()[np.maximum(D.arcs["enter"].to_numpy(), 0)]
    cand = simple(T) | {"fewest left turns": [T.paths(0, p * T.left) for p in X.LEFTS], "fewest signals": [T.paths(p * sig) for p in X.LEFTS], "fewest corners": [T.paths(p * ent) for p in (3, 6, 15, 40)]}
    fs = T.seconds(T.fast)
    for b, ps in cand.items():
        opts = [[p[t] if ok else T.fast[t] for t, ok in enumerate(R.allowed(T.seconds(p), fs))] for p in ps]
        best = opts[int(np.argmin([X.value(p, past).sum() for p in opts]))]
        out[f"vs {b}, strength tuned on 2016-2021"] = {k: round(float(X.value(main, v).sum() / X.value(best, v).sum() - 1), 4) for k, v in marks.items()}
    raw = X.arc_values(D, V, rate(nf, E["city"].map(yf).fillna(0).to_numpy(float), V["vol"], E.index))
    r_ = lowest(T, raw)
    out["vs past crashes per vehicle, no model"] = {k: round(float(X.value(main, v).sum() / X.value(r_, v).sum() - 1), 4) for k, v in marks.items()}
    print(out, flush=True)
    # the map's signals and lanes are today's: fit without them
    keepf = M.features
    M.features = lambda E_: keepf(E_).drop(columns=["lanes", "signal"], errors="ignore")
    p2 = lowest(T, model_risk(D, V, nf, yf)[0])
    M.features = keepf
    base = {b: X.under_cap(T, {b: cand[b]}, {})[b] for b in ("avoid big roads", "stay on big roads", "fewest left turns")} | {"fastest": T.fast}
    out["fit without signals and lanes"] = {k: change({NAME: p2, **base}, v) for k, v in marks.items()}
    # 12 refits on redrawn fit-year crashes: how much does the route's own model wobble?
    rng, ref = np.random.default_rng(X.SEED), []
    T3 = setup(D, E, 500, X.SEED)
    b3 = {b: X.under_cap(T3, {b: c}, {})[b] for b, c in simple(T3).items()} | {"fastest": T3.fast}
    for _ in range(12):
        ref.append(change({NAME: lowest(T3, model_risk(D, V, rng.poisson(nf), yf)[0]), **b3}, marks["counted"], tuple(b3)))
    out["12 refits on redrawn crashes, worst and best"] = {b: [min(q[b] for q in ref), max(q[b] for q in ref)] for b in b3}
    for s in (1, 2, 3):
        T2 = setup(D, E, 1000, s)
        out[f"other trips, seed {s}"] = {k: change({NAME: lowest(T2, rv), "fastest": T2.fast, **{b: X.under_cap(T2, {b: c}, {})[b] for b, c in simple(T2).items()}}, v, ("fastest", "avoid big roads", "stay on big roads")) for k, v in marks.items()}
        print(s, flush=True)
    return out


if __name__ == "__main__":
    mode, t0 = sys.argv[1], time.time()
    res = dict(saved=saved, null=null, robust=robust)[mode]()
    (M.ROOT / "outputs" / f"safer_route_audit_{mode}.json").write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    for k, q in res.items():
        print(k, "->", json.dumps(q, default=str))
    print(f"{time.time() - t0:.0f}s")

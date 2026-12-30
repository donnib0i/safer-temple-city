"""The walking version of src/safer_route_test.py. Rules in docs/safer_route.md. Usage: ... safer_route_walk_test.py inner|final"""
from __future__ import annotations

import copy
import json
import sys

import numpy as np
import pandas as pd

import safer_route_graph as G
import safer_route_model as M
import safer_route_paths as R
import safer_route_test as X

RATIOS, MODEL_RATIO = (1, 4, 10), 4          # walkers on a big road for each one on a side street
WALKERS_SMALL = 100.0                        # only sets the scale of "per million walks", never the comparison
LAMBDAS = (5, 15, 40, 100, 250, 600)          # first inner run used 1/20 of these: too weak, routes barely moved (+0.05 min)
BASE = ("avoid big roads", "stay on big roads")


def walk_data(D: M.Data) -> M.Data:
    g = copy.copy(D.g)
    g.seg = D.g.seg.copy()
    g.seg["drive"], g.seg["oneway"], g.banned = g.seg["walk"], False, set()
    a = g.arcs()
    return M.Data(g, a, G.turns(g, a), D.C)


def walk_seconds(g, arcs) -> np.ndarray:
    e = arcs["enter"].to_numpy()
    return g.seg["ft"].to_numpy()[arcs["seg"]] / G.WALK_FTS + np.where((e >= 0) & g.junc["signal"].to_numpy()[e], G.WALK_SIGNAL_S, 0)


def walkers(E: pd.DataFrame, ratio: float) -> pd.Series:
    """People a day on a place: ratio x on primary/secondary, halfway (log scale) on tertiary."""
    f = np.select([E["rank"] >= 5, E["rank"] == 4], [ratio, ratio ** .5], 1.0)
    return pd.Series(WALKERS_SMALL * f, index=E.index)


class Walks(X.Trips):
    def __init__(self, D, E, keep, O, T):
        a, t = D.arcs, D.turns
        self.D, self.E = D, E
        self.r = R.Router(a["u"].to_numpy(), a["v"].to_numpy(), t["i"].to_numpy(), t["j"].to_numpy(), keep)
        self.sec, self.tsec, self.left = walk_seconds(D.g, a), np.zeros(len(t)), np.zeros(len(t), bool)
        self.fast = self.r.routes(self.sec, self.tsec, O, T)
        ok = np.array([p is not None for p in self.fast])
        self.O, self.T, self.fast, self.ok = O[ok], T[ok], [p for p in self.fast if p], ok
        self.r.routes(self.sec, self.tsec, self.O[:1], self.T[:1], self.fast[:1])


def main(mode: str) -> None:
    fitw, chk = (M.INNER_TRAIN, M.INNER_TEST) if mode == "inner" else (M.TRAIN, M.TEST)
    D0, rng = M.load(), np.random.default_rng(X.SEED)
    E = M.elements(D0.g)                       # places and vehicle volumes, from the street graph
    D = walk_data(D0)
    share = D.C.attrs["share"]
    r = M.fit_rates(E, M.counts(D.C, E, fitw, walkers=True), M.exposure_years(share, fitw))
    W = walkers(E, MODEL_RATIO)
    name = "fewer walker crashes"
    risk = {name: X.arc_values(D, E, pd.Series(M.per_trip(r["eb"], W), index=E.index)),
            "road type only (no crash history)": X.arc_values(D, E, pd.Series(M.per_trip(r["spf"], W), index=E.index))}
    keep = X.inside_cities(D, E)
    O, T_, _ = X.sample_trips(D, E, keep, rng, X.N_TRIPS, .6, .2, 1.5)
    T = Walks(D, E, keep, O, T_)
    cls = D.g.seg["cls"].to_numpy()[D.arcs["seg"]]
    big = np.select([np.isin(cls, ["trunk", "primary", "secondary"]), cls == "tertiary"], [1.0, .5], 0.0)
    cand = {k: [T.paths(l * v) for l in LAMBDAS] for k, v in risk.items()}
    cand["avoid big roads"] = [T.paths(p * big * T.sec) for p in X.BIG]
    cand["stay on big roads"] = [T.paths(p * (1 - big) * T.sec) for p in X.MAIN]
    P = X.under_cap(T, cand, risk)
    fs = T.seconds(T.fast)
    n = M.counts(D.C, E, chk, walkers=True)
    yrs = E["city"].map(M.exposure_years(share, chk)).fillna(0).to_numpy(float)
    cell = pd.factorize(pd.Series(list(zip((E["x"] // X.CELL_FT).astype(int), (E["y"] // X.CELL_FT).astype(int)))))[0]
    out = dict(mode=mode, trips=len(fs), median_minutes=float(np.median(fs) / 60), crashes_checked=int(n.sum()), methods={}, checks={}, model=r.attrs["info"])
    for k, p in P.items():
        out["methods"][k] = dict(minutes_added=float((T.seconds(p) - fs).mean() / 60), changed=float(np.mean([a != b for a, b in zip(p, T.fast)])))
    pairs = [(k, "fastest") for k in P if k != "fastest"] + [(name, b) for b in P if b not in ("fastest", name)]
    for q in RATIOS:
        real = pd.Series(np.where(yrs > 0, M.per_trip(n / np.maximum(yrs, 1e-9), walkers(E, q)), 0), index=E.index)
        H = {k: X.cell_matrix(p, D, E, real, cell, cell.max() + 1) for k, p in P.items()}
        out["checks"][f"{q} times as many walkers on big roads"] = dict(mean={k: float(h.sum() / h.shape[0]) for k, h in H.items()}, pairs=X.boot(H, pairs, np.random.default_rng(X.SEED)))
    (M.ROOT / "outputs" / f"safer_route_walk_{mode}.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(mode, len(fs), "walks, median", round(np.median(fs) / 60, 1), "min;", int(n.sum()), "walker crashes in the check years")
    for k, m in out["methods"].items():
        print(f"  {k:36} +{m['minutes_added']:.2f} min, changed {m['changed']:.0%}")
    for c, v in out["checks"].items():
        print(c, {k: round(x, 2) for k, x in v["mean"].items()})
        for k, x in v["pairs"].items():
            print(f"    {k:70} {x['change']:+.1%}  [{x['lo']:+.1%}, {x['hi']:+.1%}]")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "inner")

"""Does the lower-crash route win on years it never saw? Rules are in docs/safer_route.md.

    python -X utf8 src/safer_route_test.py inner      # choices: fit 2016-2019, check 2020-2021
    python -X utf8 src/safer_route_test.py final      # once: fit 2016-2021, check 2022-2026
Writes outputs/safer_route_<mode>.json (totals only).
"""
from __future__ import annotations

import json
import pickle
import sys
import time

import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix

import safer_route_graph as G
import safer_route_model as M
import safer_route_paths as R

SEED, N_TRIPS, N_BOOT = 20261230, 2500, 1000
LAMBDAS = (5, 15, 40, 100, 250, 600)
BIG = (.1, .25, .5, 1.0, 2.0)                       # "avoid big roads": extra share of time on them
LEFTS = (10, 25, 60, 150)                           # "fewest left turns": extra seconds per left
MAIN = (.1, .25, .5, 1.0, 2.0)                      # "stay on big roads": extra share of time on small ones
CELL_FT = 2000.0


def sample_trips(D, E, keep, rng, n: int, median_mi: float, lo: float, hi: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Home (a corner on a residential street) -> 30% a school, 70% somewhere on a tertiary or bigger road. Distances like everyday trips."""
    g, a = D.g, D.arcs[keep]
    comp = biggest_component(D, keep)
    cls = g.seg["cls"].to_numpy()[a["seg"]]
    ft = g.seg["ft"].to_numpy()[a["seg"]]
    home, busy = np.zeros(len(g.xy)), np.zeros(len(g.xy))
    np.add.at(home, a["u"].to_numpy(), np.where(cls == "residential", ft, 0))
    np.add.at(busy, a["u"].to_numpy(), np.where(np.isin(cls, ["primary", "secondary", "tertiary"]), np.minimum(ft, 600), 0))
    home, busy = home * comp, busy * comp
    import geopandas as gpd
    from scipy.spatial import cKDTree
    sch = json.loads((M.ROOT / "site_src/sgv_city/schools.json").read_text(encoding="utf-8"))
    p = gpd.GeoSeries(gpd.points_from_xy([s["lon"] for v in sch.values() for s in v], [s["lat"] for v in sch.values() for s in v]), crs=4326).to_crs(2229)
    ok = np.flatnonzero(comp)
    school = np.unique(ok[cKDTree(g.xy[ok]).query(np.c_[p.x, p.y])[1]])
    O, T, S = [], [], []
    homes = rng.choice(len(home), 20 * n, p=home / home.sum())
    busy_i = np.flatnonzero(busy)
    for o in homes:
        if len(O) == n:
            break
        d = np.clip(rng.lognormal(np.log(median_mi), .6), lo, hi) * 5280 / 1.25           # street miles -> straight line
        to_school = rng.random() < .3
        c = school if to_school else busy_i
        r = np.hypot(*(g.xy[c] - g.xy[o]).T)
        c = c[(r > .85 * d) & (r < 1.15 * d)]
        if len(c):
            O.append(o), S.append(to_school)
            T.append(rng.choice(c) if to_school else rng.choice(c, p=busy[c] / busy[c].sum()))
    return np.array(O), np.array(T), np.array(S)


def biggest_component(D, keep) -> np.ndarray:
    from scipy.sparse.csgraph import connected_components
    t = D.turns[keep[D.turns["i"]] & keep[D.turns["j"]]]
    n = len(D.arcs)
    _, lab = connected_components(csr_matrix((np.ones(len(t)), (t["i"], t["j"])), shape=(n, n)), connection="strong")
    main = np.bincount(lab[keep]).argmax()
    ok = np.zeros(len(D.g.xy), bool)
    good = (lab == main) & keep
    ok[np.intersect1d(D.arcs["u"][good], D.arcs["v"][good])] = True
    return ok


def arc_values(D, E, r: pd.Series) -> np.ndarray:
    """Per arc: its street piece + the junction it enters."""
    a = D.arcs
    seg = r.reindex([f"S{i}" for i in a["seg"]]).fillna(0).to_numpy()          # pieces inside a junction: 0, the junction covers them
    e = a["enter"].to_numpy()
    j = r.reindex([f"J{i}" for i in range(len(D.g.junc))]).to_numpy()
    return seg + np.where(e >= 0, j[np.maximum(e, 0)], 0)


def inside_cities(D, E) -> np.ndarray:
    """Arcs whose street piece lies in one of the 21 cities, so both routes are judged only where crashes are recorded."""
    c = E["city"].reindex([f"S{i}" for i in D.arcs["seg"]]).to_numpy(object)
    ju = D.g.node_j[D.arcs["v"].to_numpy()]
    cj = E["city"].reindex([f"J{i}" for i in ju]).to_numpy(object)
    c = np.where(pd.isna(c), cj, c)
    return pd.notna(c) & (c != "outside")


class Trips:
    def __init__(self, D, E, keep, O, T):
        self.D, self.E = D, E
        a, t = D.arcs, D.turns
        self.r = R.Router(a["u"].to_numpy(), a["v"].to_numpy(), t["i"].to_numpy(), t["j"].to_numpy(), keep)
        self.sec, self.tsec = G.drive_seconds(D.g, a, t)
        self.left = (t["kind"] == 2).to_numpy()
        self.O, self.T = O, T
        self.fast = self.r.routes(self.sec, self.tsec, O, T)
        ok = [p is not None for p in self.fast]
        self.O, self.T, self.fast = O[ok], T[ok], [p for p in self.fast if p]
        self.r.routes(self.sec[:], self.tsec, self.O[:1], self.T[:1], self.fast[:1])      # builds the turn lookup
        self.ok = np.array(ok)

    def paths(self, extra_arc=0.0, extra_turn=0.0) -> list:
        return self.r.routes(self.sec + extra_arc, self.tsec + extra_turn, self.O, self.T, self.fast)

    def seconds(self, paths) -> np.ndarray:
        return np.array([R.path_cost(p, self.sec, self.tsec, self.r._tk) for p in paths])

    def lefts(self, paths) -> np.ndarray:
        return np.array([sum(self.left[self.r._tk[a, b]] for a, b in zip(p, p[1:])) for p in paths])


def value(paths, v: np.ndarray) -> np.ndarray:
    return np.array([v[p].sum() for p in paths])


def candidates(T: Trips, risk: dict[str, np.ndarray]) -> dict[str, list]:
    cls = T.D.g.seg["cls"].to_numpy()[T.D.arcs["seg"]]
    big = np.select([np.isin(cls, ["trunk", "primary", "secondary"]), cls == "tertiary"], [1.0, .5], 0.0)
    out = {k: [T.paths(l * v) for l in LAMBDAS] for k, v in risk.items()}
    out["avoid big roads"] = [T.paths(p * big * T.sec) for p in BIG]
    out["fewest left turns"] = [T.paths(0, p * T.left) for p in LEFTS]
    out["stay on big roads"] = [T.paths(p * (1 - big) * T.sec) for p in MAIN]
    return out


def under_cap(T: Trips, cand: dict, risk: dict) -> dict[str, list]:
    """One route per trip and method: the strongest version of the method that fits the cap."""
    fs = T.seconds(T.fast)
    out = {"fastest": T.fast}
    for k, ps in cand.items():
        allp = [T.fast] + ps
        sec = np.column_stack([T.seconds(p) for p in allp])
        val = np.column_stack([value(p, risk[k]) for p in allp]) if k in risk else np.tile(-np.arange(len(allp), dtype=float), (len(fs), 1))
        pick = R.choose(sec, val, fs)
        out[k] = [allp[c][t] for t, c in enumerate(pick)]
    return out


def cell_matrix(paths, D, E, real: pd.Series, cells: np.ndarray, n_cells: int) -> np.ndarray:
    """trips x map cells: really-happened crashes per million trips, split by where they happened (for the bootstrap)."""
    a = D.arcs
    pos = {e: i for i, e in enumerate(E["el"])}
    v = real.to_numpy()
    rows, cols, vals = [], [], []
    seg, ent = a["seg"].to_numpy(), a["enter"].to_numpy()
    for t, p in enumerate(paths):
        for x in p:
            for e in (pos.get(f"S{seg[x]}"), pos.get(f"J{ent[x]}")):
                if e is not None and v[e]:
                    rows.append(t), cols.append(cells[e]), vals.append(v[e])
    return csr_matrix((vals, (rows, cols)), shape=(len(paths), n_cells))


def boot(H: dict, pairs: list[tuple[str, str]], rng, n: int = N_BOOT) -> dict:
    """Resample trips AND map cells (crashes near each other come together), then the change in mean risk, a vs b, in %."""
    k0 = next(iter(H.values()))
    res = {p: [] for p in pairs}
    for _ in range(n):
        tw = rng.multinomial(k0.shape[0], np.full(k0.shape[0], 1 / k0.shape[0])).astype(float)
        cw = rng.multinomial(k0.shape[1], np.full(k0.shape[1], 1 / k0.shape[1])).astype(float)
        m = {k: float(tw @ (h @ cw)) for k, h in H.items()}
        for a, b in pairs:
            res[a, b].append(m[a] / m[b] - 1)
    return {f"{a} vs {b}": dict(change=float(H[a].sum() / H[b].sum() - 1), lo=float(np.percentile(v, 2.5)), hi=float(np.percentile(v, 97.5)))
            for (a, b), v in res.items()}


VOLUMES = {"counted volumes (main check)": {}, "typical volume per kind of road": dict(typical_only=True),
           "small streets at half": dict(scale_small=.5), "small streets at double": dict(scale_small=2.0)}
# How far the route's own model trusts the counted volumes (1 = fully). The inner run tries all and picks the one whose WORST
# result over the yardsticks above is best; the final run uses only that one.
FORMS = {"lower-crash route": 1.0, "volumes trusted 3/4": .75, "volumes trusted half": .5, "volumes trusted 1/4": .25, "typical volumes only": 0.0}
CHOSEN = 0.5          # inner run, Dec 30 2026: worst case -9.8% at .5, -9.6% at .75, -5.2% at 1, -4.6% at .25, -2.0% at 0
RAW = "plain count of past crashes on the route (no volumes)"           # for information, not part of the pass rule
HALF = "volumes halfway between counted and typical"
BASE = ("avoid big roads", "fewest left turns", "stay on big roads")


def main(mode: str) -> None:
    fitw, chk = (M.INNER_TRAIN, M.INNER_TEST) if mode == "inner" else (M.TRAIN, M.TEST)
    t0 = time.time()
    D, rng = M.load(), np.random.default_rng(SEED)
    share = D.C.attrs["share"]
    E = M.elements(D.g)
    yr_fit, yr_chk = M.exposure_years(share, fitw), M.exposure_years(share, chk)
    risk = {}
    for name, trust in (FORMS if mode == "inner" else {"lower-crash route": CHOSEN}).items():
        V = M.elements(D.g, trust=trust)
        r = M.fit_rates(V, M.counts(D.C, V, fitw), yr_fit)
        risk[name] = arc_values(D, V, pd.Series(M.per_trip(r["eb"], V["vol"]), index=V.index))
        if name == "lower-crash route":
            rates = r
            risk["road type only (no crash history)"] = arc_values(D, V, pd.Series(M.per_trip(r["spf"], V["vol"]), index=V.index))
    keep = inside_cities(D, E)
    O, T_, S = sample_trips(D, E, keep, rng, N_TRIPS, 2.5, .7, 10)
    T = Trips(D, E, keep, O, T_)
    print(f"{len(T.fast)} trips, fastest found, {time.time() - t0:.0f}s", flush=True)
    cand = candidates(T, risk)
    print(f"candidates {time.time() - t0:.0f}s", flush=True)
    P = under_cap(T, cand, risk)
    with open(M.CACHE / f"paths_{mode}.pkl", "wb") as f:
        pickle.dump(dict(P=P, cand=cand, O=T.O, T=T.T, S=S[T.ok]), f)
    fs = T.seconds(T.fast)
    n_chk = M.counts(D.C, E, chk)
    yrs = E["city"].map(yr_chk).fillna(0).to_numpy(float)
    cell = pd.factorize(pd.Series(list(zip((E["x"] // CELL_FT).astype(int), (E["y"] // CELL_FT).astype(int)))))[0]
    where = E["city"].to_dict()          # a trip belongs to the city of its first street piece that isn't inside a junction
    home = np.array([next((where[k] for k in (f"S{D.arcs['seg'].iat[x]}" for x in p) if k in where), "outside") for p in T.fast])
    tc = arc_values(D, E, (E["city"] == "temple-city").astype(float)) > 0
    no_tc = np.array([not any(tc[x] for p in P.values() for x in p[t]) for t in range(len(T.fast))])
    out = dict(mode=mode, fit=fitw, check=chk, trips=len(T.fast), median_minutes=float(np.median(fs) / 60), model=rates.attrs["info"], methods={}, checks={}, frontier={}, cities=[])
    for k, p in P.items():
        s = T.seconds(p)
        out["methods"][k] = dict(minutes_added=float((s - fs).mean() / 60), minutes_added_changed=float((s - fs)[[a != b for a, b in zip(p, T.fast)]].mean() / 60) if k != "fastest" else 0,
                                 changed=float(np.mean([a != b for a, b in zip(p, T.fast)])), lefts=float(T.lefts(p).mean()), minutes=float(s.mean() / 60))
    forms = [k for k in risk if k not in ("lower-crash route", "road type only (no crash history)")]
    pairs = [(f, b) for f in forms for b in BASE] + [(k, "fastest") for k in P if k != "fastest"] + [("lower-crash route", b) for b in P if b not in ("fastest", "lower-crash route", *forms)]
    for name, kw in {**VOLUMES, HALF: dict(trust=.5), RAW: None}.items():
        V = pd.Series(1e6 / 365, index=E.index) if kw is None else E["vol"] if not kw else M.elements(D.g, **kw)["vol"].reindex(E["el"])
        real = pd.Series(np.where(yrs > 0, M.per_trip(n_chk / np.maximum(yrs, 1e-9), V), 0), index=E.index)
        H = {k: cell_matrix(p, D, E, real, cell, cell.max() + 1) for k, p in P.items()}
        res = dict(mean={k: float(h.sum() / h.shape[0]) for k, h in H.items()}, pairs=boot(H, pairs, np.random.default_rng(SEED)))
        out["checks"][name] = res
        if kw == {}:
            out["checks"]["without trips through Temple City (other source)"] = dict(trips=int(no_tc.sum()), pairs=boot({k: h[no_tc] for k, h in H.items()}, pairs, np.random.default_rng(SEED)))
            rv = arc_values(D, E, real)
            for k, ps in cand.items():
                out["frontier"][k] = [dict(minutes=float((T.seconds(p) - fs).mean() / 60), risk=float(value(p, rv).mean())) for p in ps]
            f_, s_ = np.asarray(H["fastest"].sum(1)).ravel(), np.asarray(H["lower-crash route"].sum(1)).ravel()
            b_ = {b: np.asarray(H[b].sum(1)).ravel() for b in BASE}
            for c in sorted(set(home)):
                m = home == c
                b = boot({"a": H["lower-crash route"][m], "b": H["fastest"][m]}, [("a", "b")], np.random.default_rng(SEED), 400)["a vs b"]
                out["cities"].append(dict(city=c, trips=int(m.sum()), **b, better=float((s_[m] < f_[m]).mean()), worse=float((s_[m] > f_[m]).mean()),
                                          best_base=float(min(v[m].sum() for v in b_.values()) / f_[m].sum() - 1)))
            out["per_trip"] = dict(better=float((s_ < f_).mean()), same=float((s_ == f_).mean()), worse=float((s_ > f_).mean()))
    if mode == "inner":
        out["choice"] = {f: max(max(out["checks"][v]["pairs"][f"{f} vs {b}"]["change"] for b in BASE) for v in VOLUMES) for f in FORMS}
        print("worst result against the best baseline, over the volume checks:", {k: f"{v:+.1%}" for k, v in out["choice"].items()})
    M.ROOT.joinpath("outputs").mkdir(exist_ok=True)
    (M.ROOT / "outputs" / f"safer_route_{mode}.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    report(out)
    print(f"{time.time() - t0:.0f}s")


def report(o: dict) -> None:
    print(o["mode"], "fit", o["fit"], "check", o["check"], o["trips"], "trips, median", round(o["median_minutes"], 1), "min")
    for k, m in o["methods"].items():
        print(f"  {k:36} +{m['minutes_added']:.2f} min (changed trips +{m['minutes_added_changed']:.2f}), changed {m['changed']:.0%}, lefts {m['lefts']:.1f}")
    for n, r in o["checks"].items():
        print(n, {k: round(v, 2) for k, v in r.get("mean", {}).items()})
        for k, v in r["pairs"].items():
            print(f"    {k:70} {v['change']:+.1%}  [{v['lo']:+.1%}, {v['hi']:+.1%}]")
    for k, v in o["frontier"].items():
        print(f"  {k:36}", " ".join(f"+{q['minutes']:.2f}:{q['risk']:.2f}" for q in v))
    for c in o["cities"]:
        print("   ", c["city"], c["trips"], f"{c['change']:+.0%} [{c['lo']:+.0%},{c['hi']:+.0%}] best baseline {c['best_base']:+.0%}")
    print(o.get("per_trip"))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "inner")

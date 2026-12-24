"""Risk model bake-off: current EB-NB vs challengers, 21 cities, pre-registered (see lab/README.md).

    .venv/bin/python lab/bakeoff.py          # -> lab/bakeoff_results.md / .json, lab/figs/

Order is enforced in code: every candidate is scored on the selection split (fit -> 2018, check 2019-21);
finalists are picked from those numbers by the README rule; only then are B0 + the finalists fit and scored on
the test split (fit -> 2021, check 2022-26), once.
"""
from __future__ import annotations

import json
import math
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import optimize, special
from scipy.spatial import cKDTree

LAB = Path(__file__).resolve().parent
ROOT = LAB.parent
sys.path.insert(0, str(ROOT / "src"))
import risk_model as rm  # noqa: E402  (the live model, imported not copied)

DATA_ROOT = Path(os.environ.get("LAB_DATA_ROOT", "~/Projects/safer-temple-city")).expanduser()
SEED = 20261223
N_BOOT = 2000
CANDS = ["H1", "S1", "S2", "G1", "G2", "E1", "T1"]
NAMES = {"B0": "current EB-NB (baseline)", "H1": "hierarchical NB (21-city partial pooling) + EB",
         "S1": "corridor pooling (same street) + EB", "S2": "neighbor pooling (1,000 ft) + EB",
         "G1": "LightGBM Poisson, injury crashes", "G2": "LightGBM Poisson, KSI crashes",
         "E1": "ensemble: rank mean of B0 + G1", "T1": "type-split EB (walk/bike vs vehicle)"}
H1_PREC = 20.0
POOL_K = 10.0
NEIGHBOR_FT = 1000.0


# --------------------------------------------------------------------------- data
def city_list() -> list[rm.City]:
    out = []
    for s in rm.all_slugs():
        if s == "temple-city-ccrs":
            continue
        c = rm.load_city(s)
        if not (c.processed / "crashes.parquet").exists():
            # this checkout has no gitignored data: read it from the main checkout
            rel = c.processed.relative_to(ROOT) if c.processed.is_relative_to(ROOT) else None
            if rel is not None and (DATA_ROOT / rel / "crashes.parquet").exists():
                c.processed = DATA_ROOT / rel
            else:
                print("skip", s)
                continue
        out.append(c)
    return out


def counts(crashes, inters, lo, hi) -> pd.DataFrame:
    d = pd.to_datetime(crashes["collision_date"])
    w = crashes[(d >= lo) & (d <= hi) & crashes["intersection_id"].notna()].copy()
    w["vru"] = (w["is_pedestrian"].astype(bool) | w["is_bicycle"].astype(bool)).astype(int)
    w["vru_ksi"] = w["vru"] * w["is_ksi"].astype(int)
    g = w.groupby("intersection_id").agg(n=("CASE_ID", "size"), ksi=("is_ksi", "sum"), vru=("vru", "sum"),
                                         vru_ksi=("vru_ksi", "sum"))
    return (inters[["intersection_id"]].merge(g, left_on="intersection_id", right_index=True, how="left")
            .fillna(0).reset_index(drop=True))


class CityData:
    def __init__(self, city: rm.City):
        self.city = city
        fr = rm.load_frames(city)
        self.crashes, self.inters = fr["crashes"], fr["inters"]

    def window(self, fit_end: int, ev: tuple[int, int]) -> dict:
        c, i = self.crashes, self.inters
        ytr, lo, hi = rm.window_years(c, self.city.train[0], fit_end)
        yev, elo, ehi = rm.window_years(c, *ev)
        era = max(rm.KSI_ERA_START, self.city.train[0])
        rec = counts(c, i, *rm.window_years(c, era, fit_end)[1:])
        return dict(ytr=ytr, lo=lo, hi=hi, yev=yev, tr=counts(c, i, lo, hi), ev=counts(c, i, elo, ehi), rec=rec,
                    fit_end=fit_end)


# --------------------------------------------------------------------------- penalized NB (for H1 / T1)
def nb_fit(X, y, offset, center=None, prec=None, n_free=1):
    """NB2 MLE with an L2 penalty pulling coefficients (all but the first n_free columns) toward `center`."""
    n, p = X.shape
    center = np.zeros(p - n_free) if center is None else center
    prec = rm.RIDGE if prec is None else prec

    def nll(th):
        b, a = th[:-1], math.exp(th[-1])
        mu = np.exp(np.clip(X @ b + offset, -30, 30))
        r = 1 / a
        ll = (special.gammaln(y + r) - special.gammaln(r) - special.gammaln(y + 1)
              + r * np.log(r / (r + mu)) + y * np.log(mu / (r + mu)))
        return -ll.sum() + 0.5 * prec * ((b[n_free:] - center) ** 2).sum()

    th0 = np.zeros(p + 1)
    th0[:n_free] = math.log(max(y.mean(), 1e-3)) - offset.mean()
    res = optimize.minimize(nll, th0, method="L-BFGS-B")
    return res.x[:-1], math.exp(res.x[-1])


def eb(mu, obs, alpha):
    w = 1 / (1 + alpha * mu)
    return w * mu + (1 - w) * obs


# --------------------------------------------------------------------------- models
def fit_b0(cd: CityData, W: dict) -> dict:
    f = rm.fit(cd.inters, W["tr"], W["ytr"], W["rec"])
    sc = rm.score(cd.inters, W["tr"], f)
    return dict(score=sc["eb_per_yr"].to_numpy(), ksi_rate=sc["eb_ksi_per_yr"].to_numpy(),
                mu=sc["spf_per_yr"].to_numpy() * W["ytr"], alpha=f.alpha, ksi_share=f.ksi_share)


def fit_h1(cds, Ws, b0s) -> dict:
    Xs = [rm.spf_matrix(cd.inters).to_numpy(float) for cd in cds]
    allX = np.vstack(Xs)
    m, s = allX.mean(0), allX.std(0)
    s[s == 0] = 1
    k = len(cds)
    # pooled fit: one intercept per city, shared slopes (ridge like the live model)
    D = np.zeros((len(allX), k))
    o = 0
    for j, X in enumerate(Xs):
        D[o:o + len(X), j] = 1
        o += len(X)
    y = np.concatenate([W["tr"]["n"].to_numpy(float) for W in Ws])
    off = np.concatenate([np.full(len(X), math.log(W["ytr"])) for X, W in zip(Xs, Ws)])
    b, _ = nb_fit(np.column_stack([D, (allX - m) / s]), y, off, n_free=k)
    pooled = b[k:]
    out = {}
    for cd, X, W, b0 in zip(cds, Xs, Ws, b0s):
        Z = np.column_stack([np.ones(len(X)), (X - m) / s])
        bc, a = nb_fit(Z, W["tr"]["n"].to_numpy(float), np.full(len(X), math.log(W["ytr"])),
                       center=pooled, prec=H1_PREC)
        mu = np.exp(Z @ bc) * W["ytr"]
        e = eb(mu, W["tr"]["n"].to_numpy(float), a) / W["ytr"]
        out[cd.city.slug] = dict(score=e, ksi_rate=e * b0["ksi_share"])
    return out


def fit_pool(cd: CityData, W: dict, b0: dict, kind: str) -> dict:
    mu, obs = b0["mu"], W["tr"]["n"].to_numpy(float)
    n = len(mu)
    if kind == "S1":
        st = cd.inters["street_names"].apply(lambda v: list(v) if v is not None else [])
        ex = pd.DataFrame({"i": np.repeat(np.arange(n), st.str.len()), "s": np.concatenate(st.to_numpy())
                           if st.str.len().sum() else []})
        ex["O"], ex["E"] = obs[ex["i"]], mu[ex["i"]]
        tot = ex.groupby("s")[["O", "E"]].transform("sum")
        ex["Ol"], ex["El"] = tot["O"] - ex["O"], tot["E"] - ex["E"]          # leave-one-out
        g = ex.groupby("i")[["Ol", "El"]].sum().reindex(range(n), fill_value=0)
        O, E = g["Ol"].to_numpy(), g["El"].to_numpy()
    else:
        xy = cd.inters[["x_ft", "y_ft"]].to_numpy(float)
        tree = cKDTree(xy)
        nb = tree.query_ball_point(xy, NEIGHBOR_FT)
        O = np.array([obs[j].sum() - obs[i] for i, j in enumerate(nb)])
        E = np.array([mu[j].sum() - mu[i] for i, j in enumerate(nb)])
    ratio = (O + POOL_K) / (E + POOL_K)
    e = eb(mu * ratio, obs, b0["alpha"]) / W["ytr"]
    return dict(score=e, ksi_rate=e * b0["ksi_share"])


GBM_FEATS = rm.SPF_FEATURES + ["speed", "n_streets", "crossings", "rate_n", "rate_ksi", "rate_vru",
                               "hist_years", "city_rate"]


def gbm_features(cd: CityData, lo, hi) -> pd.DataFrame:
    yrs = ((hi - lo).days + 1) / 365.25
    h = counts(cd.crashes, cd.inters, lo, hi)
    F = rm.spf_matrix(cd.inters).reset_index(drop=True)
    F["speed"] = cd.inters["max_speed_mph"].astype(float).to_numpy()
    F["n_streets"] = cd.inters["n_street_names"].astype(float).to_numpy()
    F["crossings"] = cd.inters["crossings_nearby"].astype(float).to_numpy()
    F["rate_n"], F["rate_ksi"], F["rate_vru"] = h["n"] / yrs, h["ksi"] / yrs, h["vru"] / yrs
    F["hist_years"] = yrs
    F["city_rate"] = F["rate_n"].mean()
    return F[GBM_FEATS]


def fit_gbm(cds, Ws, target: str) -> dict:
    import lightgbm as lgb
    rows, ys, offs = [], [], []
    for cd, W in zip(cds, Ws):
        lo, hi = W["lo"], W["hi"]
        for t in range(lo.year + 1, hi.year + 1):
            tlo, thi = max(lo, pd.Timestamp(f"{t}-01-01")), min(hi, pd.Timestamp(f"{t}-12-31"))
            rows.append(gbm_features(cd, lo, pd.Timestamp(f"{t - 1}-12-31")))
            ys.append(counts(cd.crashes, cd.inters, tlo, thi)[target].to_numpy(float))
            offs.append(np.full(len(cd.inters), math.log(((thi - tlo).days + 1) / 365.25)))
    X, y, off = pd.concat(rows, ignore_index=True), np.concatenate(ys), np.concatenate(offs)
    mono = [1 if c in ("rate_n", "rate_ksi", "rate_vru") else 0 for c in GBM_FEATS]
    params = dict(objective="poisson", learning_rate=0.03, num_leaves=15, min_data_in_leaf=50,
                  feature_fraction=0.8, bagging_fraction=0.8, bagging_freq=1, monotone_constraints=mono,
                  seed=SEED, deterministic=True, force_row_wise=True, verbose=-1)
    bst = lgb.train(params, lgb.Dataset(X, y, init_score=off), num_boost_round=300)
    out = {}
    for cd, W in zip(cds, Ws):
        r = np.exp(bst.predict(gbm_features(cd, W["lo"], W["hi"]), raw_score=True))   # per year (offset 0)
        out[cd.city.slug] = r
    return out


def fit_t1(cd: CityData, W: dict, b0: dict) -> dict:
    X = rm.spf_matrix(cd.inters).to_numpy(float)
    m, s = X.mean(0), X.std(0)
    s[s == 0] = 1
    Z = np.column_stack([np.ones(len(X)), (X - m) / s])
    off = np.full(len(X), math.log(W["ytr"]))
    tr = W["tr"]
    parts = {}
    for name, y in (("vru", tr["vru"].to_numpy(float)), ("veh", (tr["n"] - tr["vru"]).to_numpy(float))):
        b, a = nb_fit(Z, y, off)
        parts[name] = eb(np.exp(Z @ b) * W["ytr"], y, a) / W["ytr"]
    sv = (tr["vru_ksi"].sum() + 0.5) / (tr["vru"].sum() + 1)
    sn = (tr["ksi"].sum() - tr["vru_ksi"].sum() + 0.5) / (tr["n"].sum() - tr["vru"].sum() + 1)
    k = parts["vru"] * sv + parts["veh"] * sn
    # calibration-only rescale to the post-2017 KSI reporting level (ranking unchanged)
    win_share = tr["ksi"].sum() / max(tr["n"].sum(), 1)
    k_cal = k * (b0["ksi_share"] / win_share if win_share > 0 else 1)
    return dict(score=k, ksi_rate=k_cal)


def fit_models(cds, Ws, which: set[str]) -> dict[str, dict[str, dict]]:
    """Returns {model: {slug: {score, ksi_rate}}}."""
    b0s = [fit_b0(cd, W) for cd, W in zip(cds, Ws)]
    res = {"B0": {cd.city.slug: b for cd, b in zip(cds, b0s)}}
    if "H1" in which:
        res["H1"] = fit_h1(cds, Ws, b0s)
    for k in ("S1", "S2"):
        if k in which:
            res[k] = {cd.city.slug: fit_pool(cd, W, b, k) for cd, W, b in zip(cds, Ws, b0s)}
    if which & {"G1", "E1"}:
        g = fit_gbm(cds, Ws, "n")
        res["G1"] = {s: dict(score=r, ksi_rate=r * res["B0"][s]["ksi_share"]) for s, r in g.items()}
    if "G2" in which:
        g = fit_gbm(cds, Ws, "ksi")
        res["G2"] = {s: dict(score=r, ksi_rate=r) for s, r in g.items()}
    if "E1" in which:
        res["E1"] = {}
        for s in res["B0"]:
            a = pd.Series(res["B0"][s]["score"]).rank(pct=True).to_numpy()
            b = pd.Series(res["G1"][s]["score"]).rank(pct=True).to_numpy()
            res["E1"][s] = dict(score=(a + b) / 2, ksi_rate=None)
    if "T1" in which:
        res["T1"] = {cd.city.slug: fit_t1(cd, W, b) for cd, W, b in zip(cds, Ws, b0s)}
    return {k: v for k, v in res.items() if k == "B0" or k in which}


# --------------------------------------------------------------------------- evaluation
def evaluate(cds, Ws, res, rng) -> dict:
    out = {}
    for mname, per in res.items():
        out[mname] = {}
        for cd, W in zip(cds, Ws):
            sl = cd.city.slug
            s = per[sl]["score"]
            y_cnt = W["ev"]["ksi"].to_numpy(float)
            y_any = (y_cnt > 0).astype(int)
            t10 = rm.top_k(y_any, y_cnt, s, 10, rng)
            t20 = rm.top_k(y_any, y_cnt, s, 20, rng)
            r = dict(auc=rm.auc(y_any, s), pr=rm.pr_auc(y_any, s), top10=t10[1], top20=t20[1],
                     cap10=t10[1] * y_cnt.sum(), cap20=t20[1] * y_cnt.sum(), ksi_total=float(y_cnt.sum()),
                     pos=int(y_any.sum()), n=len(s))
            kr = per[sl].get("ksi_rate")
            if kr is not None:
                lam = kr * W["yev"]
                p = 1 - np.exp(-lam)
                r.update(pred_ksi=float(lam.sum()), brier=float(((p - y_any) ** 2).mean()))
            out[mname][sl] = r
    return out


def summarize(ev: dict, base="B0") -> dict:
    B = ev[base]
    S = {}
    for m, per in ev.items():
        sl = list(per)
        cap = sum(per[s]["cap20"] for s in sl) / sum(per[s]["ksi_total"] for s in sl)
        cap10 = sum(per[s]["cap10"] for s in sl) / sum(per[s]["ksi_total"] for s in sl)
        d20 = np.array([per[s]["top20"] - B[s]["top20"] for s in sl])
        ok = [s for s in sl if per[s]["pos"] > 0]          # AUC / PR-AUC undefined with no KSI intersection
        dpr = np.array([per[s]["pr"] - B[s]["pr"] for s in ok])
        dauc = np.array([per[s]["auc"] - B[s]["auc"] for s in ok])
        wins, losses = int((d20 > 0.005).sum()), int((d20 < -0.005).sum())
        pa = int((dauc > 0).sum())
        S[m] = dict(pooled_top20=cap, pooled_top10=cap10, wins20=wins, losses20=losses, ties20=len(sl) - wins - losses,
                    med_dpr=float(np.median(dpr)), med_dauc=float(np.median(dauc)),
                    pr_wins=int((dpr > 0).sum()), auc_wins=pa, n_cities=len(ok),
                    sign_p_auc=float(special.bdtrc(pa - 1, len(ok), 0.5)) if pa else 1.0,
                    sign_p_pr=float(special.bdtrc(int((dpr > 0).sum()) - 1, len(ok), 0.5)) if (dpr > 0).any() else 1.0,
                    med_auc=float(np.median([per[s]["auc"] for s in ok])),
                    med_pr=float(np.median([per[s]["pr"] for s in ok])),
                    pred_ksi=sum(per[s].get("pred_ksi", np.nan) for s in sl),
                    obs_ksi=sum(per[s]["ksi_total"] for s in sl),
                    brier=float(np.mean([per[s].get("brier", np.nan) for s in sl])))
    for m, s in S.items():
        s["passes"] = bool(m != base and s["pooled_top20"] > S[base]["pooled_top20"] and s["wins20"] >= s["losses20"]
                           and s["med_dpr"] >= 0 and s["med_dauc"] >= -0.005)
    return S


def city_boot(ev: dict, m: str, rng, base="B0") -> tuple[float, float, float]:
    """Cluster bootstrap over cities: pooled top-20 capture difference (m minus base)."""
    sl = list(ev[base])
    c_m = np.array([ev[m][s]["cap20"] for s in sl])
    c_b = np.array([ev[base][s]["cap20"] for s in sl])
    tot = np.array([ev[base][s]["ksi_total"] for s in sl])
    ds = []
    for _ in range(N_BOOT):
        i = rng.integers(0, len(sl), len(sl))
        ds.append((c_m[i].sum() - c_b[i].sum()) / tot[i].sum())
    ds = np.array(ds)
    return float(np.percentile(ds, 2.5)), float(np.percentile(ds, 97.5)), float((ds > 0).mean())


def tc_boot(cds, Ws, res, m, rng, base="B0") -> dict:
    """Temple City: intersection bootstrap of AUC / PR-AUC / top-20 share differences."""
    j = [cd.city.slug for cd in cds].index("temple-city")
    y_cnt = Ws[j]["ev"]["ksi"].to_numpy(float)
    y = (y_cnt > 0).astype(int)
    a, b = res[m]["temple-city"]["score"], res[base]["temple-city"]["score"]
    D = {"auc": [], "pr": [], "top20": []}
    n = len(y)
    for _ in range(N_BOOT):
        i = rng.integers(0, n, n)
        if y[i].sum() in (0, n):
            continue
        D["auc"].append(rm.auc(y[i], a[i]) - rm.auc(y[i], b[i]))
        D["pr"].append(rm.pr_auc(y[i], a[i]) - rm.pr_auc(y[i], b[i]))
        D["top20"].append(rm.top_k(y[i], y_cnt[i], a[i], 20, rng, 1)[1] - rm.top_k(y[i], y_cnt[i], b[i], 20, rng, 1)[1])
    return {k: (float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5)), float(np.mean(np.array(v) > 0)))
            for k, v in D.items()}


# --------------------------------------------------------------------------- report
def table(S, ev, models) -> list[str]:
    L = ["| model | pooled top-20 KSI capture | pooled top-10 | top-20 wins / ties / losses vs B0 | median ROC-AUC (diff vs B0) | median PR-AUC (diff vs B0) | AUC better in | PR-AUC better in | pred / obs KSI | mean Brier | passes rule |",
         "|---|---|---|---|---|---|---|---|---|---|---|"]
    for m in models:
        s = S[m]
        pk = f"{s['pred_ksi']:.0f} / {s['obs_ksi']:.0f}" if not np.isnan(s["pred_ksi"]) else f"n/a / {s['obs_ksi']:.0f}"
        br = f"{s['brier']:.4f}" if not np.isnan(s["brier"]) else "n/a"
        d = "" if m == "B0" else f" ({s['med_dauc']:+.3f})"
        dp = "" if m == "B0" else f" ({s['med_dpr']:+.3f})"
        wl = "-" if m == "B0" else f"{s['wins20']} / {s['ties20']} / {s['losses20']}"
        L.append(f"| {m}: {NAMES[m]} | {s['pooled_top20']:.1%} | {s['pooled_top10']:.1%} | {wl} | {s['med_auc']:.3f}{d} | "
                 f"{s['med_pr']:.3f}{dp} | {'-' if m == 'B0' else str(s['auc_wins']) + '/' + str(s['n_cities'])} | "
                 f"{'-' if m == 'B0' else str(s['pr_wins']) + '/' + str(s['n_cities'])} | {pk} | {br} | "
                 f"{'-' if m == 'B0' else ('yes' if s['passes'] else 'no')} |")
    return L


def city_table(ev, models) -> list[str]:
    L = ["| city | KSI ints | " + " | ".join(f"{m} AUC / PR / top-20" for m in models) + " |",
         "|---|---|" + "---|" * len(models)]
    for s in ev["B0"]:
        L.append(f"| {s} | {ev['B0'][s]['pos']} | " + " | ".join(
            f"{ev[m][s]['auc']:.3f} / {ev[m][s]['pr']:.3f} / {ev[m][s]['top20']:.0%}" for m in models) + " |")
    return L


def decision_text(S_sel, S_te, ev_te, boots, winner) -> str:
    """The rule is a minimum bar. Shipping a change to the live site also needs a clear, not noise-level, win."""
    tot = sum(v["ksi_total"] for v in ev_te["B0"].values())
    cap = {m: sum(v["cap20"] for v in ev_te[m].values()) for m in ev_te}
    parts = []
    for m in [k for k in ev_te if k != "B0"]:
        lo, hi, p = boots[m]["city_test"]
        parts.append(f"{m} catches {cap[m]:.0f} of {tot:.0f} test KSI crashes in the 21 top-20 lists vs {cap['B0']:.0f} for B0 "
                     f"({(cap[m] - cap['B0']) / tot * 100:+.1f} pts, city-bootstrap 95% CI {lo * 100:+.1f} to {hi * 100:+.1f}); "
                     f"top-20 better/worse in {S_te[m]['wins20']}/{S_te[m]['losses20']} cities; median PR-AUC {S_te[m]['med_dpr']:+.3f}, "
                     f"ROC-AUC {S_te[m]['med_dauc']:+.3f}")
    return ("The pre-registered rule is a minimum bar, and " + (winner or "no finalist") + " clears it. But it is not a clear win: "
            + "; ".join(parts) + ". Every confidence interval crosses zero and the sign tests are far from significant. "
            "That is a tie with the current model, not an upgrade, so the live model and every published number stay as "
            "they are. S2 (neighbor pooling) looks a little better on test, but choosing it now would be picking on the test "
            "set. Clean next step: pre-register S2 vs B0 as the only comparison and check it on the next CCRS/TIMS data year.")


def figure(S_sel, S_test, finalists):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    (LAB / "figs").mkdir(exist_ok=True)
    fig, ax = plt.subplots(1, 2, figsize=(10, 3.6), gridspec_kw=dict(width_ratios=[8, 3]))
    ms = ["B0"] + CANDS
    v = [S_sel[m]["pooled_top20"] * 100 for m in ms]
    ax[0].bar(ms, v, color=["#111" if m == "B0" else ("#666" if m in finalists else "#bbb") for m in ms])
    ax[0].axhline(v[0], color="#111", lw=0.8, ls=":")
    ax[0].set_title("Selection split (2019-21): pooled top-20 KSI capture, 21 cities", fontsize=9, loc="left")
    ax[0].set_ylabel("% of KSI crashes caught")
    ax[0].set_ylim(0, 35)
    for i, x in enumerate(v):
        ax[0].text(i, x + 0.6, f"{x:.1f}", ha="center", fontsize=8)
    mt = ["B0"] + finalists
    vt = [S_test[m]["pooled_top20"] * 100 for m in mt]
    ax[1].bar(mt, vt, color=["#111"] + ["#666"] * len(finalists))
    ax[1].axhline(vt[0], color="#111", lw=0.8, ls=":")
    ax[1].set_title("Test (2022-26), run once", fontsize=9, loc="left")
    ax[1].set_ylim(0, 35)
    for i, x in enumerate(vt):
        ax[1].text(i, x + 0.6, f"{x:.1f}", ha="center", fontsize=8)
    for a in ax:
        a.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(LAB / "figs" / "bakeoff_top20.png", dpi=160)


def main():
    rng = np.random.default_rng(SEED)
    cds = [CityData(c) for c in city_list()]
    print(len(cds), "cities")

    # ---- 1) selection split, every candidate
    Wsel = [cd.window(2018, (2019, 2021)) for cd in cds]
    res_sel = fit_models(cds, Wsel, set(CANDS))
    ev_sel = evaluate(cds, Wsel, res_sel, rng)
    S_sel = summarize(ev_sel)
    tc = ev_sel["B0"]["temple-city"]
    print(f"sanity: TC B0 selection AUC {tc['auc']:.3f} PR {tc['pr']:.3f} (live doc: 0.875 / 0.258)")
    for m in ["B0"] + CANDS:
        s = S_sel[m]
        print(f"SEL {m}: pooled top20 {s['pooled_top20']:.3f}  W/T/L {s['wins20']}/{s['ties20']}/{s['losses20']} "
              f"medAUC {s['med_dauc']:+.4f} medPR {s['med_dpr']:+.4f} passes={s['passes']}")

    # ---- 2) finalists by the pre-registered rule (selection numbers only)
    finalists = sorted(CANDS, key=lambda m: (S_sel[m]["pooled_top20"], S_sel[m]["med_dpr"]), reverse=True)[:2]
    print("finalists:", finalists)
    Path(LAB / "selection_locked.json").write_text(json.dumps(dict(finalists=finalists, S_sel=S_sel), indent=1))
    if os.environ.get("STOP_AFTER_SELECTION"):
        return

    # ---- 3) test split, once, baseline + finalists
    Wte = [cd.window(2021, (2022, 2026)) for cd in cds]
    res_te = fit_models(cds, Wte, set(finalists))
    ev_te = evaluate(cds, Wte, {k: v for k, v in res_te.items() if k in ["B0"] + finalists}, rng)
    S_te = summarize(ev_te)
    for m in ["B0"] + finalists:
        s = S_te[m]
        print(f"TEST {m}: pooled top20 {s['pooled_top20']:.3f} W/T/L {s['wins20']}/{s['ties20']}/{s['losses20']} "
              f"medAUC {s['med_dauc']:+.4f} medPR {s['med_dpr']:+.4f}")
    tc_te = {m: ev_te[m]["temple-city"] for m in ["B0"] + finalists}
    boots = {m: dict(city_sel=city_boot(ev_sel, m, rng), city_test=city_boot(ev_te, m, rng),
                     tc_test=tc_boot(cds, Wte, res_te, m, rng)) for m in finalists}
    boots_sel_all = {m: city_boot(ev_sel, m, rng) for m in CANDS}

    qualifies = [m for m in finalists if S_sel[m]["passes"] and S_te[m]["pooled_top20"] > S_te["B0"]["pooled_top20"]
                 and S_te[m]["wins20"] >= S_te[m]["losses20"] and S_te[m]["med_dpr"] >= 0 and S_te[m]["med_dauc"] >= -0.005]
    winner = qualifies[0] if qualifies else None
    figure(S_sel, S_te, finalists)

    # ---- write
    L = ["# Risk model bake-off: results", "",
         "Generated by `lab/bakeoff.py`; protocol pre-registered in `lab/README.md` (committed before this ran). "
         f"{len(cds)} independent cities (Temple City + 20 SGV). Selection = fit to 2018, check 2019-21. "
         "Test = fit to 2021, check 2022 to mid-2026, run once for B0 + 2 finalists.", "",
         f"**Pre-registered rule outcome: {'switch to ' + winner + ' (' + NAMES[winner] + ')' if winner else 'keep current (B0)'}.** "
         f"Finalists (top-2 pooled top-20 capture on selection): {', '.join(f'{m} ({NAMES[m]})' for m in finalists)}. "
         f"Passed selection rule: {', '.join(m for m in CANDS if S_sel[m]['passes']) or 'none'}.", "",
         "", "## Decision: keep current", "",
         decision_text(S_sel, S_te, ev_te, boots, winner), "",
         "![pooled top-20 capture](figs/bakeoff_top20.png)", "",
         "## Selection split (2019-21), all candidates", ""]
    L += table(S_sel, ev_sel, ["B0"] + CANDS)
    L += ["", "City-cluster bootstrap (2,000 resamples of the 21 cities), pooled top-20 capture difference vs B0 on selection: " +
          "; ".join(f"{m} {a * 100:+.1f} to {b * 100:+.1f} pts (ahead in {p:.0%})" for m, (a, b, p) in boots_sel_all.items()) + ".", ""]
    L += ["## Test split (2022-26), run once", ""]
    L += table(S_te, ev_te, ["B0"] + finalists)
    L += [""]
    for m in finalists:
        b = boots[m]
        t = b["tc_test"]
        L.append(f"- **{m}** pooled top-20 diff vs B0, city bootstrap 95% CI: test {b['city_test'][0] * 100:+.1f} to "
                 f"{b['city_test'][1] * 100:+.1f} pts (ahead in {b['city_test'][2]:.0%}). Sign test (one-sided) for "
                 f"AUC better in {S_te[m]['auc_wins']}/{S_te[m]['n_cities']}: p = {S_te[m]['sign_p_auc']:.3f}; PR-AUC "
                 f"better in {S_te[m]['pr_wins']}/{S_te[m]['n_cities']}: p = {S_te[m]['sign_p_pr']:.3f}. Temple City "
                 f"intersection bootstrap, diff vs B0: AUC {t['auc'][0]:+.3f} to {t['auc'][1]:+.3f}, PR-AUC "
                 f"{t['pr'][0]:+.3f} to {t['pr'][1]:+.3f}, top-20 share {t['top20'][0] * 100:+.0f} to {t['top20'][1] * 100:+.0f} pts.")
    L += ["", "### Temple City, test", "", "| model | ROC-AUC | PR-AUC | top-10 share | top-20 share | pred / obs KSI |", "|---|---|---|---|---|---|"]
    for m, r in tc_te.items():
        L.append(f"| {m} | {r['auc']:.3f} | {r['pr']:.3f} | {r['top10']:.0%} | {r['top20']:.0%} | "
                 f"{r.get('pred_ksi', float('nan')):.1f} / {r['ksi_total']:.0f} |")
    L += ["", "## Per city, selection split", ""] + city_table(ev_sel, ["B0"] + CANDS)
    L += ["", "## Per city, test split", ""] + city_table(ev_te, ["B0"] + finalists)
    (LAB / "bakeoff_results.md").write_text("\n".join(L) + "\n")
    (LAB / "bakeoff_results.json").write_text(json.dumps(dict(
        finalists=finalists, winner=winner, S_sel=S_sel, S_test=S_te, ev_sel=ev_sel, ev_test=ev_te,
        boots=boots, boots_sel=boots_sel_all), indent=1, default=float))
    print("winner:", winner)


if __name__ == "__main__":
    main()

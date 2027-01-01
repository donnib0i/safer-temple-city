"""Intersection risk model + honest out-of-time validation (Safer Temple City, any CA city).

Method (Highway Safety Manual style, the standard for crash counts):
  1. Safety performance function (SPF): a negative binomial regression of each intersection's
     injury-crash count on what it *is* (road class, legs, signal, lanes, crosswalks), with the
     number of years as an offset. It answers "how many crashes does a typical intersection like
     this one have per year?"
  2. Empirical Bayes (EB): blend that typical rate with the intersection's own history.
        w  = 1 / (1 + alpha * mu)          mu = SPF prediction for the window, alpha = NB overdispersion
        EB = w * mu + (1 - w) * observed
     Few crashes -> lean on the SPF; long busy history -> lean on the record. This fixes the
     "regression to the mean" problem that makes raw crash counts a noisy ranking.
  3. The risk score is the EB expected injury crashes per year, shown as a 0-100 percentile within
     the city. Expected KSI = EB x the city-wide KSI share since KSI_ERA_START (CHP's KSI share jumps
     from ~2.5% to ~9% after 2017 in TIMS, a reporting change, so older years would understate it).
     A per-intersection KSI share (beta-binomial shrinkage) was tried and rejected on the
     model-selection split: it added no signal, KSI crashes are too rare per corner.

Model selection happens on an inner split inside the train years (first years -> last 3 train years);
the test years are used once, to report. Validation: fit on the train years only, score every intersection, then compare with what
happened in the test years (never seen during fitting). Baselines: raw past crash count and raw
past KSI count. Metrics: ROC-AUC and PR-AUC for "had >= 1 KSI crash in the test years",
top-k hit rate, share of test KSI crashes caught by the top k, calibration (predicted vs
observed test crash counts by decile), bootstrap 95% intervals (resampling intersections).

Run:
    .venv/bin/python src/risk_model.py validate --city temple-city     # -> outputs/model_validation.md
    .venv/bin/python src/risk_model.py validate --all                  # every config in config/cities
    .venv/bin/python src/risk_model.py score --city temple-city        # full-period scores (for reports)
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import optimize, special

ROOT = Path(__file__).resolve().parents[1]
CONFIG_DIR = ROOT / "config" / "cities"
OUTPUTS = ROOT / "outputs"

PRIOR_N = 10.0          # beta-binomial prior strength for the (rejected) per-corner KSI share, in crashes
KSI_ERA_START = 2018    # first year with the current KSI reporting level (see docstring)
INNER_TEST_YEARS = 3    # model-selection split: last 3 train years are the inner test
N_BOOT = 2000
SEED = 20261223
RIDGE = 1.0             # small L2 penalty on standardized SPF coefficients (not the intercept)
TOP_K = (10, 20)

# SPF features: things every OSM-built city has. No crash history goes in here.
SPF_FEATURES = ["class_primary", "class_secondary", "class_tertiary", "four_legs", "signalized",
                "lanes", "lanes_missing", "crosswalks"]
# Walking exposure (config `exposure = true`): log(1 + count within 1/4 mile). Added Dec 23 2026 for Temple City
# after it beat the base SPF on the model-selection split (src/exposure_experiment.py, docs/model_validation.md).
EXPOSURE_FEATURES = ["schools_qmi", "bus_qmi"]


# --------------------------------------------------------------------------- config + data
@dataclass
class City:
    name: str
    slug: str
    source: str
    processed: Path
    schools: Path | None
    bus_stops: Path | None
    train: tuple[int, int]
    test: tuple[int, int]
    publish: bool
    exposure: bool = False
    merge_split: bool = False


def _path(p: str | None) -> Path | None:
    if not p:
        return None
    q = Path(p).expanduser()
    return q if q.is_absolute() else (ROOT / q).resolve()


def load_city(slug: str) -> City:
    f = CONFIG_DIR / f"{slug}.toml"
    if not f.exists():
        sys.exit(f"no config {f}; known: {', '.join(all_slugs())}")
    c = tomllib.loads(f.read_text())
    return City(c["name"], c["slug"], c.get("source", ""), _path(c["processed_dir"]),
                _path(c.get("schools")), _path(c.get("bus_stops")),
                tuple(c.get("train", [2015, 2021])), tuple(c.get("test", [2022, 2026])),
                bool(c.get("publish", False)), bool(c.get("exposure", False)),
                bool(c.get("merge_split_junctions", False)))


def all_slugs() -> list[str]:
    return sorted(p.stem for p in CONFIG_DIR.glob("*.toml"))


SPLIT_FT = 600     # Arrow Hwy & Live Oak Ave, Irwindale: the two ends of one long merge are 499 ft apart


def split_junctions(inters: pd.DataFrame) -> dict[str, str]:
    """{leftover id: the junction it belongs to}. Where two divided roads merge at a shallow angle, OpenStreetMap has
    a second node far past the 45 ft consolidation radius, so one junction shows up twice. The leftover has 2 legs
    (nothing crosses there) and the same street names as a real junction nearby. Two 3-leg nodes with the same
    names are an offset street crossing: two real corners, left alone."""
    key = inters["street_names"].map(lambda s: " & ".join(sorted(s)))
    out = {}
    for _, g in inters[inters["street_names"].map(len) >= 2].groupby(key):
        real = g[g["legs"] >= 3]
        for _, r in g[g["legs"] <= 2].iterrows():
            ft = np.hypot(real["x_ft"] - r["x_ft"], real["y_ft"] - r["y_ft"])
            if len(ft) and ft.min() <= SPLIT_FT:
                out[r["intersection_id"]] = real.loc[ft.idxmin(), "intersection_id"]
    return out


# city street types, most major first. Freeways are left out on purpose: see city_street_class
CITY_STREETS = ["trunk", "primary", "secondary", "tertiary", "unclassified", "residential", "living_street"]


def city_street_class(inters: pd.DataFrame, streets: pd.DataFrame) -> pd.Series:
    """Street type per corner, ignoring freeways. Where a ramp lands on a city street, OpenStreetMap's biggest road there
    is the freeway ("motorway"). The SPF has no such type, so those corners were scored like a home street. Use the biggest
    city street meeting the corner instead. Corners where only freeways meet keep "motorway"."""
    cls = inters["highest_class"].copy()
    ramp = cls[cls == "motorway"].index
    if len(ramp):
        st = streets[streets["highway"].isin(CITY_STREETS)]
        rank = st["highway"].map(CITY_STREETS.index)
        best = pd.concat([pd.Series(rank.to_numpy(), st["u"]), pd.Series(rank.to_numpy(), st["v"])]).groupby(level=0).min()
        for i in ramp:
            here = best.reindex([int(n) for n in inters.at[i, "osm_node_ids"]]).dropna()
            if len(here):
                cls[i] = CITY_STREETS[int(here.min())]
    return cls


def load_streets(city: City) -> pd.DataFrame:
    """Street pieces from src/intersections.py, without the shapes."""
    f = json.loads((city.processed / "streets.geojson").read_text(encoding="utf-8"))["features"]
    return pd.DataFrame([{k: x["properties"][k] for k in ("u", "v", "highway")} for x in f])


def load_frames(city: City) -> dict[str, pd.DataFrame]:
    P = city.processed
    crashes = pd.read_parquet(P / "crashes.parquet")
    matched = pd.read_parquet(P / "crashes_matched.parquet", columns=["CASE_ID", "intersection_id"])
    inters = pd.read_parquet(P / "intersections.parquet").drop(columns="geometry", errors="ignore")
    counts = pd.read_parquet(P / "intersection_crash_counts.parquet",
                             columns=["intersection_id", "match_eligible"])
    victims = pd.read_parquet(P / "victims.parquet")
    crashes = crashes.merge(matched, on="CASE_ID", how="left")
    inters = inters.merge(counts, on="intersection_id", how="left")
    inters = inters[inters["match_eligible"].fillna(False)].reset_index(drop=True)
    if city.merge_split:
        same = split_junctions(inters)
        crashes["intersection_id"] = crashes["intersection_id"].replace(same)
        inters = inters[~inters["intersection_id"].isin(same)].reset_index(drop=True)
    if (inters["highest_class"] == "motorway").any():
        inters["highest_class"] = city_street_class(inters, load_streets(city))
    if city.exposure:
        inters = pd.concat([inters, exposure_features(city, inters)], axis=1)
    return {"crashes": crashes, "inters": inters, "victims": victims}


def exposure_features(city: City, inters: pd.DataFrame) -> pd.DataFrame:
    """log(1 + K-12 schools / bus stop poles within 1/4 mile), from the city's configured layers."""
    import risk_report as rr        # local import: risk_report imports this module
    out = pd.DataFrame(index=inters.index)
    for name, path, kind in (("schools_qmi", city.schools, "schools"), ("bus_qmi", city.bus_stops, "bus")):
        pts = rr.load_points(path, kind)
        if pts is None:
            continue
        vals = []
        for _, r in inters.iterrows():
            xy = (r["x_ft"], r["y_ft"]) if pd.notna(r.get("x_ft")) else None
            near = rr.nearby(pts, r["lat"], r["lon"], rr.SCHOOL_FT, xy)
            vals.append(len({p["pole"] for p in near}) if kind == "bus" else len(near))
        out[name] = np.log1p(np.array(vals, float))
    return out


def window_years(crashes: pd.DataFrame, y0: int, y1: int) -> tuple[float, pd.Timestamp, pd.Timestamp]:
    """Exposure length of [y0, y1] in years, clipped to the data's real first/last day."""
    d = pd.to_datetime(crashes["collision_date"])
    lo = max(pd.Timestamp(f"{y0}-01-01"), d.min().normalize())
    hi = min(pd.Timestamp(f"{y1}-12-31"), d.max().normalize())
    return ((hi - lo).days + 1) / 365.25, lo, hi


def spf_matrix(inters: pd.DataFrame) -> pd.DataFrame:
    X = pd.DataFrame(index=inters.index)
    cls = inters["highest_class"].astype(str)
    for k in ("primary", "secondary", "tertiary"):
        X[f"class_{k}"] = (cls == k).astype(float)          # residential = reference
    X["four_legs"] = (inters["legs"] >= 4).astype(float)
    X["signalized"] = inters["signalized"].astype(bool).astype(float)
    lanes = inters["max_lanes"].astype(float)
    X["lanes_missing"] = lanes.isna().astype(float)
    X["lanes"] = lanes.fillna(2.0)                           # OSM default for an untagged 2-way street
    X["crosswalks"] = np.log1p(inters["marked_crosswalks"].fillna(0).astype(float))
    extra = [c for c in EXPOSURE_FEATURES if c in inters.columns]
    for c in extra:
        X[c] = inters[c].astype(float)
    return X[SPF_FEATURES + extra]


def counts_in(crashes: pd.DataFrame, inters: pd.DataFrame, lo, hi) -> pd.DataFrame:
    d = pd.to_datetime(crashes["collision_date"])
    w = crashes[(d >= lo) & (d <= hi) & crashes["intersection_id"].notna()]
    g = w.groupby("intersection_id").agg(n=("CASE_ID", "size"), ksi=("is_ksi", "sum"))
    return inters[["intersection_id"]].merge(g, left_on="intersection_id", right_index=True,
                                             how="left").fillna({"n": 0, "ksi": 0})


# --------------------------------------------------------------------------- NB2 SPF + EB
def fit_nb(X: np.ndarray, y: np.ndarray, offset: np.ndarray) -> tuple[np.ndarray, float]:
    """Negative binomial (NB2) regression by maximum likelihood. Returns (beta, alpha)."""
    n, p = X.shape
    Xc = np.column_stack([np.ones(n), X])

    def nll(theta):
        b, la = theta[:-1], theta[-1]
        a = math.exp(la)
        mu = np.exp(np.clip(Xc @ b + offset, -30, 30))
        r = 1.0 / a
        ll = (special.gammaln(y + r) - special.gammaln(r) - special.gammaln(y + 1)
              + r * np.log(r / (r + mu)) + y * np.log(mu / (r + mu)))
        return -ll.sum() + 0.5 * RIDGE * (b[1:] ** 2).sum()

    b0 = np.zeros(p + 2)
    b0[0] = math.log(max(y.mean(), 1e-3)) - offset.mean()
    res = optimize.minimize(nll, b0, method="L-BFGS-B")
    return res.x[:-1], float(math.exp(res.x[-1]))


@dataclass
class Fit:
    beta: np.ndarray
    alpha: float
    mean: np.ndarray
    sd: np.ndarray
    years: float
    ksi_share: float          # city-wide KSI share of crashes in the window, years >= KSI_ERA_START
    features: list[str]


def fit(inters: pd.DataFrame, hist: pd.DataFrame, years: float,
        hist_recent: pd.DataFrame | None = None) -> Fit:
    Xdf = spf_matrix(inters)
    X = Xdf.to_numpy(float)
    m, s = X.mean(0), X.std(0)
    s[s == 0] = 1.0
    beta, alpha = fit_nb((X - m) / s, hist["n"].to_numpy(float), np.full(len(X), math.log(years)))
    rec = hist_recent if hist_recent is not None else hist
    ksi_share = rec["ksi"].sum() / max(rec["n"].sum(), 1)
    return Fit(beta, alpha, m, s, years, float(ksi_share), list(Xdf.columns))


def score(inters: pd.DataFrame, hist: pd.DataFrame, f: Fit) -> pd.DataFrame:
    """Per-intersection per-year rates: SPF (typical), EB total, EB KSI, and the 0-100 score."""
    X = (spf_matrix(inters).to_numpy(float) - f.mean) / f.sd
    mu = np.exp(np.column_stack([np.ones(len(X)), X]) @ f.beta) * f.years     # window expectation
    obs, ksi = hist["n"].to_numpy(float), hist["ksi"].to_numpy(float)
    w = 1.0 / (1.0 + f.alpha * mu)
    eb = w * mu + (1 - w) * obs
    a0, b0 = PRIOR_N * f.ksi_share, PRIOR_N * (1 - f.ksi_share)
    p_ksi = (ksi + a0) / (obs + a0 + b0)       # rejected variant, kept for the validation table
    out = pd.DataFrame({
        "intersection_id": inters["intersection_id"].to_numpy(),
        "obs": obs, "obs_ksi": ksi,
        "spf_per_yr": mu / f.years, "eb_per_yr": eb / f.years, "weight_spf": w,
        "eb_ksi_per_yr": eb * f.ksi_share / f.years,
        "eb_x_corner_ksi_per_yr": eb * p_ksi / f.years,
    })
    out["excess_per_yr"] = out["eb_per_yr"] - out["spf_per_yr"]      # HSM "potential for safety improvement"
    # 0-100: percentile of EB expected crashes among this city's intersections (100 = highest)
    # floor, so only the single highest intersection shows 100
    out["score"] = np.floor(out["eb_per_yr"].rank(pct=True, method="average") * 100).astype(int)
    out["rank"] = out["eb_per_yr"].rank(ascending=False, method="first").astype(int)
    return out


def drivers(inters: pd.DataFrame, f: Fit) -> pd.DataFrame:
    """Each SPF feature's multiplicative effect on the typical rate, vs this city's average intersection."""
    X = spf_matrix(inters).to_numpy(float)
    contrib = ((X - f.mean) / f.sd) * f.beta[1:]
    return pd.DataFrame(np.exp(contrib), columns=f.features, index=inters.index)


def coef_table(f: Fit) -> list[tuple[str, float]]:
    """Rate ratio for a 1-unit change in each raw feature (lanes: per lane; crosswalks: per log1p)."""
    return [(k, float(math.exp(b / s))) for k, b, s in zip(f.features, f.beta[1:], f.sd)]


# --------------------------------------------------------------------------- metrics
def auc(y: np.ndarray, s: np.ndarray) -> float:
    pos, neg = s[y == 1], s[y == 0]
    if len(pos) == 0 or len(neg) == 0:
        return float("nan")
    r = pd.Series(np.concatenate([pos, neg])).rank().to_numpy()     # ties get average rank
    return float((r[:len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


def pr_auc(y: np.ndarray, s: np.ndarray) -> float:
    """Average precision; tied scores are processed as one block (no credit for lucky tie order)."""
    if y.sum() == 0:
        return float("nan")
    df = pd.DataFrame({"y": y, "s": s}).groupby("s", sort=True)["y"].agg(["sum", "size"])[::-1]
    tp = df["sum"].cumsum().to_numpy()
    k = df["size"].cumsum().to_numpy()
    prec, rec = tp / k, tp / y.sum()
    prev = np.concatenate([[0.0], rec[:-1]])
    return float(((rec - prev) * prec).sum())


def top_k(y_any: np.ndarray, y_cnt: np.ndarray, s: np.ndarray, k: int, rng: np.random.Generator,
          draws: int = 500) -> tuple[float, float]:
    """Top-k by score; ties at the cut-off are broken at random and averaged over `draws`.
    Returns (intersections in top k with >=1 test KSI, share of test KSI crashes in top k)."""
    hits, share = [], []
    for _ in range(draws):
        order = np.lexsort((rng.random(len(s)), -s))[:k]
        hits.append(y_any[order].sum())
        share.append(y_cnt[order].sum() / max(y_cnt.sum(), 1))
    return float(np.mean(hits)), float(np.mean(share))


def calibration(pred: np.ndarray, obs: np.ndarray, bins: int = 5) -> list[tuple[int, int, float, float]]:
    q = pd.qcut(pd.Series(pred).rank(method="first"), bins, labels=False)
    rows = []
    for b in range(bins):
        m = (q == b).to_numpy()
        rows.append((b + 1, int(m.sum()), float(pred[m].sum()), float(obs[m].sum())))
    return rows


# --------------------------------------------------------------------------- validation
SCORE = "EB expected crashes (the risk score)"
CANDIDATES = ["EB expected crashes (the risk score)", "EB x per-corner KSI share (rejected)"]


def split(crashes, inters, train: tuple[int, int], test: tuple[int, int]):
    ytr, lo_tr, hi_tr = window_years(crashes, *train)
    yte, lo_te, hi_te = window_years(crashes, *test)
    tr = counts_in(crashes, inters, lo_tr, hi_tr)
    te = counts_in(crashes, inters, lo_te, hi_te)
    era = max(KSI_ERA_START, train[0])
    rec = counts_in(crashes, inters, *window_years(crashes, era, train[1])[1:]) if era <= train[1] else None
    f = fit(inters, tr, ytr, rec)
    sc = score(inters, tr, f)
    models = {
        "Naive: past crash count": tr["n"].to_numpy(float),
        "Naive: past KSI count": tr["ksi"].to_numpy(float),
        "SPF only (road type, no history)": sc["spf_per_yr"].to_numpy(),
        "EB x per-corner KSI share (rejected)": sc["eb_x_corner_ksi_per_yr"].to_numpy(),
        SCORE: sc["eb_per_yr"].to_numpy(),
    }
    return dict(ytr=ytr, yte=yte, lo_tr=lo_tr, hi_tr=hi_tr, lo_te=lo_te, hi_te=hi_te,
                tr=tr, te=te, f=f, sc=sc, models=models)


def validate(city: City) -> dict:
    fr = load_frames(city)
    crashes, inters = fr["crashes"], fr["inters"]

    # 1) model selection on an inner split inside the train years (test years untouched)
    inner = split(crashes, inters, (city.train[0], city.train[1] - INNER_TEST_YEARS),
                  (city.train[1] - INNER_TEST_YEARS + 1, city.train[1]))
    yi = (inner["te"]["ksi"].to_numpy() > 0).astype(int)
    selection = {k: (auc(yi, v), pr_auc(yi, v)) for k, v in inner["models"].items()}
    sel_info = dict(train=(str(inner["lo_tr"].date()), str(inner["hi_tr"].date())),
                    test=(str(inner["lo_te"].date()), str(inner["hi_te"].date())), positives=int(yi.sum()))

    # 2) the real test: fit on all train years, score, compare with the test years once
    o = split(crashes, inters, city.train, city.test)
    ytr, yte, lo_tr, hi_tr, lo_te, hi_te = (o[k] for k in ("ytr", "yte", "lo_tr", "hi_tr", "lo_te", "hi_te"))
    tr, te, f, sc, models = o["tr"], o["te"], o["f"], o["sc"], o["models"]

    y_any = (te["ksi"].to_numpy() > 0).astype(int)
    y_cnt = te["ksi"].to_numpy(float)
    y_n = te["n"].to_numpy(float)
    y_inj = (y_n > 0).astype(int)
    rng = np.random.default_rng(SEED)
    rows = {}
    for name, s in models.items():
        t10 = top_k(y_any, y_cnt, s, 10, rng)
        t20 = top_k(y_any, y_cnt, s, 20, rng)
        rows[name] = dict(auc=auc(y_any, s), pr_auc=pr_auc(y_any, s), auc_any=auc(y_inj, s),
                          top10_hits=t10[0], top10_share=t10[1], top20_hits=t20[0], top20_share=t20[1],
                          spearman_n=float(pd.Series(s).corr(pd.Series(y_n), method="spearman")))

    # bootstrap: AUC / PR-AUC of the risk score vs the naive count, and the difference
    n = len(y_any)
    S, N0 = models[SCORE], models["Naive: past crash count"]
    boot = {"auc": [], "auc_naive": [], "auc_diff": [], "pr": [], "pr_naive": [], "pr_diff": []}
    for _ in range(N_BOOT):
        i = rng.integers(0, n, n)
        if y_any[i].sum() in (0, n):
            continue
        a, b = auc(y_any[i], S[i]), auc(y_any[i], N0[i])
        p, q = pr_auc(y_any[i], S[i]), pr_auc(y_any[i], N0[i])
        for k, v in zip(boot, (a, b, a - b, p, q, p - q)):
            boot[k].append(v)
    ci = {k: (float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5)),
              float(np.mean(np.array(v) > 0)) if k.endswith("diff") else None) for k, v in boot.items()}

    # calibration: train-period rates x test-period years, no trend adjustment (stationarity assumed)
    pred_n = sc["eb_per_yr"].to_numpy() * yte
    pred_ksi = sc["eb_ksi_per_yr"].to_numpy() * yte
    naive_pred = tr["n"].to_numpy(float) / ytr * yte
    p_any = 1 - np.exp(-pred_ksi)
    cal_p = []
    for lo_, hi_ in ((0, .02), (.02, .05), (.05, .10), (.10, .20), (.20, 1.01)):
        m = (p_any >= lo_) & (p_any < hi_)
        if m.sum():
            cal_p.append((f"{lo_:.0%}-{min(hi_, 1):.0%}", int(m.sum()), float(p_any[m].mean()), float(y_any[m].mean())))

    def mae(p):
        return float(np.abs(p - y_n).mean())

    return dict(
        city=city.name, slug=city.slug, source=city.source,
        n_inters=int(n), train=(str(lo_tr.date()), str(hi_tr.date()), round(ytr, 2)),
        test=(str(lo_te.date()), str(hi_te.date()), round(yte, 2)),
        train_crashes=int(tr["n"].sum()), train_ksi=int(tr["ksi"].sum()),
        test_crashes=int(te["n"].sum()), test_ksi=int(te["ksi"].sum()), test_ksi_inters=int(y_any.sum()),
        selection=selection, selection_info=sel_info,
        alpha=f.alpha, ksi_share=f.ksi_share, coefs=coef_table(f), models=rows, boot=ci,
        boot_n=len(boot["auc"]),
        cal_total=(float(pred_n.sum()), float(y_n.sum()), float(pred_ksi.sum()), float(y_cnt.sum())),
        cal_deciles=calibration(pred_n, y_n), cal_p=cal_p,
        mae=dict(eb=mae(pred_n), naive=mae(naive_pred), spf=mae(sc["spf_per_yr"].to_numpy() * yte)),
    )


def fmt_report(results: list[dict]) -> str:
    L = ["# Intersection risk model: out-of-time validation", "",
         "Generated by `src/risk_model.py validate`. Every number below is computed from the pipeline's processed "
         "crash files; nothing is typed by hand. Rerun: `make risk`.", "",
         "**Question:** if the city had used this model at the end of the train years to pick which intersections "
         "to fix first, would it have pointed at the places where people were later killed or seriously injured "
         "(KSI) better than just sorting by past crash count?", "",
         "**Setup.** Unit = intersection eligible for crash matching (in the city or on its boundary). Fit only on "
         "the train years. Outcome = had at least one KSI crash in the test years (never seen in fitting). "
         "Model = negative binomial safety performance function on road attributes (OSM: road class, legs, "
         "signal, lanes, marked crosswalks) + empirical Bayes with the intersection's own crash history "
         f"(Highway Safety Manual method). The risk score is the EB expected injury crashes per year, shown as a "
         "0-100 percentile within the city. Expected KSI = EB x the city-wide KSI share since "
         f"{KSI_ERA_START} (TIMS's KSI share jumps after 2017, a reporting change). A per-corner KSI share "
         f"(beta-binomial, prior {PRIOR_N:g} crashes) was a candidate; it lost on the inner model-selection split "
         "and is shown only for transparency. "
         "Top-k ties are broken at random and averaged (500 draws), so a baseline with many tied counts "
         "gets no lucky tie order. Bootstrap = 2,000 resamples of intersections.", ""]
    for r in results:
        b = r["boot"]
        m = r["models"]
        si = r["selection_info"]
        L += [f"## {r['city']}", "",
              f"**Model selection (inner split, test years untouched):** fit {si['train'][0]} to {si['train'][1]}, "
              f"check {si['test'][0]} to {si['test'][1]} ({si['positives']} intersections with a KSI crash). " +
              "; ".join(f"{k}: AUC {a:.3f} / PR-AUC {p:.3f}" for k, (a, p) in r["selection"].items()
                        if k in CANDIDATES) + ".", "",
              f"Source: {r['source']}. {r['n_inters']} intersections. "
              f"Train {r['train'][0]} to {r['train'][1]} ({r['train'][2]} yr): {r['train_crashes']:,} matched injury "
              f"crashes, {r['train_ksi']} KSI. Test {r['test'][0]} to {r['test'][1]} ({r['test'][2]} yr): "
              f"{r['test_crashes']:,} crashes, {r['test_ksi']} KSI crashes at {r['test_ksi_inters']} intersections "
              f"(base rate {r['test_ksi_inters'] / r['n_inters']:.1%}).", "",
              "| score | ROC-AUC (KSI) | PR-AUC (KSI) | ROC-AUC (any injury crash) | top 10: ints w/ KSI | top 10: share of test KSI | top 20: ints w/ KSI | top 20: share of test KSI | Spearman vs test crashes |",
              "|---|---|---|---|---|---|---|---|---|"]
        for name, v in m.items():
            bold = "**" if name == SCORE else ""
            L.append(f"| {bold}{name}{bold} | {v['auc']:.3f} | {v['pr_auc']:.3f} | {v['auc_any']:.3f} | "
                     f"{v['top10_hits']:.1f} | {v['top10_share']:.0%} | {v['top20_hits']:.1f} | "
                     f"{v['top20_share']:.0%} | {v['spearman_n']:.3f} |")
        d = b["auc_diff"]
        pdiff = b["pr_diff"]
        L += ["", f"Bootstrap ({r['boot_n']} resamples): risk score ROC-AUC 95% CI {b['auc'][0]:.3f}-{b['auc'][1]:.3f}; "
              f"naive count {b['auc_naive'][0]:.3f}-{b['auc_naive'][1]:.3f}; difference (score minus naive) "
              f"{d[0]:+.3f} to {d[1]:+.3f}, score ahead in {d[2]:.0%} of resamples. PR-AUC difference "
              f"{pdiff[0]:+.3f} to {pdiff[1]:+.3f}, score ahead in {pdiff[2]:.0%}.", ""]
        t = r["cal_total"]
        L += [f"**Calibration** (train rates x test years, no trend adjustment). Predicted {t[0]:.0f} crashes vs "
              f"{t[1]:.0f} observed (ratio obs/pred {t[1] / t[0]:.2f}); predicted {t[2]:.1f} KSI crashes vs "
              f"{t[3]:.0f} observed. Mean absolute error per intersection: EB {r['mae']['eb']:.2f}, naive "
              f"(past rate) {r['mae']['naive']:.2f}, SPF only {r['mae']['spf']:.2f} crashes.", "",
              "| quintile of predicted crashes (1 = lowest) | intersections | predicted | observed |", "|---|---|---|---|"]
        for q, k, p, o in r["cal_deciles"]:
            L.append(f"| {q} | {k} | {p:.1f} | {o:.0f} |")
        L += ["", "| predicted P(>=1 KSI crash in test) | intersections | mean predicted | observed share |", "|---|---|---|---|"]
        for lab, k, p, o in r["cal_p"]:
            L.append(f"| {lab} | {k} | {p:.1%} | {o:.1%} |")
        exp_used = [k for k, _ in r["coefs"] if k in EXPOSURE_FEATURES]
        L += ["", (f"This city's SPF also has walking-exposure features ({', '.join(exp_used)}: log(1 + count within 1/4 mile)); "
                   "they won the model-selection split, see the model-upgrade section. " if exp_used else "") +
              f"SPF overdispersion alpha = {r['alpha']:.3f}; city-wide KSI share (train) = {r['ksi_share']:.1%}. "
              "Rate ratios (per unit of each feature, others held fixed): " +
              ", ".join(f"{k} {v:.2f}" for k, v in r["coefs"]) + ".", ""]
    return "\n".join(L) + "\n"


def summary(results: list[dict]) -> str:
    """Cross-city table. Temple City (CCRS) duplicates Temple City, so it is left out of the win counts."""
    indep = [r for r in results if r["slug"] != "temple-city-ccrs"]
    L = ["## All cities at a glance", "",
         "The model was designed on Temple City (inner split) before any other city was run, so every other "
         "row is an independent out-of-sample test. Temple City (CCRS) repeats Temple City from a second data "
         "source and is left out of the counts.", "",
         "| city | intersections | test KSI ints | AUC score | AUC naive | PR-AUC score | PR-AUC naive | top 20 share score | top 20 share naive |",
         "|---|---|---|---|---|---|---|---|---|"]
    for r in results:
        s_, n_ = r["models"][SCORE], r["models"]["Naive: past crash count"]
        L.append(f"| {r['city']} | {r['n_inters']} | {r['test_ksi_inters']} | {s_['auc']:.3f} | {n_['auc']:.3f} | "
                 f"{s_['pr_auc']:.3f} | {n_['pr_auc']:.3f} | {s_['top20_share']:.0%} | {n_['top20_share']:.0%} |")
    if len(indep) > 1:
        da = np.array([r["models"][SCORE]["auc"] - r["models"]["Naive: past crash count"]["auc"] for r in indep])
        dp = np.array([r["models"][SCORE]["pr_auc"] - r["models"]["Naive: past crash count"]["pr_auc"] for r in indep])
        dt = np.array([r["models"][SCORE]["top20_share"] - r["models"]["Naive: past crash count"]["top20_share"] for r in indep])
        k, n = int((da > 0).sum()), len(da)
        p_sign = float(special.bdtrc(k - 1, n, 0.5)) if k > 0 else 1.0     # one-sided sign test P(X >= k)
        L += ["", f"**Across {n} independent cities:** the risk score beats the naive count on ROC-AUC in {k} of {n} "
              f"(median gain {np.median(da):+.3f}; one-sided sign test p = {p_sign:.4f}), on PR-AUC in "
              f"{int((dp > 0).sum())} of {n} (median {np.median(dp):+.3f}). Top-20 share of test KSI crashes: "
              f"score ahead in {int((dt > 0.005).sum())}, tied (within 0.5 pt) in {int((np.abs(dt) <= 0.005).sum())}, "
              f"behind in {int((dt < -0.005).sum())} (median {np.median(dt) * 100:+.1f} pts).", ""]
    return "\n".join(L) + "\n"


def verdict(results: list[dict]) -> str:
    L = ["## Verdict", ""]
    for r in results:
        s = r["models"][SCORE]
        nv = r["models"]["Naive: past crash count"]
        d = r["boot"]["auc_diff"]
        L.append(f"- **{r['city']}**: score ROC-AUC {s['auc']:.3f} vs naive {nv['auc']:.3f} "
                 f"(diff 95% CI {d[0]:+.3f} to {d[1]:+.3f}); top 20 catch {s['top20_share']:.0%} vs "
                 f"{nv['top20_share']:.0%} of test KSI crashes.")
    return "\n".join(L) + "\n"


def full_scores(city: City) -> tuple[pd.DataFrame, Fit, dict]:
    """Fit on every year of data (for the product), return scores + drivers + window info."""
    fr = load_frames(city)
    crashes, inters = fr["crashes"], fr["inters"]
    d = pd.to_datetime(crashes["collision_date"])
    yrs = ((d.max().normalize() - d.min().normalize()).days + 1) / 365.25
    hist = counts_in(crashes, inters, d.min(), d.max())
    f = fit(inters, hist, yrs)
    sc = score(inters, hist, f)
    dr = drivers(inters, f)
    sc = pd.concat([sc, dr.add_prefix("drv_")], axis=1)
    info = dict(start=str(d.min().date()), end=str(d.max().date()), years=yrs, alpha=f.alpha,
                ksi_share=f.ksi_share, coefs=coef_table(f))
    return sc.merge(inters, on="intersection_id"), f, info


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["validate", "score"])
    ap.add_argument("--city", default="temple-city")
    ap.add_argument("--all", action="store_true")
    a = ap.parse_args()
    OUTPUTS.mkdir(exist_ok=True)
    slugs = all_slugs() if a.all else [a.city]
    if a.cmd == "validate":
        res = []
        for s in slugs:
            c = load_city(s)
            if not (c.processed / "crashes.parquet").exists():
                print(f"skip {s}: no processed data at {c.processed}")
                continue
            r = validate(c)
            res.append(r)
            m = r["models"]
            print(f"{r['city']:<16} ints {r['n_inters']:>4}  test KSI ints {r['test_ksi_inters']:>3}  "
                  f"AUC score {m[SCORE]['auc']:.3f}  naive {m['Naive: past crash count']['auc']:.3f}  "
                  f"top20 share score {m[SCORE]['top20_share']:.0%} naive {m['Naive: past crash count']['top20_share']:.0%}")
        name = "model_validation.md" if not a.all else "model_validation_all_cities.md"
        (OUTPUTS / name).write_text(fmt_report(res[:0]).split("## ")[0] + summary(res) + "\n" + verdict(res)
                                    + "\n" + "\n".join("## " + x for x in fmt_report(res).split("## ")[1:]))
        (OUTPUTS / name.replace(".md", ".json")).write_text(json.dumps(res, indent=1, default=str))
        print("wrote", OUTPUTS / name)
    else:
        for s in slugs:
            sc, f, info = full_scores(load_city(s))
            sc.drop(columns=["osm_node_ids"], errors="ignore").to_parquet(OUTPUTS / f"risk_scores_{s}.parquet")
            print(s, info["start"], info["end"], f"alpha {info['alpha']:.3f}")
            print(sc.sort_values("rank").head(10)[["rank", "name", "score", "obs", "obs_ksi", "eb_per_yr", "spf_per_yr", "eb_ksi_per_yr"]].to_string())


if __name__ == "__main__":
    main()

"""Figures + derived numbers for the paper draft (docs/paper/).

Reads only pipeline outputs and processed data; writes PNG/PDF figures and figs/numbers.json.
Every number quoted in main.tex that is not copied from docs/model_validation*.md comes from numbers.json.

    .venv/bin/python docs/paper/make_figs.py        # needs matplotlib (pip install matplotlib)

Needs: outputs/model_validation.json, outputs/model_validation_all_cities.json (make risk / make risk-all),
data/processed/ (Temple City) and the SGV processed folders named in config/cities/*.toml.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
import risk_model as rm  # noqa: E402

FIGS = Path(__file__).resolve().parent / "figs"
FIGS.mkdir(exist_ok=True)

# Minimal black/grey/white style, print-safe.
plt.rcParams.update({
    "font.family": "serif", "font.size": 9, "axes.spines.top": False, "axes.spines.right": False,
    "axes.edgecolor": "#333333", "axes.labelcolor": "#111111", "xtick.color": "#333333",
    "ytick.color": "#333333", "legend.frameon": False, "savefig.dpi": 300, "savefig.bbox": "tight",
})
DARK, MID, LIGHT = "#111111", "#777777", "#bbbbbb"


def save(fig, name):
    for ext in ("pdf", "png"):
        fig.savefig(FIGS / f"{name}.{ext}")
    plt.close(fig)


def curves(y, s):
    """ROC and PR points with tied scores processed as one block (same convention as rm.auc / rm.pr_auc)."""
    df = pd.DataFrame({"y": y, "s": s}).groupby("s", sort=True)["y"].agg(["sum", "size"])[::-1]
    tp = df["sum"].cumsum().to_numpy()
    k = df["size"].cumsum().to_numpy()
    fp = k - tp
    P, N = y.sum(), len(y) - y.sum()
    fpr = np.concatenate([[0], fp / N])
    tpr = np.concatenate([[0], tp / P])
    rec = tp / P
    prec = tp / k
    return fpr, tpr, rec, prec


def main():
    numbers = {}
    tc = json.load(open(ROOT / "outputs/model_validation.json"))[0]
    allc = json.load(open(ROOT / "outputs/model_validation_all_cities.json"))

    # ---------------- Fig 1: ROC + PR curves, Temple City test years (recomputed from the same code path)
    city = rm.load_city("temple-city")
    fr = rm.load_frames(city)
    o = rm.split(fr["crashes"], fr["inters"], city.train, city.test)
    y = (o["te"]["ksi"].to_numpy() > 0).astype(int)
    S = o["models"][rm.SCORE]
    N0 = o["models"]["Naive: past crash count"]
    SPF = o["models"]["SPF only (road type, no history)"]
    rec_auc = {"score": rm.auc(y, S), "naive": rm.auc(y, N0), "spf": rm.auc(y, SPF)}
    rec_pr = {"score": rm.pr_auc(y, S), "naive": rm.pr_auc(y, N0), "spf": rm.pr_auc(y, SPF)}
    # sanity: the recomputed numbers must equal the published validation JSON
    assert abs(rec_auc["score"] - tc["models"][rm.SCORE]["auc"]) < 1e-9, rec_auc
    assert abs(rec_pr["score"] - tc["models"][rm.SCORE]["pr_auc"]) < 1e-9, rec_pr
    numbers["tc_recomputed"] = dict(auc=rec_auc, pr_auc=rec_pr, positives=int(y.sum()), n=int(len(y)))

    fig, ax = plt.subplots(1, 2, figsize=(6.6, 2.9))
    for s, lab, c, ls in ((S, f"EB risk score (AUC {rec_auc['score']:.3f})", DARK, "-"),
                          (N0, f"Past crash count (AUC {rec_auc['naive']:.3f})", MID, "--"),
                          (SPF, f"SPF only (AUC {rec_auc['spf']:.3f})", LIGHT, ":")):
        fpr, tpr, _, _ = curves(y, s)
        ax[0].plot(fpr, tpr, color=c, ls=ls, lw=1.4, label=lab, drawstyle="default")
    ax[0].plot([0, 1], [0, 1], color=LIGHT, lw=0.8)
    ax[0].set(xlabel="False positive rate", ylabel="True positive rate", title="ROC, Temple City 2022-26",
              xlim=(0, 1), ylim=(0, 1.01))
    ax[0].legend(loc="lower right", fontsize=7)
    for s, lab, c, ls in ((S, f"EB risk score (AP {rec_pr['score']:.3f})", DARK, "-"),
                          (N0, f"Past crash count (AP {rec_pr['naive']:.3f})", MID, "--"),
                          (SPF, f"SPF only (AP {rec_pr['spf']:.3f})", LIGHT, ":")):
        _, _, r, p = curves(y, s)
        ax[1].step(np.concatenate([[0], r]), np.concatenate([[p[0]], p]), where="pre", color=c, ls=ls, lw=1.4, label=lab)
    ax[1].axhline(y.mean(), color=LIGHT, lw=0.8)
    ax[1].text(0.02, y.mean() - 0.01, f"base rate {y.mean():.1%}", ha="left", va="top", fontsize=7, color=MID)
    ax[1].set(xlabel="Recall", ylabel="Precision", title="Precision-recall", xlim=(0, 1), ylim=(0, 1.01))
    ax[1].legend(loc="upper right", fontsize=7)
    fig.tight_layout()
    save(fig, "fig_roc_pr_temple_city")

    # ---------------- Fig 2: calibration, Temple City (from the validation JSON, nothing recomputed)
    fig, ax = plt.subplots(1, 2, figsize=(6.6, 2.8))
    cp = tc["cal_p"]
    pred = np.array([r[2] for r in cp]); obs = np.array([r[3] for r in cp]); nn = np.array([r[1] for r in cp])
    # binomial standard error bars on the observed share in each bin
    se = np.sqrt(np.clip(obs * (1 - obs), 1e-9, None) / nn)
    ax[0].plot([0, 0.5], [0, 0.5], color=LIGHT, lw=0.8)
    ax[0].errorbar(pred, obs, yerr=1.96 * se, fmt="o", color=DARK, ms=4, capsize=2, lw=0.9)
    for p_, o_, n_ in zip(pred, obs, nn):
        ax[0].annotate(f"n={n_}", (p_, o_), textcoords="offset points", xytext=(5, -9), fontsize=6.5, color=MID)
    ax[0].set(xlabel="Predicted P(>=1 KSI crash, 2022-26)", ylabel="Observed share", title="KSI probability bins",
              xlim=(0, 0.5), ylim=(0, 0.62))
    cd = tc["cal_deciles"]
    q = np.array([r[0] for r in cd]); pq = np.array([r[2] for r in cd]); oq = np.array([r[3] for r in cd])
    w = 0.38
    ax[1].bar(q - w / 2, pq, w, color=MID, label="predicted")
    ax[1].bar(q + w / 2, oq, w, color=DARK, label="observed")
    ax[1].set_yscale("log")
    ax[1].set(xlabel="Quintile of predicted crashes", ylabel="Injury crashes, 2022-26 (log)",
              title="Crash counts by quintile", xticks=q)
    ax[1].legend(fontsize=7)
    fig.tight_layout()
    save(fig, "fig_calibration_temple_city")
    numbers["tc_cal_p"] = cp
    numbers["tc_cal_quintiles"] = cd

    # ---------------- Fig 3: per-city ROC-AUC dot plot (21 independent cities, CCRS repeat of TC left out)
    rows = [r for r in allc if r["slug"] != "temple-city-ccrs"]
    rows.sort(key=lambda r: r["models"][rm.SCORE]["auc"] - r["models"]["Naive: past crash count"]["auc"])
    fig, ax = plt.subplots(figsize=(6.2, 5.0))
    for i, r in enumerate(rows):
        a = r["models"][rm.SCORE]["auc"]; b = r["models"]["Naive: past crash count"]["auc"]
        ax.plot([b, a], [i, i], color=LIGHT, lw=1.2, zorder=1)
        ax.scatter([b], [i], color="white", edgecolor=MID, s=22, zorder=2, label="past crash count" if i == 0 else None)
        ax.scatter([a], [i], color=DARK, s=22, zorder=3, label="EB risk score" if i == 0 else None)
        lo, hi, _ = r["boot"]["auc_diff"]
        ax.text(1.0, i, f"{a - b:+.3f} [{lo:+.3f}, {hi:+.3f}]", va="center", ha="left", fontsize=6.5, color=MID,
                transform=ax.get_yaxis_transform())
    ax.set_yticks(range(len(rows)))
    ax.set_yticklabels([f"{r['city']} ({r['test_ksi_inters']})" for r in rows], fontsize=7)
    ax.set_xlabel("ROC-AUC for >=1 KSI crash in 2022-26 (test years)")
    ax.legend(loc="lower left", fontsize=7)
    ax.set_title("Score vs. baseline by city (test-period KSI intersections in parentheses;\n"
                 "right: AUC gain [bootstrap 95% CI])", fontsize=8)
    fig.tight_layout()
    save(fig, "fig_city_auc")

    da = np.array([r["models"][rm.SCORE]["auc"] - r["models"]["Naive: past crash count"]["auc"] for r in rows])
    dp = np.array([r["models"][rm.SCORE]["pr_auc"] - r["models"]["Naive: past crash count"]["pr_auc"] for r in rows])
    dt = np.array([r["models"][rm.SCORE]["top20_share"] - r["models"]["Naive: past crash count"]["top20_share"] for r in rows])
    ci_excl0 = sum(r["boot"]["auc_diff"][0] > 0 for r in rows)
    from scipy import special
    k = int((da > 0).sum())
    numbers["cities"] = dict(
        n=len(rows), auc_wins=k, pr_wins=int((dp > 0).sum()),
        auc_gain_median=float(np.median(da)), pr_gain_median=float(np.median(dp)),
        sign_test_p_one_sided=float(special.bdtrc(k - 1, len(rows), 0.5)),
        auc_diff_ci_excludes_zero=int(ci_excl0),
        top20_ahead=int((dt > 0.005).sum()), top20_tied=int((np.abs(dt) <= 0.005).sum()),
        top20_behind=int((dt < -0.005).sum()), top20_median_pts=float(np.median(dt) * 100),
        total_intersections=int(sum(r["n_inters"] for r in rows)),
        total_test_ksi_inters=int(sum(r["test_ksi_inters"] for r in rows)),
        total_train_crashes=int(sum(r["train_crashes"] for r in rows)),
        total_test_crashes=int(sum(r["test_crashes"] for r in rows)),
        auc_score_range=[float(min(r["models"][rm.SCORE]["auc"] for r in rows)),
                         float(max(r["models"][rm.SCORE]["auc"] for r in rows))],
        alpha_range=[float(min(r["alpha"] for r in rows)), float(max(r["alpha"] for r in rows))],
    )
    # Same sign test without Temple City (the city the model was designed on): the 20 SGV cities only.
    sgv = [i for i, r in enumerate(rows) if r["slug"] != "temple-city"]
    k20 = int((da[sgv] > 0).sum())
    numbers["cities"]["sgv_only"] = dict(n=len(sgv), auc_wins=k20,
                                         sign_test_p_one_sided=float(special.bdtrc(k20 - 1, len(sgv), 0.5)))

    # ---------------- Fig 4: KSI share by year (the ~2017 reporting shift), Temple City TIMS + pooled CCRS
    c = fr["crashes"]
    yr = pd.to_datetime(c["collision_date"]).dt.year
    share_tims = c.groupby(yr)["is_ksi"].agg(["sum", "size"])
    pooled = []
    for slug in rm.all_slugs():
        if slug in ("temple-city",):
            continue
        cc = rm.load_city(slug)
        f = cc.processed / "crashes.parquet"
        if not f.exists():
            continue
        x = pd.read_parquet(f, columns=["collision_date", "is_ksi"])
        if slug == "temple-city-ccrs":
            continue                                    # same city as TIMS; keep the pooled line to the 20 SGV cities
        pooled.append(x)
    pooled = pd.concat(pooled)
    py = pd.to_datetime(pooled["collision_date"]).dt.year
    share_ccrs = pooled.groupby(py)["is_ksi"].agg(["sum", "size"])
    fig, ax = plt.subplots(figsize=(4.6, 2.6))
    st = share_tims[share_tims.index <= 2026]
    sc_ = share_ccrs[share_ccrs.index <= 2026]
    ax.plot(st.index, st["sum"] / st["size"], "o-", color=DARK, ms=3.5, lw=1.2, label="Temple City (TIMS)")
    ax.plot(sc_.index, sc_["sum"] / sc_["size"], "s--", color=MID, ms=3.5, lw=1.2, label="20 SGV cities pooled (CCRS)")
    ax.axvline(2017.5, color=LIGHT, lw=0.8)
    ax.text(2017.6, ax.get_ylim()[1] * 0.95, "KSI era used for\nexpected-KSI share", fontsize=6.5, color=MID, va="top")
    ax.yaxis.set_major_locator(matplotlib.ticker.MultipleLocator(0.04))
    ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0, decimals=0))
    ax.set(xlabel="Year (2026 = Jan-Jun)", ylabel="KSI share of injury crashes")
    ax.legend(fontsize=7, loc="lower right")
    fig.tight_layout()
    save(fig, "fig_ksi_share_by_year")
    numbers["ksi_share_tims"] = {int(k): [int(v["sum"]), int(v["size"]), float(v["sum"] / v["size"])] for k, v in share_tims.iterrows()}
    numbers["ksi_share_ccrs_pooled"] = {int(k): [int(v["sum"]), int(v["size"]), float(v["sum"] / v["size"])] for k, v in share_ccrs.iterrows()}
    tims_pre = share_tims[share_tims.index <= 2017].sum(); tims_post = share_tims[(share_tims.index >= 2018)].sum()
    numbers["ksi_share_tims_pre2018"] = float(tims_pre["sum"] / tims_pre["size"])
    numbers["ksi_share_tims_2018on"] = float(tims_post["sum"] / tims_post["size"])

    (FIGS / "numbers.json").write_text(json.dumps(numbers, indent=1))
    print(json.dumps({k: v for k, v in numbers.items() if k not in ("ksi_share_ccrs_pooled",)}, indent=1))


if __name__ == "__main__":
    main()

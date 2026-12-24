# Model lab (branch `model-lab`)

Bake-off workspace for the Safer Temple City intersection risk model. Reads the same processed crash files
the live model reads.

| file | what |
|---|---|
| `README.md` | this file: the pre-registered rules (committed before any lab result existed) |
| `bakeoff.py` | classical model bake-off |
| `bakeoff_results.md` / `.json` | output (generated) |
| `figs/` | figures |

Run (own venv, the repo's `.venv` has no LightGBM):

```bash
python3.11 -m venv .venv && .venv/bin/pip install numpy pandas pyarrow scipy scikit-learn lightgbm matplotlib
.venv/bin/python lab/bakeoff.py
```

Crash data is gitignored. Temple City is read from `LAB_DATA_ROOT` (default `~/Projects/safer-temple-city`)
when this checkout has no `data/processed`; the 20 SGV cities from `~/Projects/safer-sgv-wt` (paths in
`config/cities/`).

---

## Pre-registered protocol (written before running)

**Baseline (B0).** The model on `main` today: NB2 safety performance function on OSM road attributes +
empirical Bayes (`src/risk_model.py`, imported, not copied). Score = EB expected injury crashes per year.
(The `safer-expand` branch adds school/bus exposure for Temple City only; that is not on `main` and is not
part of this bake-off.)

**Cities.** All 21 independent cities in `config/cities/` (Temple City + 20 SGV). `temple-city-ccrs` is a
duplicate data source for Temple City and is left out, same as the existing validation doc.

**Splits** (same as the live model).
- *Selection split:* fit on train start to 2018 (Temple City 2015-18, SGV 2016-18), score, compare with
  2019-21. All model choices are made here.
- *Test split:* fit on train start to 2021, compare with 2022 to mid-2026. Run **once**, only for the
  baseline and the 2 finalists. The script enforces this: test is computed only after finalists are picked
  from the selection numbers.

**Outcome.** Intersection had >= 1 KSI (killed or seriously injured) crash in the evaluation window; for
capture metrics, the number of KSI crashes.

**Candidates** (all hyperparameters fixed here, no tuning):

| id | model | fixed settings |
|---|---|---|
| B0 | current EB-NB (baseline) | as in `src/risk_model.py` |
| H1 | hierarchical NB: SPF coefficients partially pooled across all 21 cities (MAP with a Gaussian prior centered on the pooled coefficients), city-specific intercept + overdispersion, then EB | prior precision 20 on standardized coefficients (prior sd ~0.22). PyMC is not installed; this is the MAP version of the hierarchical model, not MCMC |
| S1 | corridor pooling (CAR-lite): SPF mean x shrunk observed/expected ratio of the *other* intersections on the same street names, then EB | ratio = (O + 10) / (E + 10), leave-one-out |
| S2 | neighbor pooling: same, using all other intersections within 1,000 ft | ratio = (O + 10) / (E + 10), leave-one-out |
| G1 | LightGBM Poisson, target = injury crashes next year | pooled over 21 cities; expanding-window rows inside the fit window (features from years before t, target = year t, log-exposure offset); features = SPF features + speed, street count, crossings, past crash / KSI / walk-bike rates per year, years of history, city mean past rate. 300 trees, lr 0.03, 15 leaves, min 50 rows/leaf, 0.8 row + feature subsampling, monotone + on past rates, seed 20261223 |
| G2 | LightGBM Poisson, target = KSI crashes next year | same as G1 |
| E1 | ensemble: mean of within-city percentile ranks of B0 and G1 | none |
| T1 | type-split EB: separate SPF+EB for walk/bike crashes and vehicle-only crashes, expected KSI = EB_walkbike x KSI share(walk/bike) + EB_vehicle x KSI share(vehicle) | KSI shares from the city's fit window |

**Metrics** (every city, both splits): ROC-AUC and PR-AUC for "had a KSI crash"; top-10 and top-20 KSI
capture (share of the window's KSI crashes at the model's top k intersections, ties broken at random and
averaged); calibration (predicted vs observed KSI total, Brier score on P(>= 1 KSI) for models that output a
rate; E1 is rank-only); bootstrap 95% CIs (Temple City: 2,000 resamples of intersections; pooled: 2,000
resamples of cities).

**Pooled top-20 capture** = (sum over 21 cities of KSI crashes in each city's top 20) / (sum of KSI crashes).
This is the headline because Temple City alone has 17 (selection) / 28 (test) KSI intersections, too few to
see a few-point top-20 difference.

**Selection rule (decided now).** A candidate *passes selection* if, on the selection split, all four hold vs B0:
1. pooled top-20 capture is higher;
2. cities where its top-20 share is better by > 0.5 pt >= cities where it is worse by > 0.5 pt;
3. median per-city PR-AUC difference >= 0;
4. median per-city ROC-AUC difference >= -0.005.

**Finalists** = the 2 candidates with the highest pooled top-20 capture on the selection split (ties: higher
median PR-AUC), whether or not they pass. Only B0 + the finalists are run on the test split.

**Switch rule.** Replace B0 only if a finalist passed selection AND on the test split:
(T1) pooled top-20 capture > B0, (T2) top-20 wins >= losses across cities, (T3) median PR-AUC difference >= 0,
(T4) median ROC-AUC difference >= -0.005.
If both finalists qualify, the one ranked higher **on selection** wins (test is not used to pick).
Otherwise: keep current. Temple City's own numbers are reported but not used to decide (too small).
If a challenger wins, it goes into `src/risk_model.py` behind a config flag, with the current model still
selectable, and the site's /risk/ pages are rebuilt.

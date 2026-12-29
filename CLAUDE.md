# Commands
- Install (Mac): `make setup`. PC has no `make`: `py -3.11 -m venv .venv && .venv/Scripts/python -m pip install -r requirements.txt pytest`
- Run a step: see the Makefile targets. On the PC run the script directly, e.g. `.venv/Scripts/python src/risk_model.py validate --city temple-city`
- Test everything: `.venv/Scripts/python -m pytest -q tests` (Mac: `.venv/bin/python`). ~5s, synthetic data, no `data/` needed
- Run one test: `... -m pytest -q tests/test_core.py::test_match_follows_the_documented_rules`
- The Stop hook (`.claude/hooks/check.py`) runs the tests when Claude finishes. Its settings are in `.claude/settings.local.json` (not committed): on a new machine run d-kit `install.py --project .`

# Decisions the code doesn't show
- Tests use synthetic frames on purpose: real crash records are row-level police data and stay out of git (`data/raw`, `data/processed` are ignored).
- Tests cover what feeds public numbers: crash -> intersection matching rules, per-intersection counts and the 2015-21 / 2022-26 split, the NB fit, AUC. A failing test there means a wrong number on the site or a flyer.

# Gotchas
- The Makefile hardcodes `.venv/bin/python` (Mac/Linux). It won't work on Windows as-is.
- `data/` is empty on a fresh clone. `make all` needs the TIMS exports first (see `data/README.md`).
- `scipy` was missing from requirements.txt until Dec 28 2026; `risk_model.py` needs it.

# Never
- Never commit anything under `data/raw`, `data/processed` or `private/`.
- Never show exact crash dates or police report numbers publicly (the map shows month + hour only).
- Never change a test's expected value to make it pass without showing why the old value was wrong.

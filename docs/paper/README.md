# Paper draft

`main.tex` → `main.pdf` (8 pages). Empirical Bayes intersection risk, out-of-time validation in 21 SGV cities.

```bash
.venv/bin/pip install matplotlib                 # not in requirements.txt
.venv/bin/python docs/paper/make_figs.py         # figs/*.pdf|png + figs/numbers.json
cd docs/paper && pdflatex main && pdflatex main
```

- Every number in `main.tex` has a `% src:` comment pointing at the repo file it came from
  (`docs/model_validation*.md`, `outputs/*.md`, `figs/numbers.json`). `make_figs.py` asserts its recomputed
  Temple City AUC / PR-AUC equal `outputs/model_validation.json`.
- `related_work.md`: verified references + gaps. `venues.md`: where to submit, with dates.

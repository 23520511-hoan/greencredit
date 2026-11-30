# Regenerate every table and figure from results/raw/ with one command:  make results
#   make raw       rebuild results/raw/*.csv from the run outputs in results/logs/<machine>/ (never edited by hand)
#   make results   tables (results/tables, CSV + LaTeX) and figures (results/figures, PDF + PNG) from results/raw/
#   make check     re-run one experiment and compare with results/raw (reproducibility spot check)
#   make check-code  confirm this checkout holds exactly the frozen experiment code (tag m2-freeze)
PY ?= python
R = results/raw

results: tables figures manifest

raw:
	$(PY) scripts/report/export_raw.py

tables:
	$(PY) scripts/report/aggregate.py runs $(R)/T1-01_runs.csv --baseline lr
	$(PY) scripts/report/aggregate.py runs $(R)/T1-02_runs.csv --baseline approve_all
	$(PY) scripts/report/aggregate.py runs $(R)/T2-01_runs.csv --baseline xgboost
	@if [ -f $(R)/T5-02_latency.csv ]; then $(PY) scripts/report/aggregate.py latency $(R)/T5-02_latency.csv; fi
	$(PY) scripts/report/make_tables.py

figures:
	$(PY) scripts/report/make_figures.py runs $(R)/T1-01_runs.csv --metric pr_auc --baseline lr
	$(PY) scripts/report/make_paper_figures.py

manifest:
	$(PY) scripts/report/make_manifest.py

check:
	$(PY) scripts/report/check_reproduce.py

.PHONY: results raw tables figures manifest check check-code

check-code:
	$(PY) scripts/report/check_code.py

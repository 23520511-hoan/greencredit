"""Shared helpers for the analyses added after the Week 5 review (final report, E1-E5).

The frozen Week 5 code (analysis/week5, scoring, contracts, ...) is imported, never changed. These scripts live
outside the frozen code directories, so the frozen code_sha256 (3c5b363d651e1bb6) still describes the Week 5 runs;
each result here records that hash and, in addition, `final_code_sha256` over analysis/final/*.py
(except make_report.py, which only formats results).
Results go to results/logs/<machine>/<E*>/<name>.json like every other run.
"""
import hashlib
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "week5"))
from runmeta import ROOT, RESULTS, save as _save  # noqa: E402
import exp_models as M  # noqa: E402

SPLITS = [42, 1, 2, 3, 4]          # 42 = the Week 5 split; four more for split-level uncertainty (E2)
TRAIN_SEED = 0                      # the Week 5 seed-0 model
EDGES = [0.10, 0.25, 0.40]         # Week 5 tier edges
P1 = {"A": (0.20, 0.06), "B": (0.35, 0.09), "C": (0.50, 0.12)}   # proposal table (Week 1)
P2 = {"A": (0.20, 0.07), "B": (0.50, 0.20), "C": (0.80, 0.20)}   # adjusted lending policy (Week 5, "recalibrated")


def final_code_sha256():
    h = hashlib.sha256()
    for f in sorted(HERE.glob("*.py")):        # experiment code only; the report script reads results, so it is left out
        if f.name == "make_report.py":
            continue
        h.update(f.name.encode() + b"\0" + f.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return h.hexdigest()[:16]


def save(scenario, name, result, config=None):
    return _save(scenario, name, result, {**(config or {}), "final_code_sha256": final_code_sha256()})


def preds_path(split):
    return RESULTS / "E0-fit" / f"preds_split{split}.csv"


def load_preds(split=42):
    """Validation and test PDs of LR and XGBoost for one split (written by fit.py), with loan amounts."""
    p = pd.read_csv(preds_path(split))
    return p[p["set"] == "val"].reset_index(drop=True), p[p["set"] == "test"].reset_index(drop=True)

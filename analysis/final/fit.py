"""E0-fit: LR and XGBoost fitted exactly as in Week 5 (analysis/week5/exp_models.py, training seed 0) on the Week 5
split (seed 42) and on four more splits (seeds 1-4); writes validation and test PDs for E1-E5.

Run (app environment, repository root):  GC_THREADS=2 python analysis/final/fit.py [--splits 42 1 2 3 4]
"""
import argparse
import time

import numpy as np
import pandas as pd
from sklearn.model_selection import RandomizedSearchCV, StratifiedKFold, train_test_split

from common import M, SPLITS, TRAIN_SEED, preds_path, save


def split(df, s):
    idx = np.arange(len(df))
    tr, tmp = train_test_split(idx, test_size=0.4, stratify=df[M.T], random_state=s)
    va, te = train_test_split(tmp, test_size=0.5, stratify=df.loc[tmp, M.T], random_state=s)
    return df.loc[tr], df.loc[va], df.loc[te]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--splits", type=int, nargs="+", default=SPLITS)
    args = ap.parse_args()
    df, *_ = M.load()
    out = {}
    for s in args.splits:
        t0 = time.time()
        tr, va, te = split(df, s)
        y_tr = tr[M.T].to_numpy()
        lr = M.lr_search(TRAIN_SEED).fit(tr[M.F], y_tr).best_estimator_
        cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=TRAIN_SEED)
        xs = RandomizedSearchCV(M.xgb_pipe(TRAIN_SEED), M.XGB_SPACE, n_iter=25, scoring="roc_auc", cv=cv,
                                random_state=TRAIN_SEED, n_jobs=1).fit(tr[M.F], y_tr)
        rows = []
        for name, part in (("val", va), ("test", te)):
            rows.append(pd.DataFrame({"split": s, "set": name, "row": part.index, "y": part[M.T].to_numpy(),
                                      "loan_amnt": part["loan_amnt"].to_numpy(),
                                      "person_age": part["person_age"].to_numpy(),
                                      "loan_intent": part["loan_intent"].to_numpy(),
                                      "pd_lr": lr.predict_proba(part[M.F])[:, 1],
                                      "pd_xgb": xs.best_estimator_.predict_proba(part[M.F])[:, 1]}))
        p = pd.concat(rows, ignore_index=True)
        path = preds_path(s)
        path.parent.mkdir(parents=True, exist_ok=True)
        p.to_csv(path, index=False, float_format="%.6f")
        out[str(s)] = {"xgb_best": {k.replace("clf__", ""): v for k, v in xs.best_params_.items()},
                       "xgb_cv_auc": round(xs.best_score_, 5), "seconds": round(time.time() - t0, 1),
                       "n_val": int((p["set"] == "val").sum()), "n_test": int((p["set"] == "test").sum())}
        print(f"split {s}: {out[str(s)]['seconds']} s, cv AUC {out[str(s)]['xgb_cv_auc']}", flush=True)
    save("E0-fit", "fit", out, {"splits": args.splits, "train_seed": TRAIN_SEED, "xgb_threads": M.THREADS})


if __name__ == "__main__":
    main()

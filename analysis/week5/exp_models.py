"""
Week 5 experiments T1-01, T1-02, T2-01, T7-02 (+ per-tier calibration requested in the Week 4 review).

For each training seed s in 0..4 (fixed split, seed 42, as Notebook 02):
  * tune logistic regression (grid, 4 x 5 folds) and XGBoost (random search, 25 x 5 folds) on train only;
    folds, search sampling and XGBoost use seed s
  * test ROC-AUC, PR-AUC, Brier, F1 at the max-F1 validation threshold; paired difference d_s (T1-01, H1)
  * tiers from the XGBoost PD (edges 10/25/40%): approval rate, approved default rate, Wilson CI (T1-02, H2)
  * per-tier calibration: mean PD vs observed default rate on validation and test (Wilson CI)
  * T2-01: the tuned XGBoost retrained with scale_pos_weight = neg/pos vs no weights
  * T7-02: subgroups by age group and loan intent (AUC, approval, approved default rate)

Run (app environment, repository root):  python analysis/week5/exp_models.py [--seeds 0 1 2 3 4]
"""
import argparse
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (average_precision_score, brier_score_loss, f1_score, precision_recall_curve,
                             precision_score, recall_score, roc_auc_score)
from sklearn.model_selection import GridSearchCV, RandomizedSearchCV, StratifiedKFold, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, OneHotEncoder, StandardScaler
from xgboost import XGBClassifier

sys.path.insert(0, str(Path(__file__).parent))
from runmeta import ROOT, RESULTS, save  # noqa: E402

import os  # noqa: E402
THREADS = int(os.environ.get("GC_THREADS", os.cpu_count() or 1))   # XGBoost threads (1 if another job runs)

T = "loan_status"
CAT = ["person_home_ownership", "loan_intent", "cb_person_default_on_file"]
NUM = ["person_income", "person_emp_length", "loan_amnt", "loan_percent_income", "cb_person_cred_hist_length"]
F = NUM + CAT
TIER_EDGES = [0, 0.10, 0.25, 0.40, 1.0001]
TIERS = ["A", "B", "C", "Rejected"]
XGB_SPACE = {
    "clf__n_estimators": [200, 300, 400, 600], "clf__max_depth": [3, 4, 5, 6, 8],
    "clf__learning_rate": [0.03, 0.05, 0.1, 0.15], "clf__subsample": [0.7, 0.85, 1.0],
    "clf__colsample_bytree": [0.6, 0.8, 1.0], "clf__min_child_weight": [1, 3, 5], "clf__reg_lambda": [0.5, 1.0, 3.0],
}


def load():
    df = pd.read_csv(ROOT / "data" / "credit_risk_dataset.csv").drop_duplicates()
    df = df[(df["person_age"] <= 100) & (df["person_emp_length"].isna() | (df["person_emp_length"] <= 60))]
    df = df.reset_index(drop=True)
    idx = np.arange(len(df))
    tr, tmp = train_test_split(idx, test_size=0.4, stratify=df[T], random_state=42)
    va, te = train_test_split(tmp, test_size=0.5, stratify=df.loc[tmp, T], random_state=42)
    return df, df.loc[tr], df.loc[va], df.loc[te]


def wilson(k, n, z=1.96):
    if n == 0:
        return [None, None]
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(float(c - h), 4), round(float(c + h), 4)]


def best_threshold(y, p):
    prec, rec, thr = precision_recall_curve(y, p)
    f1 = 2 * prec[:-1] * rec[:-1] / np.clip(prec[:-1] + rec[:-1], 1e-12, None)
    return float(thr[np.argmax(f1)])


def metrics(y_va, p_va, y_te, p_te):
    t = best_threshold(y_va, p_va)
    return {"threshold": round(t, 4), "roc_auc": round(roc_auc_score(y_te, p_te), 5),
            "pr_auc": round(average_precision_score(y_te, p_te), 5), "brier": round(brier_score_loss(y_te, p_te), 5),
            "f1": round(f1_score(y_te, (p_te >= t).astype(int)), 5),
            "recall": round(recall_score(y_te, (p_te >= t).astype(int)), 5),
            "precision": round(precision_score(y_te, (p_te >= t).astype(int)), 5),
            "mean_pd": round(float(p_te.mean()), 4)}


def tiers(p):
    return pd.cut(p, TIER_EDGES, labels=TIERS, right=False).astype(str)


def calibration(y, p):
    t = tiers(p)
    rows = []
    for name in TIERS:
        m = t == name
        n, k = int(m.sum()), int(y[m].sum())
        ci = wilson(k, n)
        rows.append({"tier": name, "n": n, "mean_pd": round(float(p[m].mean()), 4), "observed": round(k / n, 4),
                     "wilson95": ci, "mean_pd_inside_ci": bool(ci[0] <= p[m].mean() <= ci[1])})
    return rows


def policy(y, p):
    t = tiers(p)
    appr = t != "Rejected"
    k, n = int(y[appr].sum()), int(appr.sum())
    return {"approval_rate": round(n / len(y), 4), "approved": n, "approved_defaults": k,
            "approved_default_rate": round(k / n, 4), "approved_default_wilson95": wilson(k, n),
            "approve_all_default_rate": round(float(y.mean()), 4),
            "tier_share_of_approved": {x: round(float((t == x).sum() / n), 4) for x in TIERS[:3]}}


def subgroups(frame, y, p):
    t = tiers(p)
    out = {}
    age = pd.cut(frame["person_age"], [0, 24, 34, 200], labels=["< 25", "25-34", ">= 35"]).astype(str).to_numpy()
    for col, values in [("age_group", age), ("loan_intent", frame["loan_intent"].to_numpy())]:
        rows = []
        for g in sorted(set(values)):
            m = values == g
            a = m & (t != "Rejected")
            rows.append({"group": g, "n": int(m.sum()), "auc": round(roc_auc_score(y[m], p[m]), 4),
                         "approval_rate": round(float(a.sum() / m.sum()), 4),
                         "approved_default_rate": round(float(y[a].mean()), 4) if a.any() else None})
        out[col] = rows
    return out


def lr_search(seed):
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=seed)
    pre = ColumnTransformer([
        ("num", Pipeline([("imp", SimpleImputer(strategy="median")), ("log", FunctionTransformer(np.log1p)),
                          ("sc", StandardScaler())]), NUM),
        ("cat", OneHotEncoder(handle_unknown="ignore"), CAT)])
    return GridSearchCV(Pipeline([("pre", pre), ("clf", LogisticRegression(max_iter=3000))]),
                        {"clf__C": [0.01, 0.1, 1.0, 10.0]}, scoring="roc_auc", cv=cv, n_jobs=1)


def xgb_pipe(seed, **extra):
    pre = ColumnTransformer([("num", "passthrough", NUM), ("cat", OneHotEncoder(handle_unknown="ignore"), CAT)])
    return Pipeline([("pre", pre), ("clf", XGBClassifier(tree_method="hist", eval_metric="logloss",
                                                         random_state=seed, n_jobs=THREADS, **extra))])


def run_seed(seed, tr, va, te):
    y_tr, y_va, y_te = tr[T].to_numpy(), va[T].to_numpy(), te[T].to_numpy()
    t0 = time.time()
    lr = lr_search(seed).fit(tr[F], y_tr)
    t_lr = time.time() - t0
    t0 = time.time()
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=seed)
    xs = RandomizedSearchCV(xgb_pipe(seed), XGB_SPACE, n_iter=25, scoring="roc_auc", cv=cv, random_state=seed,
                            n_jobs=1).fit(tr[F], y_tr)
    t_xgb = time.time() - t0
    xgb = xs.best_estimator_
    p = {m: (est.predict_proba(va[F])[:, 1], est.predict_proba(te[F])[:, 1]) for m, est in
         [("lr", lr.best_estimator_), ("xgb", xgb)]}
    res = {"seed": seed,
           "lr": {"best_C": lr.best_params_["clf__C"], "cv_auc": round(lr.best_score_, 5), "tune_seconds": round(t_lr, 1),
                  **metrics(y_va, p["lr"][0], y_te, p["lr"][1])},
           "xgb": {"best_params": {k.replace("clf__", ""): v for k, v in xs.best_params_.items()},
                   "cv_auc": round(xs.best_score_, 5), "tune_seconds": round(t_xgb, 1),
                   **metrics(y_va, p["xgb"][0], y_te, p["xgb"][1])}}
    res["d_auc"] = round(res["xgb"]["roc_auc"] - res["lr"]["roc_auc"], 5)
    res["policy"] = policy(y_te, p["xgb"][1])
    res["policy_lr"] = policy(y_te, p["lr"][1])
    res["calibration_test"] = calibration(y_te, p["xgb"][1])
    res["calibration_validation"] = calibration(y_va, p["xgb"][0])
    res["subgroups"] = subgroups(te, y_te, p["xgb"][1])
    # T2-01: class weights with the tuned parameters
    best = {k.replace("clf__", ""): v for k, v in xs.best_params_.items()}
    spw = float((y_tr == 0).sum() / (y_tr == 1).sum())
    abl = {}
    for name, extra in [("no_weight", {}), ("scale_pos_weight", {"scale_pos_weight": spw})]:
        m = xgb_pipe(seed, **best, **extra).fit(tr[F], y_tr)
        q = m.predict_proba(te[F])[:, 1]
        abl[name] = {"roc_auc": round(roc_auc_score(y_te, q), 5), "brier": round(brier_score_loss(y_te, q), 5),
                     "mean_pd": round(float(q.mean()), 4), "observed": round(float(y_te.mean()), 4),
                     "approved_default_rate": policy(y_te, q)["approved_default_rate"],
                     "approval_rate": policy(y_te, q)["approval_rate"]}
    abl["scale_pos_weight_value"] = round(spw, 4)
    res["class_weight_ablation"] = abl
    pd.DataFrame({"row": te.index, "y": y_te, "pd_lr": p["lr"][1], "pd_xgb": p["xgb"][1]}).to_csv(
        RESULTS / "T1-01" / f"test_pd_seed{seed}.csv", index=False, float_format="%.6f")
    return res


def summarise(runs):
    d = np.array([r["d_auc"] for r in runs])
    n = len(d)
    tcrit = stats.t.ppf(0.975, n - 1)
    half = tcrit * d.std(ddof=1) / np.sqrt(n)
    tt = stats.ttest_1samp(d, 0.0)
    tt05 = stats.ttest_1samp(d, 0.05, alternative="greater")
    col = lambda f: np.array([f(r) for r in runs])  # noqa: E731

    def ms(a):
        return {"mean": round(float(a.mean()), 5), "sd": round(float(a.std(ddof=1)), 5),
                "min": round(float(a.min()), 5), "max": round(float(a.max()), 5)}
    return {
        "n_seeds": n,
        "lr_auc": ms(col(lambda r: r["lr"]["roc_auc"])), "xgb_auc": ms(col(lambda r: r["xgb"]["roc_auc"])),
        "lr_brier": ms(col(lambda r: r["lr"]["brier"])), "xgb_brier": ms(col(lambda r: r["xgb"]["brier"])),
        "lr_pr_auc": ms(col(lambda r: r["lr"]["pr_auc"])), "xgb_pr_auc": ms(col(lambda r: r["xgb"]["pr_auc"])),
        "lr_f1": ms(col(lambda r: r["lr"]["f1"])), "xgb_f1": ms(col(lambda r: r["xgb"]["f1"])),
        "d_auc": {**ms(d), "ci95_t": [round(float(d.mean() - half), 5), round(float(d.mean() + half), 5)],
                  "t_vs_0": round(float(tt.statistic), 2), "p_vs_0": float(tt.pvalue),
                  "t_vs_0.05_greater": round(float(tt05.statistic), 2), "p_vs_0.05_greater": float(tt05.pvalue)},
        "approved_default_rate": ms(col(lambda r: r["policy"]["approved_default_rate"])),
        "approval_rate": ms(col(lambda r: r["policy"]["approval_rate"])),
        "h2_holds_every_seed": bool(all(r["policy"]["approved_default_rate"] <= 0.12 and r["policy"]["approval_rate"] >= 0.75
                                        for r in runs)),
        "h1_holds": bool(d.mean() >= 0.05 and d.mean() - half > 0),
        "class_weight_brier_increase": ms(col(lambda r: r["class_weight_ablation"]["scale_pos_weight"]["brier"]
                                             - r["class_weight_ablation"]["no_weight"]["brier"])),
        "class_weight_auc_change": ms(col(lambda r: r["class_weight_ablation"]["scale_pos_weight"]["roc_auc"]
                                          - r["class_weight_ablation"]["no_weight"]["roc_auc"])),
        "class_weight_mean_pd": ms(col(lambda r: r["class_weight_ablation"]["scale_pos_weight"]["mean_pd"])),
        "tune_seconds_xgb": ms(col(lambda r: r["xgb"]["tune_seconds"])),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2, 3, 4])
    args = ap.parse_args()
    (RESULTS / "T1-01").mkdir(parents=True, exist_ok=True)
    df, tr, va, te = load()
    print(f"rows {len(df)} | train {len(tr)} val {len(va)} test {len(te)}")
    runs = []
    for s in args.seeds:
        t0 = time.time()
        r = run_seed(s, tr, va, te)
        runs.append(r)
        print(f"seed {s}: LR {r['lr']['roc_auc']:.4f}  XGB {r['xgb']['roc_auc']:.4f}  d {r['d_auc']:+.4f}  "
              f"approved default {r['policy']['approved_default_rate']:.3%}  approval {r['policy']['approval_rate']:.1%}"
              f"  ({time.time() - t0:.0f} s)", flush=True)
    out = {"summary": summarise(runs), "runs": runs}
    save("T1-01", "models_5seeds", out, {"seeds": args.seeds, "xgb_threads": THREADS, "split_seed": 42, "tier_edges": TIER_EDGES[1:4],
                                          "xgb_n_iter": 25, "cv_folds": 5, "lr_grid": [0.01, 0.1, 1.0, 10.0]})


if __name__ == "__main__":
    main()

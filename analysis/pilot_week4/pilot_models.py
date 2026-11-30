"""Week 4 pilot: variability of ROC-AUC across training seeds and across split seeds (fixed tuned hyper-parameters)."""
# Run from the repository root (app environment): python analysis/pilot_week4/<script>.py
import json, time, numpy as np, pandas as pd
from sklearn.model_selection import train_test_split
from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler, FunctionTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score, brier_score_loss
from xgboost import XGBClassifier

df = pd.read_csv("data/credit_risk_dataset.csv")
df = df.drop_duplicates()
df = df[(df["person_age"] <= 100) & (df["person_emp_length"].isna() | (df["person_emp_length"] <= 60))].reset_index(drop=True)
T = "loan_status"
CAT = ["person_home_ownership", "loan_intent", "cb_person_default_on_file"]
NUM = ["person_income", "person_emp_length", "loan_amnt", "loan_percent_income", "cb_person_cred_hist_length"]
F = NUM + CAT
print("rows", len(df), "default", round(df[T].mean() * 100, 2))
BEST = dict(subsample=1.0, reg_lambda=0.5, n_estimators=600, min_child_weight=3, max_depth=3, learning_rate=0.15, colsample_bytree=0.6)

def split(seed):
    idx = np.arange(len(df))
    tr, tmp = train_test_split(idx, test_size=0.4, stratify=df[T], random_state=seed)
    va, te = train_test_split(tmp, test_size=0.5, stratify=df.loc[tmp, T], random_state=seed)
    return df.loc[tr], df.loc[va], df.loc[te]

def lr_model():
    pre = ColumnTransformer([("num", Pipeline([("imp", SimpleImputer(strategy="median")), ("log", FunctionTransformer(np.log1p)), ("sc", StandardScaler())]), NUM),
                             ("cat", OneHotEncoder(handle_unknown="ignore"), CAT)])
    return Pipeline([("pre", pre), ("clf", LogisticRegression(C=0.1, max_iter=3000))])

def xgb_model(seed, **extra):
    pre = ColumnTransformer([("num", "passthrough", NUM), ("cat", OneHotEncoder(handle_unknown="ignore"), CAT)])
    return Pipeline([("pre", pre), ("clf", XGBClassifier(tree_method="hist", eval_metric="logloss", random_state=seed, n_jobs=2, **BEST, **extra))])

out = {}
t0 = time.time()
# (a) same split (seed 42), 5 training seeds
tr, va, te = split(42)
lr = lr_model().fit(tr[F], tr[T]); auc_lr = roc_auc_score(te[T], lr.predict_proba(te[F])[:, 1])
a = []
for s in range(5):
    t1 = time.time(); m = xgb_model(s).fit(tr[F], tr[T]); fit_s = time.time() - t1
    a.append(roc_auc_score(te[T], m.predict_proba(te[F])[:, 1]))
out["same_split"] = {"lr_auc": round(auc_lr, 4), "xgb_auc": [round(x, 4) for x in a], "xgb_sd": round(float(np.std(a, ddof=1)), 5),
                     "diff_sd": round(float(np.std(np.array(a) - auc_lr, ddof=1)), 5), "xgb_fit_seconds": round(fit_s, 1)}
# (b) 5 split seeds, paired difference
d, la, xa = [], [], []
for s in range(5):
    tr, va, te = split(s)
    l = roc_auc_score(te[T], lr_model().fit(tr[F], tr[T]).predict_proba(te[F])[:, 1])
    x = roc_auc_score(te[T], xgb_model(s).fit(tr[F], tr[T]).predict_proba(te[F])[:, 1])
    la.append(l); xa.append(x); d.append(x - l)
out["split_seeds"] = {"lr_auc": [round(v, 4) for v in la], "xgb_auc": [round(v, 4) for v in xa], "diff": [round(v, 4) for v in d],
                      "diff_mean": round(float(np.mean(d)), 4), "diff_sd": round(float(np.std(d, ddof=1)), 5)}
# (c) class-weight ablation on split 42 (proposal planned class weights)
tr, va, te = split(42)
neg, pos = (tr[T] == 0).sum(), (tr[T] == 1).sum()
for name, extra in [("no_weight", {}), ("scale_pos_weight", {"scale_pos_weight": neg / pos})]:
    m = xgb_model(0, **extra).fit(tr[F], tr[T]); p = m.predict_proba(te[F])[:, 1]
    out[f"ablation_{name}"] = {"auc": round(roc_auc_score(te[T], p), 4), "brier": round(brier_score_loss(te[T], p), 4),
                               "mean_pd": round(float(p.mean()), 4), "actual_rate": round(float(te[T].mean()), 4)}
out["total_seconds"] = round(time.time() - t0, 1)
json.dump(out, open("analysis/pilot_week4/pilot_models.json", "w"), indent=1); print(json.dumps(out, indent=1))

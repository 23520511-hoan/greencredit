import time, json, numpy as np, pandas as pd
# Run from the repository root (app environment): python analysis/pilot_week4/<script>.py
from sklearn.model_selection import train_test_split, StratifiedKFold, RandomizedSearchCV, GridSearchCV
from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler, FunctionTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from xgboost import XGBClassifier
df = pd.read_csv("data/credit_risk_dataset.csv").drop_duplicates()
df = df[(df["person_age"] <= 100) & (df["person_emp_length"].isna() | (df["person_emp_length"] <= 60))].reset_index(drop=True)
T = "loan_status"; CAT = ["person_home_ownership", "loan_intent", "cb_person_default_on_file"]
NUM = ["person_income", "person_emp_length", "loan_amnt", "loan_percent_income", "cb_person_cred_hist_length"]; F = NUM + CAT
idx = np.arange(len(df)); tr, tmp = train_test_split(idx, test_size=0.4, stratify=df[T], random_state=42); tr = df.loc[tr]
cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
pre = ColumnTransformer([("num", "passthrough", NUM), ("cat", OneHotEncoder(handle_unknown="ignore"), CAT)])
space = {"clf__n_estimators": [200, 300, 400, 600], "clf__max_depth": [3, 4, 5, 6, 8], "clf__learning_rate": [0.03, 0.05, 0.1, 0.15],
         "clf__subsample": [0.7, 0.85, 1.0], "clf__colsample_bytree": [0.6, 0.8, 1.0], "clf__min_child_weight": [1, 3, 5], "clf__reg_lambda": [0.5, 1.0, 3.0]}
t0 = time.time()
s = RandomizedSearchCV(Pipeline([("pre", pre), ("clf", XGBClassifier(tree_method="hist", eval_metric="logloss", random_state=42, n_jobs=2))]),
                       space, n_iter=25, scoring="roc_auc", cv=cv, random_state=42, n_jobs=1).fit(tr[F], tr[T])
tx = time.time() - t0
lpre = ColumnTransformer([("num", Pipeline([("imp", SimpleImputer(strategy="median")), ("log", FunctionTransformer(np.log1p)), ("sc", StandardScaler())]), NUM), ("cat", OneHotEncoder(handle_unknown="ignore"), CAT)])
t0 = time.time()
g = GridSearchCV(Pipeline([("pre", lpre), ("clf", LogisticRegression(max_iter=3000))]), {"clf__C": [0.01, 0.1, 1.0, 10.0]}, scoring="roc_auc", cv=cv, n_jobs=1).fit(tr[F], tr[T])
tl = time.time() - t0
o = {"xgb_search_seconds": round(tx, 1), "xgb_best": {k.replace("clf__", ""): v for k, v in s.best_params_.items()}, "xgb_cv_auc": round(s.best_score_, 4),
     "lr_search_seconds": round(tl, 1), "lr_best_C": g.best_params_["clf__C"], "lr_cv_auc": round(g.best_score_, 4)}
json.dump(o, open("analysis/pilot_week4/pilot_tuning_time.json", "w"), indent=1); print(o)

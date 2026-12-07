"""E1 (exploratory, after the Week 5 review): how discrimination and calibration carry through to lending decisions.

Six PD models on the Week 5 split (seed 42, training seed 0): LR and XGBoost as in Week 5, and each recalibrated
on the validation set by Platt scaling (logistic on logit PD) and by isotonic regression. Four layers on the test set:
  discrimination   ROC-AUC, PR-AUC
  calibration      Brier, log-loss, calibration intercept and slope (logistic regression of y on logit PD)
  decisions        Week 5 tier edges + adjusted policy P2: approval, approved default rate, the return the model
                   expects vs the realised return; and P3 (break-even rate + 2% margin from the model's own PDs):
                   realised margin vs the 2% it was priced for
  portfolio risk   one-factor model with the model's PD, rho = 0.10: P(R < 0), ES95, ES99
Run:  python analysis/final/e1_calibration.py
"""
import numpy as np
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, log_loss, roc_auc_score

import policy as P
from common import EDGES, P2, SPLITS, load_preds, save

RHO, MARGIN = 0.10, 0.02
EPS = 1e-6


def logit(p):
    p = np.clip(p, EPS, 1 - EPS)
    return np.log(p / (1 - p))


def platt(p_va, y_va, p_te):
    m = LogisticRegression(C=1e6, max_iter=1000).fit(logit(p_va)[:, None], y_va)
    return m.predict_proba(logit(p_te)[:, None])[:, 1]


def isotonic(p_va, y_va, p_te):
    return IsotonicRegression(out_of_bounds="clip", y_min=EPS, y_max=1 - EPS).fit(p_va, y_va).predict(p_te)


def cal_line(y, p):
    m = LogisticRegression(C=1e6, max_iter=1000).fit(logit(p)[:, None], y)
    return float(m.intercept_[0]), float(m.coef_[0, 0])


def main():
    va, te = load_preds(42)
    y_va, y, amt = va["y"].to_numpy(), te["y"].to_numpy(), te["loan_amnt"].to_numpy(float)
    models = {}
    for base in ("lr", "xgb"):
        pv, pt = va[f"pd_{base}"].to_numpy(), te[f"pd_{base}"].to_numpy()
        models[base] = pt
        models[f"{base}_platt"] = platt(pv, y_va, pt)
        models[f"{base}_isotonic"] = isotonic(pv, y_va, pt)
    rows = []
    for name, p in models.items():
        a, b = cal_line(y, p)
        c, r, appr = P.apply(p, EDGES, P2)
        p3 = P.formula_table(p, amt, EDGES, {k: v[0] for k, v in P2.items()}, m=MARGIN)
        c3, r3, appr3 = P.apply(p, EDGES, p3)
        risk = P.risk(amt, p, c, r, appr, RHO)
        rows.append({
            "model": name,
            "roc_auc": roc_auc_score(y, p), "pr_auc": average_precision_score(y, p),
            "brier": brier_score_loss(y, p), "log_loss": log_loss(y, np.clip(p, EPS, 1 - EPS)),
            "cal_intercept": a, "cal_slope": b, "mean_pd": float(p.mean()), "observed_rate": float(y.mean()),
            "p2_approval": float(appr.mean()), "p2_approved_default": float(y[appr].mean()),
            "p2_expected_return": P.expected(amt, p, c, r, appr), "p2_realised_return": P.realised(amt, y, c, r, appr),
            "p3_rates": {k: round(v[1], 4) for k, v in p3.items()},
            "p3_expected_return": P.expected(amt, p, c3, r3, appr3),
            "p3_realised_return": P.realised(amt, y, c3, r3, appr3),
            "p2_risk_rho010": risk,
        })
        print(f"{name:13s} AUC {rows[-1]['roc_auc']:.4f} Brier {rows[-1]['brier']:.4f} slope {b:.2f} "
              f"P2 exp {rows[-1]['p2_expected_return']:.4f} real {rows[-1]['p2_realised_return']:.4f} "
              f"P3 real {rows[-1]['p3_realised_return']:.4f} P(loss) {risk['p_loss']:.3f}")
    # reliability per tier (Week 5 edges) for the figure
    rel = []
    for name, p in models.items():
        t = P.tiers(p, EDGES)
        for k, tn in enumerate(["A", "B", "C", "Rejected"]):
            m = t == k
            if m.any():
                rel.append({"model": name, "tier": tn, "n": int(m.sum()), "mean_pd": float(p[m].mean()),
                            "observed": float(y[m].mean())})
    # the same decision-layer numbers on all five splits (is the calibration effect stable?)
    across = []
    for s in SPLITS:
        v, t = load_preds(s)
        ys, am = t["y"].to_numpy(), t["loan_amnt"].to_numpy(float)
        for base in ("lr", "xgb"):
            pv, pt = v[f"pd_{base}"].to_numpy(), t[f"pd_{base}"].to_numpy()
            for name, p in ((base, pt), (f"{base}_platt", platt(pv, v["y"].to_numpy(), pt)),
                            (f"{base}_isotonic", isotonic(pv, v["y"].to_numpy(), pt))):
                p3 = P.formula_table(p, am, EDGES, {k: q[0] for k, q in P2.items()}, m=MARGIN)
                c3, r3, a3 = P.apply(p, EDGES, p3)
                across.append({"split": s, "model": name, "roc_auc": roc_auc_score(ys, p), "brier": brier_score_loss(ys, p),
                               "cal_slope": cal_line(ys, p)[1],
                               "p3_realised_minus_margin": P.realised(am, ys, c3, r3, a3) - MARGIN})
    save("E1", "calibration_decisions", {"rows": rows, "reliability": rel, "across_splits": across},
         {"split": 42, "train_seed": 0, "rho": RHO, "p3_margin": MARGIN, "edges": EDGES, "policy": "P2"})


if __name__ == "__main__":
    main()

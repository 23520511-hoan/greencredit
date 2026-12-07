"""E6 (exploratory, after the Week 5 review): subgroup results read as a fairness analysis.

The model does not use age (person_age is kept only for this analysis) and the policy has one set of tier edges for
everyone. For each age group and loan purpose of the Week 5 test set (split 42, XGBoost training seed 0) we report
  * base rate and model calibration in the group (mean PD vs. observed default rate),
  * approval rate overall and among borrowers who repaid (equal-opportunity view: a creditworthy borrower should be
    approved equally often in every group),
  * default rate of the approved loans (the lender's risk per group),
  * mean collateral and mean rate a borrower of the group faces under P2 (Week 5 adjusted policy) and P4 (E3),
and two disparity summaries per grouping: the ratio of the lowest to the highest approval rate (the "four-fifths"
reference of US fair-lending practice is 0.8) and the largest gap in approval rate among repayers.
Run (after e3_policy.py):  python analysis/final/e6_fairness.py
"""
import json

import numpy as np
import pandas as pd

import policy as P
from common import EDGES, P2, RESULTS, load_preds, save


def age_group(a):
    return np.where(a < 25, "< 25", np.where(a < 35, "25-34", ">= 35"))


def main():
    _, te = load_preds(42)
    te = te.assign(age_group=age_group(te["person_age"].to_numpy()))
    pd_, amt, y = te["pd_xgb"].to_numpy(), te["loan_amnt"].to_numpy(float), te["y"].to_numpy()
    e3 = {r["policy"]: r for r in json.loads((RESULTS / "E3" / "policies.json").read_text())["result"]["rows"]}
    pols = {"P2": (EDGES, P2), "P4": (e3["P4"]["edges"], {k: tuple(v) for k, v in e3["P4"]["table"].items()})}
    applied = {k: P.apply(pd_, *v) for k, v in pols.items()}
    rows, summary = [], []
    for gtype in ("age_group", "loan_intent"):
        for g, idx in te.groupby(gtype).groups.items():
            i = np.asarray(idx)
            row = {"group_type": gtype, "group": g, "n": len(i), "base_rate": float(y[i].mean()),
                   "mean_pd": float(pd_[i].mean())}
            for name, (c, r, appr) in applied.items():
                a = appr[i]
                row[f"{name}_approval"] = float(a.mean())
                row[f"{name}_approval_repayers"] = float(a[y[i] == 0].mean())
                row[f"{name}_approved_default"] = float(y[i][a].mean())
                row[f"{name}_mean_collateral"] = float(c[i][a].mean())
                row[f"{name}_mean_rate"] = float(r[i][a].mean())
                row[f"{name}_realised_return"] = P.realised(amt[i], y[i], c[i], r[i], a)
            rows.append(row)
        g = pd.DataFrame([r for r in rows if r["group_type"] == gtype])
        for name in applied:
            summary.append({"group_type": gtype, "policy": name,
                            "approval_ratio_min_max": float(g[f"{name}_approval"].min() / g[f"{name}_approval"].max()),
                            "repayer_approval_gap": float(g[f"{name}_approval_repayers"].max()
                                                          - g[f"{name}_approval_repayers"].min()),
                            "approved_default_max": float(g[f"{name}_approved_default"].max())})
    for s in summary:
        print(s)
    save("E6", "fairness", {"rows": rows, "summary": summary}, {"split": 42, "model": "xgb seed 0",
                                                             "age_groups": ["< 25", "25-34", ">= 35"]})


if __name__ == "__main__":
    main()

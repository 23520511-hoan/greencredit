"""Week 4 pilot: Monte Carlo spread of the pool return, and a correlated-default (one-factor) variant."""
# Run from the repository root (app environment): python analysis/pilot_week4/<script>.py
import json, numpy as np, pandas as pd
from scipy.stats import norm
t = pd.read_csv("analysis/results/test_predictions.csv")
t = t[t["tier"] != "Rejected"].copy()
TABLES = {"proposal": {"A": (0.20, 0.06), "B": (0.35, 0.09), "C": (0.50, 0.12)},
          "recalibrated": {"A": (0.20, 0.07), "B": (0.50, 0.20), "C": (0.80, 0.20)}}
ADJ = {"Low": -0.01, "Medium": 0.0, "High": 0.01}
p_amt = t["loan_amnt"].to_numpy(float)
def terms(name):
    c = t["tier"].map(lambda x: TABLES[name][x][0]).to_numpy(); r = t["tier"].map(lambda x: TABLES[name][x][1]).to_numpy() + t["esg_group"].map(ADJ).to_numpy()
    return c, r
def ret(flags, c, r):
    return np.where(flags, -p_amt * (1 - c), p_amt * r).sum(axis=-1) / p_amt.sum()
out = {}
pd_ = t["pd"].to_numpy()
for name in TABLES:
    c, r = terms(name)
    out[name] = {"backtest_pct": round(ret(t["loan_status"].to_numpy().astype(bool), c, r) * 100, 2)}
    for k in (1.0, 1.5, 2.0):
        rng = np.random.default_rng(42)
        res = ret(rng.random((2000, len(t))) < np.minimum(1, k * pd_), c, r)
        sd = res.std(ddof=1)
        out[name][f"k={k}"] = {"mean_pct": round(res.mean() * 100, 2), "sd_pct": round(sd * 100, 3),
                               "ci95_halfwidth_pct": round(1.96 * sd / np.sqrt(2000) * 100, 4), "p_loss_pct": round((res < 0).mean() * 100, 1),
                               "p5_pct": round(np.percentile(res, 5) * 100, 2)}
    # one-factor Gaussian copula, k = 1.5, asset correlation rho
    for rho in (0.05, 0.10, 0.20):
        rng = np.random.default_rng(7)
        thr = norm.ppf(np.minimum(1 - 1e-12, 1.5 * pd_))
        z = rng.standard_normal((2000, 1)); e = rng.standard_normal((2000, len(t)))
        flags = np.sqrt(rho) * z + np.sqrt(1 - rho) * e < thr
        res = ret(flags, c, r)
        out[name][f"corr_k1.5_rho{rho}"] = {"mean_pct": round(res.mean() * 100, 2), "sd_pct": round(res.std(ddof=1) * 100, 3),
                                             "p_loss_pct": round((res < 0).mean() * 100, 1), "p5_pct": round(np.percentile(res, 5) * 100, 2)}
json.dump(out, open("analysis/pilot_week4/pilot_pool.json", "w"), indent=1); print(json.dumps(out, indent=1))

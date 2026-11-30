"""
Week 5 pool experiments on the 5,385 approved test loans of the deployed (seed 42) model.
  T1-03  recalibrated vs proposal tier table: back-test + Monte Carlo (2,000 runs) at k = 1.0, 1.5, 2.0   (H3)
  H3-B   model-independent check (Week 4 review): bootstrap of the actual test outcomes (B = 2,000), and a
         stressed bootstrap where each tier's observed default count is raised to 1.5x
  CAL    per-tier calibration of the deployed model: mean PD vs observed default rate (Wilson 95% CI)
  T2-02  sensitivity: k from 1.0 to 2.0 (break-even k*); ESG adjustment 0 / 2.5 / 5 / 100 bps, simulated or all-Low mix
  T7-01  correlated defaults, one-factor Gaussian model, rho = 0 / 0.05 / 0.10 / 0.20, k = 1.5, 5,000 runs   (H8)

Run (app environment, repository root):  python analysis/week5/exp_pool.py
"""
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import norm

sys.path.insert(0, str(Path(__file__).parent))
from runmeta import ROOT, save  # noqa: E402
from exp_models import wilson  # noqa: E402

TABLES = {
    "recalibrated": {"A": (0.20, 0.07), "B": (0.50, 0.20), "C": (0.80, 0.20)},   # deployed contract
    "proposal": {"A": (0.20, 0.06), "B": (0.35, 0.09), "C": (0.50, 0.12)},       # baseline (proposal, Week 1)
}
ESG_ADJ = {"Low": -1.0, "Medium": 0.0, "High": 1.0}   # multiplied by the adjustment size
SEED_MC, SEED_CORR, N_MC, N_CORR, B = 42, 7, 2000, 5000, 2000


def loans(table, esg_bps=100, force_low=False):
    t = pd.read_csv(ROOT / "analysis" / "results" / "test_predictions.csv")
    t = t[t["tier"] != "Rejected"].reset_index(drop=True)
    esg = pd.Series("Low", index=t.index) if force_low else t["esg_group"]
    t["coll"] = t["tier"].map({k: v[0] for k, v in TABLES[table].items()})
    t["rate_eff"] = t["tier"].map({k: v[1] for k, v in TABLES[table].items()}) + esg.map(ESG_ADJ) * esg_bps / 10_000
    return t


def pool_return(t, flags):
    p = t["loan_amnt"].to_numpy(float)
    gain = np.where(flags, -p * (1 - t["coll"].to_numpy()), p * t["rate_eff"].to_numpy())
    return gain.sum(axis=-1) / p.sum()


RUNS = {}   # per-run returns (%), saved for results/raw (key: "<table>|<setting>")


def keep(key, r):
    RUNS[key] = [round(float(x) * 100, 5) for x in r]
    return r


def describe(r):
    loss = float((r < 0).mean())
    return {"mean_pct": round(float(r.mean()) * 100, 3), "sd_pct": round(float(r.std(ddof=1)) * 100, 3),
            "ci95_pct": [round(float(np.percentile(r, 2.5)) * 100, 3), round(float(np.percentile(r, 97.5)) * 100, 3)],
            "p5_pct": round(float(np.percentile(r, 5)) * 100, 3), "p_loss_pct": round(loss * 100, 2),
            "p_loss_se_pct": round(float(np.sqrt(loss * (1 - loss) / len(r))) * 100, 2),
            "mean_se_pct": round(float(r.std(ddof=1) / np.sqrt(len(r))) * 100, 4), "n": int(len(r))}


def monte_carlo(t, k, n=N_MC, seed=SEED_MC):
    rng = np.random.default_rng(seed)
    flags = rng.random((n, len(t))) < np.minimum(1.0, k * t["pd"].to_numpy())
    return pool_return(t, flags)


def correlated(t, k, rho, n=N_CORR, seed=SEED_CORR, chunk=500):
    rng = np.random.default_rng(seed)
    thr = norm.ppf(np.clip(k * t["pd"].to_numpy(), 1e-12, 1 - 1e-12))
    out = []
    for i in range(0, n, chunk):
        m = min(chunk, n - i)
        z = np.sqrt(rho) * rng.standard_normal((m, 1)) + np.sqrt(1 - rho) * rng.standard_normal((m, len(t)))
        out.append(pool_return(t, z < thr))
    return np.concatenate(out)


def bootstrap(t, stress=1.0, b=B, seed=SEED_MC):
    """Resample the approved loans with their actual outcomes; with stress > 1, raise each tier's default
    count in the replicate to round(stress x observed) by turning randomly chosen repaid loans into defaults."""
    rng = np.random.default_rng(seed)
    y = t["loan_status"].to_numpy().astype(bool)
    tier = t["tier"].to_numpy()
    res = np.empty(b)
    for i in range(b):
        idx = rng.integers(0, len(t), len(t))
        f = y[idx].copy()
        if stress != 1.0:
            for name in ("A", "B", "C"):
                pos = np.flatnonzero(tier[idx] == name)
                d = int(f[pos].sum())
                extra = min(int(round(stress * d)) - d, len(pos) - d)
                if extra > 0:
                    good = pos[~f[pos]]
                    f[rng.choice(good, extra, replace=False)] = True
        res[i] = pool_return(t.iloc[idx], f)
    return res


def calibration(t_all):
    rows = []
    for name in ("A", "B", "C", "Rejected"):
        g = t_all[t_all["tier"] == name]
        n, k = len(g), int(g["loan_status"].sum())
        ci = wilson(k, n)
        rows.append({"tier": name, "n": n, "mean_pd": round(float(g["pd"].mean()), 4), "observed": round(k / n, 4),
                     "wilson95": ci, "mean_pd_inside_ci": bool(ci[0] <= g["pd"].mean() <= ci[1]),
                     "ratio_observed_to_pd": round(k / n / g["pd"].mean(), 3)})
    return rows


def break_even(ks, means):
    for (k0, m0), (k1, m1) in zip(zip(ks, means), zip(ks[1:], means[1:])):
        if m0 >= 0 > m1:
            return round(k0 + (k1 - k0) * m0 / (m0 - m1), 3)
    return None if means[-1] >= 0 else (round(ks[0], 3) if means[0] < 0 else None)


def main():
    t0 = time.time()
    out = {}
    t_all = pd.read_csv(ROOT / "analysis" / "results" / "test_predictions.csv")
    out["calibration_deployed_model"] = calibration(t_all)
    appr = t_all["tier"] != "Rejected"
    out["policy_deployed_model"] = {
        "approved": int(appr.sum()), "approval_rate": round(float(appr.mean()), 4),
        "approved_default_rate": round(float(t_all.loc[appr, "loan_status"].mean()), 4),
        "approved_default_wilson95": wilson(int(t_all.loc[appr, "loan_status"].sum()), int(appr.sum())),
        "approve_all_default_rate": round(float(t_all["loan_status"].mean()), 4)}

    # T1-03 and the bootstrap check of H3
    t13 = {}
    for name in TABLES:
        t = loans(name)
        row = {"backtest_actual_pct": round(float(pool_return(t, t["loan_status"].to_numpy().astype(bool))) * 100, 3)}
        for k in (1.0, 1.5, 2.0):
            row[f"mc_k{k}"] = describe(keep(f"{name}|mc_k{k}", monte_carlo(t, k)))
        row["bootstrap_actual"] = describe(keep(f"{name}|bootstrap_actual", bootstrap(t, 1.0)))
        row["bootstrap_stress1.5"] = describe(keep(f"{name}|bootstrap_stress1.5", bootstrap(t, 1.5)))
        t13[name] = row
        print(name, row["backtest_actual_pct"], row["mc_k1.5"]["mean_pct"], row["bootstrap_stress1.5"], flush=True)
    rc, pr = t13["recalibrated"], t13["proposal"]
    t13["h3"] = {
        "mc": {"recal_mean_ge_2": rc["mc_k1.5"]["mean_pct"] >= 2.0, "recal_ploss_le_5": rc["mc_k1.5"]["p_loss_pct"] <= 5.0,
               "proposal_mean_lt_0": pr["mc_k1.5"]["mean_pct"] < 0},
        "bootstrap_stress": {"recal_mean_ge_2": rc["bootstrap_stress1.5"]["mean_pct"] >= 2.0,
                             "recal_ploss_le_5": rc["bootstrap_stress1.5"]["p_loss_pct"] <= 5.0,
                             "proposal_mean_lt_0": pr["bootstrap_stress1.5"]["mean_pct"] < 0}}
    out["T1-03"] = t13

    # T2-02 sensitivity
    ks = [1.0 + 0.125 * i for i in range(9)]
    sens = {}
    for name in TABLES:
        t = loans(name)
        means = [describe(monte_carlo(t, k))["mean_pct"] for k in ks]
        esg = {}
        for bps in (0, 2.5, 5, 100):
            for low in (False, True):
                esg[f"{bps}bps_{'all_low' if low else 'simulated'}"] = describe(monte_carlo(loans(name, bps, low), 1.5))["mean_pct"]
        sens[name] = {"k": ks, "mean_pct": means, "break_even_k": break_even(ks, means), "esg_at_k1.5": esg}
    out["T2-02"] = sens

    # T7-01 correlated defaults
    corr = {}
    for name in TABLES:
        t = loans(name)
        corr[name] = {f"rho{rho}": describe(keep(f"{name}|rho{rho}", correlated(t, 1.5, rho)))
                      for rho in (0.0, 0.05, 0.10, 0.20)}
    corr["h8_holds"] = corr["recalibrated"]["rho0.1"]["p_loss_pct"] >= 15.0
    out["T7-01"] = corr
    out["seconds"] = round(time.time() - t0, 1)
    out["runs_pct"] = RUNS
    save("T1-03", "pool", out, {"n_mc": N_MC, "n_corr": N_CORR, "bootstrap_b": B, "seed_mc": SEED_MC,
                                "seed_corr": SEED_CORR, "tables": TABLES, "esg_adj_pp": ESG_ADJ})


if __name__ == "__main__":
    main()

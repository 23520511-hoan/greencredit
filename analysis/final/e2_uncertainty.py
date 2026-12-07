"""E2 (exploratory, after the Week 5 review): uncertainty of the XGBoost - LR difference beyond training seeds.

  * Week 5 split (seed 42, training seed 0): DeLong test for correlated ROC curves and a paired bootstrap of the test
    set (B = 2,000) for delta ROC-AUC, delta PR-AUC and delta Brier.
  * Five splits (seeds 42, 1, 2, 3, 4), training seed 0: delta per split, mean, SD and a t-based 95% CI.
Run:  python analysis/final/e2_uncertainty.py
"""
import numpy as np
from scipy import stats
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score

from common import SPLITS, load_preds, save

B, SEED = 2000, 42


def midrank(x):
    o = np.argsort(x)
    z = x[o]
    n = len(x)
    t = np.zeros(n)
    i = 0
    while i < n:
        j = i
        while j < n and z[j] == z[i]:
            j += 1
        t[i:j] = 0.5 * (i + j - 1) + 1
        i = j
    out = np.empty(n)
    out[o] = t
    return out


def delong(y, p1, p2):
    """Fast DeLong (Sun & Xu 2014) for two correlated AUCs: returns auc1, auc2, z, two-sided p, SE of the difference."""
    pos, neg = y == 1, y == 0
    m, n = pos.sum(), neg.sum()
    aucs, v10, v01 = [], [], []
    for p in (p1, p2):
        tx, ty, tz = midrank(p[pos]), midrank(p[neg]), midrank(np.concatenate([p[pos], p[neg]]))
        aucs.append(tz[:m].sum() / m / n - (m + 1) / 2 / n)
        v10.append((tz[:m] - tx) / n)
        v01.append(1 - (tz[m:] - ty) / m)
    s10, s01 = np.cov(np.vstack(v10)), np.cov(np.vstack(v01))
    s = s10 / m + s01 / n
    var = s[0, 0] + s[1, 1] - 2 * s[0, 1]
    zv = (aucs[1] - aucs[0]) / np.sqrt(var)
    return float(aucs[0]), float(aucs[1]), float(zv), float(2 * stats.norm.sf(abs(zv))), float(np.sqrt(var))


def main():
    _, te = load_preds(42)
    y, lr, xg = te["y"].to_numpy(), te["pd_lr"].to_numpy(), te["pd_xgb"].to_numpy()
    a1, a2, zv, pv, se = delong(y, lr, xg)
    rng = np.random.default_rng(SEED)
    d = {"roc_auc": [], "pr_auc": [], "brier": []}
    for _ in range(B):
        i = rng.integers(0, len(y), len(y))
        if y[i].min() == y[i].max():
            continue
        d["roc_auc"].append(roc_auc_score(y[i], xg[i]) - roc_auc_score(y[i], lr[i]))
        d["pr_auc"].append(average_precision_score(y[i], xg[i]) - average_precision_score(y[i], lr[i]))
        d["brier"].append(brier_score_loss(y[i], xg[i]) - brier_score_loss(y[i], lr[i]))
    boot = {k: {"mean": float(np.mean(v)), "ci95": [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))],
                "n": len(v)} for k, v in d.items()}
    per_split = []
    for s in SPLITS:
        _, t = load_preds(s)
        ys = t["y"].to_numpy()
        per_split.append({"split": s, "auc_lr": roc_auc_score(ys, t["pd_lr"]), "auc_xgb": roc_auc_score(ys, t["pd_xgb"]),
                          "d_auc": roc_auc_score(ys, t["pd_xgb"]) - roc_auc_score(ys, t["pd_lr"]),
                          "d_brier": brier_score_loss(ys, t["pd_xgb"]) - brier_score_loss(ys, t["pd_lr"])})
    da = np.array([r["d_auc"] for r in per_split])
    ax = np.array([r["auc_xgb"] for r in per_split])
    h = stats.t.ppf(0.975, len(da) - 1) * da.std(ddof=1) / np.sqrt(len(da))
    splits = {"n": len(da), "d_auc_mean": float(da.mean()), "d_auc_sd": float(da.std(ddof=1)),
              "d_auc_ci95": [float(da.mean() - h), float(da.mean() + h)], "auc_xgb_sd": float(ax.std(ddof=1)),
              "rows": per_split}
    res = {"delong": {"auc_lr": a1, "auc_xgb": a2, "d_auc": a2 - a1, "se": se, "z": zv, "p": pv,
                      "ci95": [a2 - a1 - 1.96 * se, a2 - a1 + 1.96 * se]},
           "paired_bootstrap": boot, "splits": splits}
    print(f"DeLong d {a2 - a1:.4f} SE {se:.4f} p {pv:.2e}; bootstrap {boot['roc_auc']['ci95']}; "
          f"splits mean {splits['d_auc_mean']:.4f} SD {splits['d_auc_sd']:.4f} CI {splits['d_auc_ci95']}")
    save("E2", "uncertainty", res, {"splits": SPLITS, "train_seed": 0, "bootstrap": B, "seed": SEED})


if __name__ == "__main__":
    main()

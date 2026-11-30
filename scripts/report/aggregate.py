"""Turn raw result files into paper-ready tables (CSV + LaTeX).

Raw files are never edited by hand. Every table in the slides and in the paper
must be produced by this script (or your own script) from results/raw/.

Sub-commands
------------
runs     ML / simulation runs in long format (one row = one run x one metric)
         columns: scenario_id, method, config_id, seed, fold, metric, value, ...
         -> mean, SD, n, 95% CI per method; paired difference vs the baseline
            with 95% CI, paired t-test, Wilcoxon, Holm-adjusted p.
gas      gas measurements, one row per call
         columns: scenario_id, contract, function, input_size, state, gas_used, ...
latency  Sepolia latency, one row per transaction
         columns: scenario_id, function, window, tx_hash, latency_s, ...

Examples
--------
python scripts/aggregate.py runs    results/raw/T1-01_runs.csv --baseline baseline
python scripts/aggregate.py runs    results/raw/T1-01_runs.csv --baseline baseline --nb-ratio 0.25
python scripts/aggregate.py gas     results/raw/T5-01_gas.csv --gas-price-gwei 20
python scripts/aggregate.py latency results/raw/T5-02_latency.csv
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

TABLE_DIR = Path(__file__).resolve().parents[2] / "results" / "tables"


def ci95(x):
    """Mean and 95% t confidence interval of a 1-D sample."""
    x = np.asarray(x, dtype=float)
    n, m = len(x), x.mean()
    if n < 2:
        return m, np.nan, np.nan
    h = stats.t.ppf(0.975, n - 1) * x.std(ddof=1) / np.sqrt(n)
    return m, m - h, m + h


def holm(pvals):
    """Holm-Bonferroni adjusted p-values (same order as input)."""
    p = np.asarray(pvals, dtype=float)
    order = np.argsort(p)
    adj = np.empty_like(p)
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, (len(p) - rank) * p[i])
        adj[i] = min(1.0, running)
    return adj


def write(df, stem, caption):
    TABLE_DIR.mkdir(parents=True, exist_ok=True)
    csv, tex = TABLE_DIR / f"{stem}.csv", TABLE_DIR / f"{stem}.tex"
    df.to_csv(csv, index=False)
    with open(tex, "w", encoding="utf-8") as f:
        f.write(df.to_latex(index=False, float_format="%.4g", caption=caption,
                            label=f"tab:{stem}", na_rep="--"))
    print(f"wrote {csv.name} and {tex.name}")


def cmd_runs(a):
    df = pd.read_csv(a.file)
    sid = a.stem or df["scenario_id"].iloc[0]
    key = [c for c in ("seed", "fold") if c in df.columns]
    # 1) summary per method x metric
    rows = []
    for (meth, met), g in df.groupby(["method", "metric"], sort=False):
        m, lo, hi = ci95(g["value"])
        rows.append(dict(method=meth, metric=met, n=len(g), mean=m,
                         sd=g["value"].std(ddof=1), ci95_low=lo, ci95_high=hi,
                         min=g["value"].min(), max=g["value"].max()))
    write(pd.DataFrame(rows), f"Tab_{sid}_summary",
          f"{sid}: mean, SD and 95\\% CI over runs")
    # 2) paired differences vs baseline (same seed / fold)
    base = df[df["method"] == a.baseline]
    if base.empty:
        print(f"no rows for baseline '{a.baseline}', skipping paired table")
        return
    rows = []
    for (meth, met), g in df[df["method"] != a.baseline].groupby(["method", "metric"], sort=False):
        b = base[base["metric"] == met]
        j = g.merge(b, on=key, suffixes=("", "_b"))
        d = (j["value"] - j["value_b"]).to_numpy()
        n = len(d)
        if n < 2:
            continue
        sd = d.std(ddof=1)
        # Nadeau-Bengio corrected variance for repeated CV (ratio = n_test / n_train)
        var_factor = (1.0 / n + a.nb_ratio) if a.nb_ratio else 1.0 / n
        se = sd * np.sqrt(var_factor)
        tq = stats.t.ppf(0.975, n - 1)
        t_stat = d.mean() / se if se > 0 else np.inf
        p_t = 2 * stats.t.sf(abs(t_stat), n - 1)
        try:
            p_w = stats.wilcoxon(d).pvalue
        except ValueError:
            p_w = np.nan
        rows.append(dict(method=meth, baseline=a.baseline, metric=met, n_pairs=n,
                         mean_diff=d.mean(), sd_diff=sd,
                         ci95_low=d.mean() - tq * se, ci95_high=d.mean() + tq * se,
                         p_ttest=p_t, p_wilcoxon=p_w,
                         wins=int((d > 0).sum()), losses=int((d < 0).sum())))
    out = pd.DataFrame(rows)
    if not out.empty:
        out["p_holm"] = holm(out["p_ttest"])
        out["ci_excludes_0"] = (out["ci95_low"] > 0) | (out["ci95_high"] < 0)
    write(out, f"Tab_{sid}_paired_vs_{a.baseline}",
          f"{sid}: paired difference vs {a.baseline} (95\\% CI, Holm-adjusted p)")


def cmd_gas(a):
    df = pd.read_csv(a.file)
    sid = a.stem or df["scenario_id"].iloc[0]
    by = [c for c in ("contract", "function", "input_size", "state") if c in df.columns]
    g = df.groupby(by, sort=False)["gas_used"]
    out = g.agg(n="count", mean="mean", min="min", max="max").reset_index()
    if "estimated_gas" in df.columns:
        est = df.groupby(by, sort=False)["estimated_gas"].first().reset_index()
        out = out.merge(est, on=by)
        out["diff_vs_estimate_pct"] = 100 * (out["mean"] / out["estimated_gas"] - 1)
    if "input_size" in out.columns:
        out["gas_per_item"] = out["mean"] / out["input_size"].clip(lower=1)
    out[f"cost_eth_at_{a.gas_price_gwei:g}gwei"] = out["mean"] * a.gas_price_gwei * 1e-9
    write(out, f"Tab_{sid}_gas",
          f"{sid}: gas per call (cost at {a.gas_price_gwei:g} gwei)")


def cmd_latency(a):
    df = pd.read_csv(a.file)
    sid = a.stem or df["scenario_id"].iloc[0]
    by = [c for c in ("function", "window") if c in df.columns]
    rows = []
    for k, g in df.groupby(by, sort=False):
        x = g["latency_s"]
        k = k if isinstance(k, tuple) else (k,)
        rows.append(dict(zip(by, k), n=len(x), median=x.median(),
                         p95=x.quantile(0.95), max=x.max(), mean=x.mean()))
    out = pd.DataFrame(rows)
    write(out, f"Tab_{sid}_latency",
          f"{sid}: confirmation latency on Sepolia in seconds (median, p95, max)")
    if (out["n"] < 100).any():
        print("note: p95 from fewer than 100 transactions is indicative only")


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("runs"); r.add_argument("file"); r.add_argument("--baseline", required=True)
    r.add_argument("--nb-ratio", type=float, default=0.0,
                   help="n_test/n_train for the Nadeau-Bengio correction (k-fold CV); 0 = off")
    g = sub.add_parser("gas"); g.add_argument("file"); g.add_argument("--gas-price-gwei", type=float, default=20)
    lt = sub.add_parser("latency"); lt.add_argument("file")
    for s in (r, g, lt):
        s.add_argument("--stem", help="scenario id used in output names (default: from file)")
    a = p.parse_args()
    {"runs": cmd_runs, "gas": cmd_gas, "latency": cmd_latency}[a.cmd](a)


if __name__ == "__main__":
    main()

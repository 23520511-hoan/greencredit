"""Example figure builders. Copy the one you need and adapt it.

Every figure is generated from results/raw/ or results/tables/ by a script,
never drawn or edited by hand, so it can be regenerated for the paper.

python scripts/make_figures.py runs    results/raw/T1-01_runs.csv --metric pr_auc --baseline baseline
python scripts/make_figures.py gas     results/raw/T5-01_gas.csv
python scripts/make_figures.py latency results/raw/T5-02_latency.csv
"""
import argparse

import numpy as np
import pandas as pd
from scipy import stats

from paper_style import COLORS, GREY, LINES, MARKERS, save, setup


def fig_runs(a):
    """Per-run dots + mean and 95% CI: shows the spread, not only the mean."""
    df = pd.read_csv(a.file)
    df = df[df["metric"] == a.metric]
    sid = df["scenario_id"].iloc[0]
    methods = list(dict.fromkeys(df["method"]))  # keep file order = fixed colour order
    if a.baseline in methods:
        methods.remove(a.baseline)
        methods.insert(0, a.baseline)
    fig, ax = setup("single")
    rng = np.random.default_rng(0)
    for i, m in enumerate(methods):
        v = df.loc[df["method"] == m, "value"].to_numpy()
        ax.scatter(i + rng.uniform(-0.12, 0.12, len(v)), v, s=10, alpha=0.55,
                   color=COLORS[i % 6], marker=MARKERS[i % 6], linewidths=0)
        h = stats.t.ppf(0.975, len(v) - 1) * v.std(ddof=1) / np.sqrt(len(v))
        ax.errorbar(i + 0.28, v.mean(), yerr=h, fmt=MARKERS[i % 6], color=COLORS[i % 6],
                    capsize=2, markersize=5)
    ax.set_xticks(range(len(methods)), methods)
    ax.set_ylabel(a.metric.replace("_", "-").upper())
    ax.set_xlim(-0.5, len(methods) - 0.3)
    ax.text(0.99, 0.02, f"dots: runs (n={len(v)}); bar: mean ± 95% CI",
            transform=ax.transAxes, ha="right", va="bottom", fontsize=6, color=GREY)
    save(fig, f"Fig_{sid}_{a.metric}_by_method")


def fig_gas(a):
    """Gas per item vs input size, log-log: shows how each design scales."""
    df = pd.read_csv(a.file)
    sid = df["scenario_id"].iloc[0]
    g = df.groupby(["function", "input_size"], sort=False)["gas_used"].mean().reset_index()
    g["per_item"] = g["gas_used"] / g["input_size"].clip(lower=1)
    fig, ax = setup("single")
    for i, (fn, d) in enumerate(g.groupby("function", sort=False)):
        ax.plot(d["input_size"], d["per_item"], color=COLORS[i % 6], marker=MARKERS[i % 6],
                linestyle=LINES[i % 6], label=fn)
    ax.set_xscale("log"); ax.set_yscale("log")
    ax.set_xlabel("Input size (records per call)")
    ax.set_ylabel("Gas per record")
    ax.legend()
    save(fig, f"Fig_{sid}_gas_per_record")


def fig_latency(a):
    """ECDF of confirmation latency per function: median and tail in one view."""
    df = pd.read_csv(a.file)
    sid = df["scenario_id"].iloc[0]
    fig, ax = setup("single")
    for i, (fn, d) in enumerate(df.groupby("function", sort=False)):
        x = np.sort(d["latency_s"].to_numpy())
        y = np.arange(1, len(x) + 1) / len(x)
        ax.step(x, y, where="post", color=COLORS[i % 6], linestyle=LINES[i % 6],
                label=f"{fn} (n={len(x)})")
    ax.axhline(0.95, color=GREY, linewidth=0.6, linestyle=":")
    ax.text(ax.get_xlim()[1], 0.95, " p95", va="center", fontsize=6, color=GREY)
    ax.set_xlabel("Confirmation latency on Sepolia (s)")
    ax.set_ylabel("Fraction of transactions")
    ax.legend(loc="lower right")
    save(fig, f"Fig_{sid}_latency_ecdf")


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("runs"); r.add_argument("file"); r.add_argument("--metric", required=True)
    r.add_argument("--baseline", default="baseline")
    g = sub.add_parser("gas"); g.add_argument("file")
    lt = sub.add_parser("latency"); lt.add_argument("file")
    a = p.parse_args()
    {"runs": fig_runs, "gas": fig_gas, "latency": fig_latency}[a.cmd](a)


if __name__ == "__main__":
    main()

"""
Build every figure of the report and the slides from results/raw/ with one style (scripts/report/paper_style.py):
vector PDF for the paper and PNG 300 dpi for the slides, Okabe-Ito colours plus a marker / hatch per method,
no titles inside figures. A method keeps its colour in every figure: baseline = colour 0, ours = colour 1.

Run from the repository root:  python scripts/report/make_paper_figures.py      (part of `make results`)
"""
import sys
from pathlib import Path

import matplotlib.patches as mpatches
import numpy as np
import pandas as pd
from scipy import stats

sys.path.insert(0, str(Path(__file__).parent))
from paper_style import COLORS, GREY, LINES, MARKERS, save, setup  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "results" / "raw"
LNCS = 4.8          # LNCS text width, inches (12.2 cm)
HALF = 2.35         # two figures side by side in the LNCS text width
BASE, OURS, ALT1, ALT2 = 0, 1, 2, 3
INK = "#222222"


def read(name, **kw):
    p = RAW / f"{name}.csv"
    return pd.read_csv(p, **kw) if p.exists() else None


def ci(v):
    v = np.asarray(v, float)
    return stats.t.ppf(0.975, len(v) - 1) * v.std(ddof=1) / np.sqrt(len(v))


def note(ax, text, loc="lower right"):
    x, ha = (0.99, "right") if "right" in loc else (0.01, "left")
    y, va = (0.02, "bottom") if "lower" in loc else (0.98, "top")
    ax.text(x, y, text, transform=ax.transAxes, ha=ha, va=va, fontsize=6, color=GREY)


# ---------------------------------------------------------------------------------------------- T1-01
def fig_t1_01():
    df = read("T1-01_runs")
    if df is None:
        return
    fig, axes = setup(LNCS, height_ratio=0.36, ncols=2)
    rng = np.random.default_rng(0)
    for ax, metric, label, ref in [(axes[0], "roc_auc", "ROC-AUC (test)", 0.5), (axes[1], "pr_auc", "PR-AUC (test)", 0.2186)]:
        for i, (meth, name, idx) in enumerate([("lr", "Logistic regression", BASE), ("xgboost", "XGBoost (I1)", OURS)]):
            v = df[(df.method == meth) & (df.metric == metric)]["value"].to_numpy()
            ax.scatter(i + rng.uniform(-0.1, 0.1, len(v)), v, s=12, alpha=0.6, color=COLORS[idx], marker=MARKERS[idx],
                       linewidths=0)
            ax.errorbar(i + 0.25, v.mean(), yerr=ci(v), fmt=MARKERS[idx], color=COLORS[idx], capsize=2, markersize=5)
        ax.axhline(ref, color=GREY, lw=0.7, ls=":")
        ax.text(1.45, ref, " random", va="bottom", ha="right", fontsize=6, color=GREY)
        ax.set_xticks([0.1, 1.1], ["LR", "XGBoost"])
        ax.set_xlim(-0.4, 1.5)
        ax.set_ylabel(label)
        lo = min(df[df.metric == metric]["value"].min(), ref)
        ax.set_ylim(lo - 0.05, 1.0)
    note(axes[0], "dots: seeds (n = 5); bar: mean ± 95% CI", "upper left")
    save(fig, "Fig_T1-01_auc_by_method")


# ---------------------------------------------------------------------------------------------- T1-02
def fig_t1_02():
    cal = read("T1-02_calibration")
    if cal is None:
        return
    d = cal[(cal.method == "xgboost_deployed")]
    tiers = ["A", "B", "C", "Rejected"]
    fig, ax = setup(HALF, height_ratio=0.75)
    x = np.arange(4)
    obs = [d[(d.tier == t) & (d.metric == "observed")]["value"].iloc[0] * 100 for t in tiers]
    lo = [d[(d.tier == t) & (d.metric == "observed")]["wilson_low"].iloc[0] * 100 for t in tiers]
    hi = [d[(d.tier == t) & (d.metric == "observed")]["wilson_high"].iloc[0] * 100 for t in tiers]
    pdm = [d[(d.tier == t) & (d.metric == "mean_pd")]["value"].iloc[0] * 100 for t in tiers]
    ax.errorbar(x + 0.12, obs, yerr=[np.subtract(obs, lo), np.subtract(hi, obs)], fmt="o", color=INK, mfc="white",
                capsize=2, markersize=4, label="observed (Wilson 95% CI)")
    ax.scatter(x - 0.12, pdm, color=COLORS[OURS], marker=MARKERS[OURS], s=18, label="mean predicted PD", zorder=3)
    seeds = cal[(cal.method == "xgboost") & (cal.fold == "test") & (cal.metric == "mean_pd")]
    for i, t in enumerate(tiers):
        v = seeds[seeds.tier == t]["value"].to_numpy() * 100
        ax.scatter(np.full(len(v), i - 0.3), v, color=COLORS[OURS], marker=".", s=6, alpha=0.6)
    ax.set_xticks(x, tiers)
    ax.set_xlabel("tier (PD edges 10 / 25 / 40%)")
    ax.set_ylabel("default rate (%)")
    ax.set_ylim(0, 100)
    ax.legend(loc="upper left")
    note(ax, "small dots: 5 retrained seeds")
    save(fig, "Fig_T1-02_calibration")


# ---------------------------------------------------------------------------------------------- T1-03, T2-02, T7-01
def fig_t1_03():
    df = read("T1-03_runs")
    if df is None:
        return
    fig, ax = setup(HALF, height_ratio=0.78)
    data, pos, cols, hatch = [], [], [], []
    for j, (table, idx) in enumerate([("proposal", BASE), ("recalibrated", OURS)]):
        for k, s in enumerate(["mc_k1.5", "bootstrap_stress1.5"]):
            data.append(df[(df.method == table) & (df.fold == s)]["value"].to_numpy())
            pos.append(j * 2.4 + k)
            cols.append(COLORS[idx])
            hatch.append(k == 1)
    bp = ax.boxplot(data, positions=pos, widths=0.7, showfliers=False, patch_artist=True, whis=(5, 95),
                    medianprops={"color": INK, "lw": 0.8})
    for patch, c, h in zip(bp["boxes"], cols, hatch):
        patch.set_facecolor("white" if h else c)
        patch.set_edgecolor(c)
        if h:
            patch.set_hatch("////")
    ax.axhline(0, color=INK, lw=0.6)
    ax.axhline(2, color=GREY, lw=0.6, ls=":")
    ax.text(-0.5, 2.1, "H3: 2%", fontsize=6, color=GREY, ha="left", va="bottom")
    ax.set_xticks([0.5, 2.9], ["proposal\n(baseline)", "recalibrated\n(I2)"])
    ax.set_ylabel("pool return at k = 1.5 (%)")
    ax.legend(handles=[mpatches.Patch(facecolor=GREY, edgecolor=GREY, label="MC, model PD (n = 2,000)"),
                       mpatches.Patch(facecolor="white", edgecolor=GREY, hatch="////",
                                      label="bootstrap, actual outcomes (B = 2,000)")], loc="center left", bbox_to_anchor=(0.0, 0.36), fontsize=6)
    save(fig, "Fig_T1-03_pool_return")


def fig_t2_02():
    s = read("T2-02_runs")
    if s is None:
        return
    fig, ax = setup(HALF, height_ratio=0.78)
    for table, idx, name in [("proposal", BASE, "proposal"), ("recalibrated", OURS, "recalibrated (I2)")]:
        g = s[(s.method == table) & (s.parameter == "k")].sort_values("parameter_value")
        ax.plot(g.parameter_value, g.value, color=COLORS[idx], marker=MARKERS[idx], ls=LINES[idx], label=name)
        k, m = g.parameter_value.to_numpy(), g.value.to_numpy()
        for i in range(len(k) - 1):
            if m[i] >= 0 > m[i + 1]:
                be = k[i] + (k[i + 1] - k[i]) * m[i] / (m[i] - m[i + 1])
                ax.plot([be], [0], "|", color=COLORS[idx], ms=9, mew=1.3)
                ax.annotate(f"k* = {be:.2f}", (be, 0), xytext=(14, 6) if idx == BASE else (-4, -11),
                            textcoords="offset points", ha="center", fontsize=6.5)
    ax.axhline(0, color=INK, lw=0.6)
    ax.set_xlabel("default stress k (× predicted PD)")
    ax.set_ylabel("mean pool return (%)")
    ax.legend(loc="upper right")
    note(ax, "2,000 MC runs per point", "lower left")
    save(fig, "Fig_T2-02_break_even")


def fig_t7_01():
    c = read("T7-01_runs")
    if c is None:
        return
    fig, ax = setup(HALF, height_ratio=0.78)
    rhos = [0.0, 0.05, 0.1, 0.2]
    for j, (table, idx) in enumerate([("proposal", BASE), ("recalibrated", OURS)]):
        pl, err = [], []
        for r in rhos:
            v = c[(c.method == table) & (c.fold == f"rho{r}")]["value"].to_numpy()
            p = (v < 0).mean()
            pl.append(100 * p)
            err.append(196 * np.sqrt(p * (1 - p) / len(v)))
        ax.errorbar(np.arange(4) + (j - 0.5) * 0.15, pl, yerr=err, color=COLORS[idx], marker=MARKERS[idx],
                    ls=LINES[idx], capsize=2, label=table + (" (I2)" if idx == OURS else ""))
    ax.axhline(15, color=GREY, lw=0.6, ls=":")
    ax.text(3.2, 15.5, "H8: 15%", fontsize=6, color=GREY, ha="right", va="bottom")
    ax.set_xticks(range(4), [f"{r:g}" for r in rhos])
    ax.set_xlabel("default correlation ρ (k = 1.5)")
    ax.set_ylabel("P(pool loss) (%)")
    ax.set_ylim(-3, 105)
    ax.legend(loc="center right")
    save(fig, "Fig_T7-01_ploss_vs_rho")


# ---------------------------------------------------------------------------------------------- T4-06, T4-10
def fig_t4_06():
    s = read("T4-06_runs")
    if s is None:
        return
    d = s[s.case == "after_due_plus_grace"]
    fig, ax = setup(HALF, height_ratio=0.78)
    x = np.arange(2)
    for j, (lender, hatch) in enumerate([("A", False), ("B", True)]):
        v = [d[(d.contract == c) & (d.lender == lender)]["received_eth"].iloc[0] for c in ("week4_baseline", "week5")]
        bars = ax.bar(x + (j - 0.5) * 0.36, v, 0.34, color=["white" if hatch else COLORS[k] for k in (BASE, OURS)],
                      edgecolor=[COLORS[k] for k in (BASE, OURS)], hatch="////" if hatch else None, lw=0.8)
        for b, val in zip(bars, v):
            ax.text(b.get_x() + b.get_width() / 2, val + 0.25, f"{lender}: {val:g}", ha="center", fontsize=6.5)
    ax.axhline(10, color=GREY, lw=0.6, ls=":")
    ax.set_xticks(x, ["Week 4 contract\n(baseline)", "Week 5 contract"])
    ax.set_ylabel("ETH paid out (10 deposited each)")
    ax.set_ylim(0, 12.5)
    ax.legend(handles=[mpatches.Patch(facecolor=GREY, label="lender A (exits first)"),
                       mpatches.Patch(facecolor="white", edgecolor=GREY, hatch="////", label="lender B")],
              loc="upper center", fontsize=6, ncol=2)
    save(fig, "Fig_T4-06_stale_value")


def fig_t4_10():
    a, g = read("T4-10_attacks", keep_default_na=False), read("T4-10_gas")
    if a is None or g is None:
        return
    designs = [("eip712_week4", "EIP-712, Week 4", BASE), ("eip712_week5", "EIP-712, Week 5 (ours)", OURS),
               ("push_oracle", "push oracle (1 key)", ALT1), ("multisig_2of3", "EIP-712, 2-of-3", ALT2)]
    fig, ax = setup(HALF, height_ratio=0.78)
    for dsg, name, idx in designs:
        x = g[g.contract == dsg]["gas_used"].mean() / 1000
        d = a[a.design == dsg]
        y = (d.outcome == "blocked").sum()
        n = (d.outcome != "n/a").sum()
        ax.scatter([x], [y], color=COLORS[idx], marker=MARKERS[idx], s=30, zorder=3)
        off, ha = {OURS: ((-6, 2), "right"), BASE: ((6, -10), "left")}.get(idx, ((5, 3), "left"))
        ax.annotate(f"{name}\n{y}/{n} blocked", (x, y), xytext=off, textcoords="offset points", fontsize=6, ha=ha)
    ax.set_xlabel("approve_loan gas (thousands, mean of 10)")
    ax.set_ylabel("attacks blocked (of 8)")
    ax.set_ylim(3, 9)
    ax.set_xlim(200, 262)
    save(fig, "Fig_T4-10_designs")


# ---------------------------------------------------------------------------------------------- T5-01, T5-02
def fig_t5_01():
    g = read("T5-01_gas")
    if g is None:
        return
    fns = ["deposit", "withdraw", "request_loan", "approve_loan", "repay_loan", "liquidate_loan", "cancel_request"]
    n = g[g.state == "overwrite"].input_size.max()
    fig, ax = setup(LNCS * 0.62, height_ratio=0.62)
    y = np.arange(len(fns))
    for j, (contract, idx, hatch, name) in enumerate([("week4_baseline", BASE, True, "Week 4 contract (baseline)"),
                                                      ("week5", OURS, False, "Week 5 contract")]):
        v = [g[(g.contract == contract) & (g.function == f) & (g.state == "overwrite")].gas_used.mean() / 1000 for f in fns]
        ax.barh(y + (j - 0.5) * 0.38, v, 0.36, color="white" if hatch else COLORS[idx], edgecolor=COLORS[idx],
                hatch="////" if hatch else None, lw=0.8, label=name)
        if not hatch:
            base = [g[(g.contract == "week4_baseline") & (g.function == f) & (g.state == "overwrite")].gas_used.mean() / 1000
                    for f in fns]
            for i, (a_, b_) in enumerate(zip(base, v)):
                ax.text(max(a_, b_) + 3, i, f"{b_ - a_:+.1f}k", va="center", fontsize=6.5)
    ax.set_yticks(y, [f.replace("_", " ") for f in fns])
    ax.invert_yaxis()
    ax.set_xlabel(f"gas (thousands), overwrite state, mean of 10 calls x 4 pool sizes (up to {n:,})")
    ax.set_xlim(0, 300)
    ax.legend(loc="lower right")
    save(fig, "Fig_T5-01_gas_by_function")
    # size independence (log x)
    fig, ax = setup(HALF, height_ratio=0.78)
    for i, f in enumerate(["approve_loan", "request_loan", "repay_loan", "deposit"]):
        d = g[(g.contract == "week5") & (g.function == f) & (g.state == "overwrite")].groupby("input_size").gas_used.mean()
        ax.plot(d.index, d.values / 1000, color=COLORS[(i + 1) % 6], marker=MARKERS[(i + 1) % 6], ls=LINES[i % 6],
                label=f.replace("_", " "))
    ax.set_xscale("log")
    ax.set_xlabel("earlier loans in the pool (log scale)")
    ax.set_ylabel("gas (thousands)")
    ax.set_ylim(0, 280)
    ax.legend(loc="center right", fontsize=6)
    save(fig, "Fig_T5-01_gas_vs_pool_size")


def fig_t5_02():
    lt = read("T5-02_latency")
    if lt is None:
        return
    fig, ax = setup(HALF, height_ratio=0.78)
    for i, (fn, d) in enumerate(lt.groupby("function", sort=False)):
        x = np.sort(d["latency_s"].to_numpy())
        ax.step(x, np.arange(1, len(x) + 1) / len(x), where="post", color=COLORS[i % 6], ls=LINES[i % 6],
                label=f"{fn.replace('_', ' ')} (n={len(x)})")
    ax.axhline(0.95, color=GREY, lw=0.6, ls=":")
    ax.axvline(12, color=GREY, lw=0.6, ls="--")
    ax.set_xlabel("confirmation latency on Sepolia (s)")
    ax.set_ylabel("fraction of transactions")
    ax.legend(loc="lower right", fontsize=6)
    save(fig, "Fig_T5-02_latency_ecdf")


# ---------------------------------------------------------------------------------------------- workflow
def fig_workflow():
    fig, ax = setup(LNCS, height_ratio=0.42)
    ax.axis("off")
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 42)
    ax.grid(False)

    def box(x, y, w, h, text, tag=None):
        ax.add_patch(mpatches.FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.3,rounding_size=1.0", fc="white",
                                             ec=INK, lw=0.7))
        ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=6.2, linespacing=1.15)
        if tag:
            ax.text(x + w, y + h + 0.6, tag, ha="right", va="bottom", fontsize=7, color=COLORS[OURS], fontweight="bold")

    def arrow(x1, y1, x2, y2, text=None, dx=0, dy=0.8):
        ax.annotate("", (x2, y2), (x1, y1), arrowprops={"arrowstyle": "-|>", "lw": 0.7, "color": INK})
        if text:
            ax.text((x1 + x2) / 2 + dx, (y1 + y2) / 2 + dy, text, ha="center", va="bottom", fontsize=5.8, color=GREY)
    ax.text(0, 41.5, "off-chain (scoring service)", fontsize=6.5, color=GREY, va="top")
    ax.text(0, 18.2, "on-chain (GreenLending.vy)", fontsize=6.5, color=GREY, va="top")
    ax.plot([0, 100], [20.5, 20.5], color=GREY, lw=0.8, ls="--")
    box(0.5, 26, 17, 10, "(1) application\nrecord + salt")
    box(22, 26, 19, 10, "(2) default model:\nXGBoost PD\n(baseline: LR)", tag="I1")
    box(45.5, 26, 18, 10, "(3) tier A/B/C or\nreject; ESG group")
    box(68, 26, 31.5, 10, "(4) EIP-712 attestation of\nprincipal, duration, tier, ESG,\nmodelHash (manifest), salted\ninputHash, nonce, expiry", tag="I3")
    arrow(18, 31, 21.5, 31)
    arrow(41.5, 31, 45, 31)
    arrow(64, 31, 67.5, 31)
    box(0.5, 2, 19, 11, "(0) lenders deposit;\nshares priced at\npool value")
    box(24, 2, 20, 11, "(5) request_loan:\nprincipal, duration,\ncollateral")
    box(48.5, 2, 23, 11, "(6) approve_loan: check\nsignature, collateral by\ntier table, liquidity", tag="I2")
    box(76, 2, 23.5, 11, "(7) repay, or liquidate\nafter grace; overdue\nloans at collateral")
    arrow(20, 7.5, 23.5, 7.5)
    arrow(44.5, 7.5, 48, 7.5)
    arrow(72, 7.5, 75.5, 7.5)
    arrow(83, 25.5, 63, 13.5, "borrower submits", dx=8, dy=-1)
    arrow(34, 13.5, 31, 25.5, "request read", dx=-7, dy=-1)
    save(fig, "Fig_method_workflow")


def main():
    for f in (fig_workflow, fig_t1_01, fig_t1_02, fig_t1_03, fig_t2_02, fig_t7_01, fig_t4_06, fig_t4_10, fig_t5_01, fig_t5_02):
        f()


if __name__ == "__main__":
    main()

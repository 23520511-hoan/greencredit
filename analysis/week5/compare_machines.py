"""
Compare the Week 5 results of two machines (e.g. the cloud VM and a team laptop), as asked in the Week 4 review.
Deterministic results (tests, back-test wei difference, gas, Monte Carlo with fixed seeds) must be equal;
model metrics may differ slightly across CPUs (XGBoost hist) and are compared with a tolerance.

Run (app environment, repository root):
    python analysis/week5/compare_machines.py <machine A> <machine B>    # folder names under results/logs/
Writes results/logs/comparison_<A>_vs_<B>.json and prints a table.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "results" / "logs"


def load(machine, rel):
    p = ROOT / machine / rel
    return json.loads(p.read_text())["result"] if p.exists() else None


def g(d, *keys):
    for k in keys:
        if d is None:
            return None
        d = d[k] if isinstance(d, dict) and k in d else (d[k] if isinstance(d, list) and isinstance(k, int) else None)
    return d


CHECKS = [  # (label, file, path, tolerance; 0 = must be equal)
    ("unit tests passed", "T3-T4/unit_tests.json", ("passed",), 0),
    ("unit tests total", "T3-T4/unit_tests.json", ("total",), 0),
    ("fuzz (thorough) passed", "T3-T4/fuzz_thorough.json", ("passed",), 0),
    ("mutants killed", "T4-08/mutation.json", ("killed",), 0),
    ("T4-06 baseline: B receives (ETH)", "T4-06/stale_value.json", ("week4_baseline", "after_due_plus_grace", "B_receives_eth"), 0),
    ("T4-06 fixed: B receives (ETH)", "T4-06/stale_value.json", ("week5", "after_due_plus_grace", "B_receives_eth"), 0),
    ("XGBoost AUC mean (5 seeds)", "T1-01/models_5seeds.json", ("summary", "xgb_auc", "mean"), 0.002),
    ("LR AUC mean", "T1-01/models_5seeds.json", ("summary", "lr_auc", "mean"), 0.001),
    ("AUC difference mean", "T1-01/models_5seeds.json", ("summary", "d_auc", "mean"), 0.003),
    ("approved default rate mean", "T1-01/models_5seeds.json", ("summary", "approved_default_rate", "mean"), 0.003),
    ("pool return k=1.5, recalibrated (%)", "T1-03/pool.json", ("T1-03", "recalibrated", "mc_k1.5", "mean_pct"), 0),
    ("bootstrap stressed return (%)", "T1-03/pool.json", ("T1-03", "recalibrated", "bootstrap_stress1.5", "mean_pct"), 0),
    ("P(loss) rho=0.10 (%)", "T1-03/pool.json", ("T7-01", "recalibrated", "rho0.1", "p_loss_pct"), 0),
    ("manifest detections", "T2-03/hash_ablation.json", ("pipeline", "manifest_detected"), 0),
    ("unsalted records recovered", "T2-03/hash_ablation.json", ("dictionary", "unsalted_recovered"), 0),
    ("salted records recovered", "T2-03/hash_ablation.json", ("dictionary", "salted_recovered"), 0),
    ("gas: complete loan, N=1000", "T5-01/gas.json", ("complete_loan_gas", "week5", "1000"), 0),
    ("back-test run 1: difference (wei)", "T6-01/run1.json", ("difference_wei",), 0),
    ("back-test run 1: tier mismatches", "T6-01/run1.json", ("tier_mismatch_vs_notebook",), 0),
    ("T6-02 run 1 passed", "T6-02/memory_run1.json", ("passed",), 0),
    ("T4-10 attacks blocked, EIP-712 (Week 5)", "T4-10/oracle_designs.json", ("summary", "eip712_week5", "blocked"), 0),
    ("T4-10 attacks blocked, multisig", "T4-10/oracle_designs.json", ("summary", "multisig_2of3", "blocked"), 0),
]


def main():
    a, b = sys.argv[1], sys.argv[2]
    rows = []
    for label, rel, path, tol in CHECKS:
        va, vb = g(load(a, rel), *path), g(load(b, rel), *path)
        if va is None or vb is None:
            verdict = "missing"
        elif isinstance(va, (int, float)) and not isinstance(va, bool):
            verdict = "equal" if va == vb else ("within tolerance" if abs(va - vb) <= tol else "DIFFERENT")
        else:
            verdict = "equal" if va == vb else "DIFFERENT"
        rows.append({"check": label, a: va, b: vb, "tolerance": tol, "verdict": verdict})
        print(f"{label:<40} {str(va):>14} {str(vb):>14}  {verdict}")
    (ROOT / f"comparison_{a}_vs_{b}.json").write_text(json.dumps(rows, indent=1))


if __name__ == "__main__":
    main()

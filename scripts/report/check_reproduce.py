"""
Reproducibility spot check (`make check`): re-run one deterministic experiment (T1-03 pool Monte Carlo and
bootstrap, about 2 minutes) into results/logs/repro-check/ and compare every run value with results/raw/.

Run from the repository root (app environment):  python scripts/report/check_reproduce.py
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]


def main():
    env = {**os.environ, "GC_MACHINE": "repro-check"}
    subprocess.run([sys.executable, "analysis/week5/exp_pool.py"], cwd=ROOT, env=env, check=True,
                   stdout=subprocess.DEVNULL)
    new = json.loads((ROOT / "results/logs/repro-check/T1-03/pool.json").read_text())
    raw = pd.read_csv(ROOT / "results/raw/T1-03_runs.csv")
    worst, n = 0.0, 0
    for key, values in new["result"]["runs_pct"].items():
        if key.split("|")[1].startswith("rho"):
            continue
        table, setting = key.split("|")
        old = raw[(raw.method == table) & (raw.fold == setting)].sort_values("seed")["value"].to_numpy()
        worst = max(worst, max(abs(a - b) for a, b in zip(old, values)))
        n += len(values)
    print(f"compared {n} runs of T1-03: max |difference| = {worst:.2e} percentage points "
          f"(code {new['meta']['code_sha256']}, commit {new['meta']['git_commit']})")
    print("REPRODUCED" if worst < 1e-9 else "DIFFERENT")


if __name__ == "__main__":
    main()

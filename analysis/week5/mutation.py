"""
Week 5 check of the test suite itself (T4-08 "an injected bug is caught", extended): each mutant is one small bug
injected into a copy of the contract; we record whether the unit tests and the thorough fuzz run (200 x 50 steps,
stopped at the first failure) fail on it. A mutant is killed if either fails.

Run (contract environment, repository root):  python analysis/week5/mutation.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from runmeta import ROOT, save  # noqa: E402

MUTANTS = {
    "M1 repay does not release collateral (registered in Week 4)":
        ("    self.locked_collateral -= loan.collateral\n    self.cash += due_amount",
         "    self.cash += due_amount"),
    "M2 liquidation does not clear the write-down":
        ("    self.loans[loan_id].status = LoanStatus.DEFAULTED\n    self._clear_writedown(loan)",
         "    self.loans[loan_id].status = LoanStatus.DEFAULTED"),
    "M3 approval does not schedule the write-down":
        ("        self.writedown_by_day[loan.due // DAY + 1] += w", "        pass"),
    "M4 principal not bound in the attestation":
        ("ATTESTATION_TYPEHASH, loan.borrower, loan_id, loan.principal, loan.duration,",
         "ATTESTATION_TYPEHASH, loan.borrower, loan_id, loan.collateral, loan.duration,"),
    "M5 withdraw uses the stale pool value (no write-down)":
        ("    return self.cash + self.total_lent - self._writedown_now()", "    return self.cash + self.total_lent"),
}


def run(cmd, cwd, env):
    t0 = time.time()
    r = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True)
    tail = [ln for ln in r.stdout.splitlines() if "passed" in ln or "failed" in ln][-1:]
    return {"failed": r.returncode != 0, "seconds": round(time.time() - t0, 1), "summary": tail[0] if tail else ""}


def main():
    ape = shutil.which("ape") or str(Path(sys.executable).parent / "ape")
    env = {**os.environ, "FUZZ": os.environ.get("MUTATION_FUZZ", "thorough")}
    src = (ROOT / "contracts" / "GreenLending.vy").read_text()
    rows = []
    for name, (old, new) in MUTANTS.items():
        assert src.count(old) == 1, name
        tmp = Path(tempfile.mkdtemp())
        for item in ("contracts", "tests", "scripts", "ape-config.yaml", "pytest.ini"):
            p = ROOT / item
            (shutil.copytree if p.is_dir() else shutil.copy)(p, tmp / item)
        (tmp / "contracts" / "GreenLending.vy").write_text(src.replace(old, new))
        unit = run([ape, "test", "-q", "-x", "--ignore=tests/test_invariants.py"], tmp, env)
        fuzz = run([ape, "test", "-q", "-x", "tests/test_invariants.py"], tmp, env)
        rows.append({"mutant": name, "unit_tests_fail": unit["failed"], "fuzz_fails": fuzz["failed"],
                     "unit": unit, "fuzz": fuzz, "killed": unit["failed"] or fuzz["failed"]})
        print(json.dumps(rows[-1]), flush=True)
        shutil.rmtree(tmp, ignore_errors=True)
    save("T4-08", "mutation", {"fuzz_profile": env["FUZZ"], "mutants": rows, "killed": sum(r["killed"] for r in rows), "total": len(rows)})


if __name__ == "__main__":
    main()

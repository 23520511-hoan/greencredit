"""Run metadata saved with every Week 5 result: date, machine, versions, commit, code hash, config, command.

Experiment scripts call save(scenario, name, result, config). The JSON goes to
results/logs/<machine>/<scenario>/<name>.json; analysis/week5/export_raw.py turns these into the long-format
files of results/raw/ (one observation per row), from which `make results` builds every table and figure.
"""
import datetime as _dt
import hashlib
import json
import os
import platform
import subprocess
import sys
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MACHINE = os.environ.get("GC_MACHINE", platform.node()).strip().replace(" ", "-") or "unknown"
RESULTS = ROOT / "results" / "logs" / MACHINE     # one folder per machine, so a rerun never overwrites another
PACKAGES = ["numpy", "pandas", "scikit-learn", "xgboost", "scipy", "web3", "eth-account", "eth-tester", "py-evm",
            "vyper", "eth-ape", "ape-vyper", "hypothesis"]
# Source files whose content defines the experiment (scripts/report/, which only turns raw files into tables and
# figures, is left out so that a table can be restyled without invalidating the runs). The code hash lets anyone check that a run used exactly the
# code of a tagged commit (python analysis/week5/runmeta.py prints it for the working tree).
CODE_DIRS = ["contracts", "scoring", "scripts", "tests", "app", "analysis/week5", "analysis/onchain_backtest.py",
             "configs", "ape-config.yaml", "requirements-app.txt", "requirements-chain.txt"]


def _git(*args):
    try:
        return subprocess.check_output(["git", *args], cwd=ROOT, stderr=subprocess.DEVNULL).decode().strip()
    except Exception:
        return None


def code_sha256() -> str:
    """SHA-256 over path + content of every source file in CODE_DIRS (sorted; caches ignored)."""
    h = hashlib.sha256()
    files = []
    for d in CODE_DIRS:
        p = ROOT / d
        if p.is_file():
            files.append(p)
        elif p.is_dir():
            files += [f for f in p.rglob("*") if f.is_file() and "__pycache__" not in f.parts
                      and ".build" not in f.parts and f.suffix not in (".pyc",)
                      and "report" not in f.relative_to(ROOT).parts[:2]]   # scripts/report/: tables and figures only
    for f in sorted(files, key=lambda x: x.relative_to(ROOT).as_posix()):
        h.update(f.relative_to(ROOT).as_posix().encode())
        h.update(b"\0")
        h.update(f.read_bytes().replace(b"\r\n", b"\n"))      # same hash on Windows checkouts
        h.update(b"\0")
    return h.hexdigest()


def _data_sha256():
    p = ROOT / "data" / "credit_risk_dataset.csv"
    return hashlib.sha256(p.read_bytes()).hexdigest()[:16] if p.exists() else None


def _cpu():
    try:
        with open("/proc/cpuinfo") as f:
            for line in f:
                if line.startswith("model name"):
                    return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor()


def config_info(scenario: str) -> dict:
    """config_id and SHA-256 of configs/<scenario>.yaml (the frozen configuration of the scenario)."""
    p = ROOT / "configs" / f"{scenario}.yaml"
    if not p.exists():
        return {"config_id": None, "config_sha256": None}
    text = p.read_text()
    cid = next((ln.split(":", 1)[1].strip() for ln in text.splitlines() if ln.startswith("config_id:")), None)
    return {"config_id": cid, "config_sha256": hashlib.sha256(text.encode()).hexdigest()[:16]}


def meta(scenario: str = None, config: dict = None) -> dict:
    versions = {}
    for p in PACKAGES:
        try:
            versions[p] = metadata.version(p)
        except metadata.PackageNotFoundError:
            pass
    commit = _git("rev-parse", "HEAD")
    return {
        "run_utc": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
        "machine": MACHINE, "os": platform.platform(), "cpu": _cpu(), "cpus": os.cpu_count(),
        "python": sys.version.split()[0], "versions": versions,
        "git_commit": commit[:7] if commit else None, "git_dirty": bool(_git("status", "--porcelain")) if commit else None,
        "code_sha256": code_sha256()[:16], "data_sha256": _data_sha256(),
        "command": " ".join([Path(sys.argv[0]).name, *sys.argv[1:]]),
        **config_info(scenario or ""), "config": config or {},
    }


def save(scenario: str, name: str, result: dict, config: dict = None) -> Path:
    """Write results/logs/<machine>/<scenario>/<name>.json with the run metadata; returns the path."""
    out = RESULTS / scenario
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{name}.json"
    path.write_text(json.dumps({"meta": meta(scenario, config), "result": result}, indent=1, default=str))
    print(f"saved {path.relative_to(ROOT)}")
    return path


if __name__ == "__main__":
    print("code_sha256", code_sha256()[:16], "| git", _git("rev-parse", "--short=7", "HEAD"))

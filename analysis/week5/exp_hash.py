"""
Week 5 experiment T2-03: ablation of improvement I3 (H9).

(a) Pipeline hash. Four single-component changes, each applied to a copy of the scoring package:
    model file (leaves of the first tree +0.2), schema (tier edge 0.10 -> 0.11), features.py (one line: missing
    employment length -> 0) and the XGBoost version string. For each: does the model-file hash change, does the
    manifest hash (on-chain modelHash) change, does the service refuse to start, and how many of the 6,482
    test decisions (tiers) would change silently if the change went undetected.
(b) Salt. 20 test-set applications built exactly as the DApp builds them. An attacker who knows the loan amount
    (it is visible on-chain as the principal) enumerates income (USD 1,000 steps, 4k-300k), employment 0-40,
    credit history 2-30, home ownership (4), intent (6) and the default flag (2): 1.7 x 10^7 candidates per
    record. Unsalted hashes (Week 2 design) vs salted hashes (128-bit salt): records recovered and time.

Run (app environment, repository root):  python analysis/week5/exp_hash.py [--records 20]
"""
import argparse
import hashlib
import itertools
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd
from eth_utils import keccak

sys.path.insert(0, str(Path(__file__).parent))
from runmeta import ROOT, save  # noqa: E402
from exp_models import load  # noqa: E402

sys.path.insert(0, str(ROOT))
from scripts.signer import hash_input_record  # noqa: E402

HOME = ["RENT", "OWN", "MORTGAGE", "OTHER"]
INTENT = ["EDUCATION", "MEDICAL", "VENTURE", "PERSONAL", "DEBTCONSOLIDATION", "HOMEIMPROVEMENT"]
FLAG = ["N", "Y"]
INCOME = range(4000, 300001, 1000)
EMP = range(0, 41)
HIST = range(2, 31)
FIELDS = ["person_income", "person_emp_length", "loan_amnt", "cb_person_cred_hist_length", "person_home_ownership",
          "loan_intent", "cb_person_default_on_file"]

# ------------------------------------------------------------------ (a) pipeline hash
PROBE = r'''
import json, sys, hashlib
sys.path.insert(0, sys.argv[1])
if len(sys.argv) > 3:
    import xgboost; xgboost.__version__ = sys.argv[3]
from scoring.make_manifest import build, canonical
from scoring import ScoringService
m = build()
out = {"manifest_hash": "0x" + hashlib.sha256(canonical(m)).hexdigest(), "model_sha256": m["model_sha256"]}
try:
    ScoringService()
    out["service_started"] = True
except RuntimeError as e:
    out["service_started"] = False
    out["error"] = str(e)[:80]
s = ScoringService(strict=False)
recs = json.load(open(sys.argv[2]))
out["tiers"] = [s.tier(s.predict_pd(r)) for r in recs]
print(json.dumps(out))
'''


def change_model(d: Path):
    p = d / "scoring" / "model" / "xgb_default_model.json"
    m = json.loads(p.read_text())
    tree = m["learner"]["gradient_booster"]["model"]["trees"][0]
    for leaf, left in enumerate(tree["left_children"]):     # first tree: every leaf +0.2 (log-odds)
        if left == -1:
            tree["base_weights"][leaf] += 0.2
            tree["split_conditions"][leaf] += 0.2           # leaf value is stored in split_conditions
    p.write_text(json.dumps(m))


def change_schema(d: Path):
    p = d / "scoring" / "model" / "schema.json"
    s = json.loads(p.read_text())
    s["tier_edges"][0] = 0.11
    p.write_text(json.dumps(s, indent=2))


def change_features(d: Path):
    p = d / "scoring" / "features.py"
    src = p.read_text()
    old = 'row.append(np.nan if v is None or v == "" else float(v))'
    assert old in src
    p.write_text(src.replace(old, 'row.append(0.0 if v is None or v == "" else float(v))'))


def probe(pkg_root: Path, recs_file: Path, version=None):
    args = [sys.executable, "-c", PROBE, str(pkg_root), str(recs_file)] + ([version] if version else [])
    return json.loads(subprocess.check_output(args, cwd=pkg_root).decode().strip().splitlines()[-1])


def pipeline_ablation(records):
    tmp = Path(tempfile.mkdtemp())
    recs_file = tmp / "records.json"
    recs_file.write_text(json.dumps(records))
    base_dir = tmp / "base"
    (base_dir / "scripts").mkdir(parents=True)
    shutil.copytree(ROOT / "scoring", base_dir / "scoring")
    shutil.copy(ROOT / "scripts" / "signer.py", base_dir / "scripts" / "signer.py")
    base = probe(base_dir, recs_file)
    rows = []
    for name, fn, version in [("model file", change_model, None), ("schema (tier edge 0.10 -> 0.11)", change_schema, None),
                              ("features.py (missing employment -> 0)", change_features, None),
                              ("XGBoost version 3.4.1 -> 3.4.0", None, "3.4.0")]:
        d = tmp / name.split()[0].replace(".", "_")
        shutil.copytree(base_dir, d)
        if fn:
            fn(d)
        r = probe(d, recs_file, version)
        rows.append({"change": name,
                     "file_hash_detects": r["model_sha256"] != base["model_sha256"],
                     "manifest_hash_detects": r["manifest_hash"] != base["manifest_hash"],
                     "service_refuses": not r["service_started"],
                     "tiers_changed": int(sum(a != b for a, b in zip(r["tiers"], base["tiers"]))),
                     "n_decisions": len(records)})
    shutil.rmtree(tmp)
    return {"base_manifest_hash": base["manifest_hash"], "cases": rows,
            "manifest_detected": sum(r["manifest_hash_detects"] for r in rows),
            "file_hash_detected": sum(r["file_hash_detects"] for r in rows),
            "service_refused": sum(r["service_refuses"] for r in rows)}


# ------------------------------------------------------------------ (b) dictionary attack
def dapp_record(r, salt=None):
    rec = {"person_income": int(r["person_income"]), "person_emp_length": int(r["person_emp_length"]),
           "loan_amnt": int(r["loan_amnt"]), "cb_person_cred_hist_length": int(r["cb_person_cred_hist_length"]),
           "person_home_ownership": r["person_home_ownership"], "loan_intent": r["loan_intent"],
           "cb_person_default_on_file": r["cb_person_default_on_file"]}
    rec["loan_percent_income"] = round(rec["loan_amnt"] / rec["person_income"], 2)    # as app/app.py
    if salt:
        rec["salt"] = salt
    return rec


TEMPLATE = ('{{"cb_person_cred_hist_length":{h},"cb_person_default_on_file":"{f}","loan_amnt":{a},'
            '"loan_intent":"{i}","loan_percent_income":{p},"person_emp_length":{e},'
            '"person_home_ownership":"{o}","person_income":{n}}}')


def candidate_json(inc, emp, amount, hist, home, intent, flag):
    """Canonical JSON of a candidate record, written directly (same bytes as hash_input_record's json.dumps)."""
    return TEMPLATE.format(h=hist, f=flag, a=amount, i=intent, p=json.dumps(round(amount / inc, 2)), e=emp, o=home,
                           n=inc)


def attack(task):
    """Enumerate every candidate for one target hash; the loan amount is known (it is the on-chain principal).
    An optimised attacker writes the canonical JSON with a string template. Returns (found, tried, seconds)."""
    target, amount = task
    t0 = time.time()
    tried = 0
    tails = [(h, f, i, o) for h in HIST for f in FLAG for i in INTENT for o in HOME]
    for inc in INCOME:
        p = json.dumps(round(amount / inc, 2))
        for emp in EMP:
            for h, f, i, o in tails:
                tried += 1
                if keccak(TEMPLATE.format(h=h, f=f, a=amount, i=i, p=p, e=emp, o=o, n=inc).encode()) == target:
                    return True, tried, time.time() - t0
    return False, tried, time.time() - t0


def benchmark(n=200_000):
    """Hashes per second of the optimised enumeration on one core (and a check that it matches the service)."""
    for args in [(50000, 5, 8000, 4, "RENT", "EDUCATION", "N"), (123000, 0, 35000, 30, "OTHER", "VENTURE", "Y")]:
        rec = dict(zip(["person_income", "person_emp_length", "loan_amnt", "cb_person_cred_hist_length",
                        "person_home_ownership", "loan_intent", "cb_person_default_on_file"], args))
        rec["loan_percent_income"] = round(rec["loan_amnt"] / rec["person_income"], 2)
        assert keccak(candidate_json(*args).encode()) == hash_input_record(rec)
    t0 = time.time()
    for k in range(n):
        keccak(TEMPLATE.format(h=4, f="N", a=8000, i="EDUCATION", p="0.16", e=k % 40, o="RENT", n=50000).encode())
    return n / (time.time() - t0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", type=int, default=20)
    ap.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    args = ap.parse_args()
    df, tr, va, te = load()
    feats = ["person_income", "person_emp_length", "loan_amnt", "loan_percent_income", "cb_person_cred_hist_length",
             "person_home_ownership", "loan_intent", "cb_person_default_on_file"]
    all_recs = [{k: (None if isinstance(v, float) and np.isnan(v) else v) for k, v in r.items()}
                for r in te[feats].to_dict("records")]
    out = {"pipeline": pipeline_ablation(all_recs)}
    print(json.dumps(out["pipeline"], indent=1), flush=True)

    on_grid = te[(te["person_income"] % 1000 == 0) & te["person_income"].between(4000, 300000)
                 & te["person_emp_length"].notna() & (te["person_emp_length"] <= 40)
                 & (te["person_emp_length"] % 1 == 0) & te["cb_person_cred_hist_length"].between(2, 30)]
    sample = on_grid.sample(args.records, random_state=42)
    rate = benchmark()
    rng = np.random.default_rng(42)
    targets = []
    for _, r in sample.iterrows():
        plain = hash_input_record(dapp_record(r))
        salted = hash_input_record(dapp_record(r, salt=rng.bytes(16).hex()))
        targets.append((plain, salted, int(r["loan_amnt"])))
    t0 = time.time()
    with Pool(args.workers) as pool:
        unsalted = pool.map(attack, [(p, a) for p, _, a in targets])
        salted = pool.map(attack, [(s, a) for _, s, a in targets])
    out["dictionary"] = {
        "test_records": len(te), "test_records_on_attacker_grid": len(on_grid),
        "share_on_grid": round(len(on_grid) / len(te), 4),
        "candidates_per_record": len(INCOME) * len(EMP) * len(HIST) * len(HOME) * len(INTENT) * len(FLAG),
        "hashes_per_second_single_core": round(rate),
        "unsalted_found": [bool(f) for f, _, _ in unsalted], "salted_found": [bool(f) for f, _, _ in salted],
        "salted_tried": [n for _, n, _ in salted],
        "unsalted_recovered": sum(f for f, _, _ in unsalted),
        "unsalted_seconds": [round(s, 1) for _, _, s in unsalted],
        "unsalted_tried": [n for _, n, _ in unsalted],
        "salted_recovered": sum(f for f, _, _ in salted),
        "salted_seconds": [round(s, 1) for _, _, s in salted],
        "n_records": len(targets), "workers": args.workers, "wall_seconds": round(time.time() - t0, 1)}
    print(json.dumps(out["dictionary"], indent=1))
    save("T2-03", "hash_ablation", out, {"records": args.records, "income_grid": [4000, 300000, 1000],
                                         "emp": [0, 40], "hist": [2, 30], "sample_seed": 42})


if __name__ == "__main__":
    main()

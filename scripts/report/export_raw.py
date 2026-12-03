"""
Write results/raw/*.csv (long format, one observation per row) from the run outputs in results/logs/<machine>/.

The experiment scripts save their complete output as JSON with run metadata (results/logs/<machine>/<scenario>/);
this script only reshapes those files, so results/raw/ can be rebuilt at any time and is never edited by hand.
Pilot runs (results/logs/pilot_*) are not exported. Every run in the logs is exported, including failed ones.

Run from the repository root:  python scripts/report/export_raw.py
"""
import csv
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOGS = ROOT / "results" / "logs"
RAW = ROOT / "results" / "raw"
sys.path.insert(0, str(ROOT / "analysis" / "week5"))
from summarise_tests import SCENARIOS  # noqa: E402

DATASET = "credit-risk-dataset (Kaggle laotse), 32,409 rows after cleaning"
SPLIT = "stratified 60/20/20, seed 42"
RUN_COLS = ["scenario_id", "hypothesis", "method", "config_id", "seed", "fold", "metric", "value", "dataset",
            "split", "git_commit", "code_sha256", "run_date", "machine"]


def config_id(scenario):
    p = ROOT / "configs" / f"{scenario}.yaml"
    if p.exists():
        for line in p.read_text().splitlines():
            if line.startswith("config_id:"):
                return line.split(":", 1)[1].strip()
    return ""


def _not_exported():
    """Machine folders kept in results/logs but not pooled with the main runs (results/logs/not_exported.txt)."""
    f = LOGS / "not_exported.txt"
    return {l.split()[0] for l in f.read_text().splitlines() if l.strip() and not l.startswith("#")} if f.exists() else set()


def _exported(mdir):
    return mdir.is_dir() and not mdir.name.startswith(("pilot", "repro")) and mdir.name not in _not_exported()


def runs():
    """Yield (machine, scenario folder, name, meta, result) for every exported JSON."""
    for mdir in sorted(LOGS.iterdir()) if LOGS.exists() else []:
        if not _exported(mdir):
            continue
        for f in sorted(mdir.glob("*/*.json")):
            d = json.loads(f.read_text())
            if "meta" in d and "result" in d:      # fuzz action counts are plain dicts, handled below
                yield mdir.name, f.parent.name, f.stem, d["meta"], d["result"]


def base(meta, scenario, hypothesis, extra=None):
    row = {"scenario_id": scenario, "hypothesis": hypothesis, "config_id": config_id(scenario),
           "dataset": DATASET, "split": SPLIT, "git_commit": meta.get("git_commit") or "uncommitted",
           "code_sha256": meta.get("code_sha256", ""), "run_date": meta["run_utc"][:10], "machine": meta["machine"]}
    row.update(extra or {})
    return row


class Writer:
    def __init__(self):
        self.files = {}

    def add(self, name, row, cols=None):
        if name not in self.files:
            self.files[name] = (cols, [])
        self.files[name][1].append(row)

    def close(self):
        RAW.mkdir(parents=True, exist_ok=True)
        for name, (cols, rows) in self.files.items():
            keys = cols or list(dict.fromkeys(k for r in rows for k in r))
            for r in rows:                      # columns may be added, never removed
                for k in r:
                    if k not in keys:
                        keys.append(k)
            with open(RAW / f"{name}.csv", "w", newline="") as fh:
                w = csv.DictWriter(fh, fieldnames=keys)
                w.writeheader()
                w.writerows(rows)
            print(f"results/raw/{name}.csv  {len(rows):>6} rows")


def metric_rows(w, file, meta, scenario, hyp, method, seed, metrics, extra=None):
    for m, v in metrics.items():
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            w.add(file, {**base(meta, scenario, hyp, extra), "method": method, "seed": seed, "fold": "test",
                         "metric": m, "value": v}, RUN_COLS + list((extra or {}).keys()))


def export_models(w, meta, res):
    for r in res["runs"]:
        s = r["seed"]
        for method, key in (("lr", "lr"), ("xgboost", "xgb")):
            metric_rows(w, "T1-01_runs", meta, "T1-01", "H1", method, s,
                        {k: r[key][k] for k in ("roc_auc", "pr_auc", "brier", "f1", "recall", "precision", "mean_pd",
                                                "tune_seconds") if k in r[key]})
        metric_rows(w, "T1-02_runs", meta, "T1-02", "H2", "xgboost_tiers", s,
                    {k: r["policy"][k] for k in ("approval_rate", "approved_default_rate")})
        metric_rows(w, "T1-02_runs", meta, "T1-02", "H2", "lr_tiers", s,
                    {k: r["policy_lr"][k] for k in ("approval_rate", "approved_default_rate")})
        metric_rows(w, "T1-02_runs", meta, "T1-02", "H2", "approve_all", s,
                    {"approval_rate": 1.0, "approved_default_rate": r["policy"]["approve_all_default_rate"]})
        for part in ("validation", "test"):
            for c in r[f"calibration_{part}"]:
                for m in ("n", "mean_pd", "observed"):
                    w.add("T1-02_calibration", {**base(meta, "T1-02", "H2"), "method": "xgboost", "seed": s,
                                                "fold": part, "tier": c["tier"], "metric": m, "value": c[m],
                                                "wilson_low": c["wilson95"][0], "wilson_high": c["wilson95"][1]})
        for method, key in (("xgboost", "no_weight"), ("xgboost_class_weight", "scale_pos_weight")):
            metric_rows(w, "T2-01_runs", meta, "T2-01", "H1", method, s, r["class_weight_ablation"][key])
        for gtype, rows in r["subgroups"].items():
            for g in rows:
                metric_rows(w, "T7-02_runs", meta, "T7-02", "H2", "xgboost", s,
                            {k: g[k] for k in ("n", "auc", "approval_rate", "approved_default_rate")
                             if g[k] is not None}, {"group_type": gtype, "group": g["group"]})


def export_pool(w, meta, res):
    for key, values in res["runs_pct"].items():
        table, setting = key.split("|")
        scen, hyp = ("T7-01", "H8") if setting.startswith("rho") else ("T1-03", "H3")
        for i, v in enumerate(values):
            w.add(f"{scen}_runs", {**base(meta, scen, hyp), "method": table, "seed": i, "fold": setting,
                                   "metric": "pool_return_pct", "value": v}, RUN_COLS)
    for table in ("recalibrated", "proposal"):
        w.add("T1-03_backtest", {**base(meta, "T1-03", "H3"), "method": table, "seed": "", "fold": "actual",
                                 "metric": "pool_return_pct", "value": res["T1-03"][table]["backtest_actual_pct"]},
              RUN_COLS)
        s = res["T2-02"][table]
        for k, m in zip(s["k"], s["mean_pct"]):
            w.add("T2-02_runs", {**base(meta, "T2-02", "H3"), "method": table, "seed": 42, "fold": f"k={k:g}",
                                 "metric": "mean_pool_return_pct", "value": m, "n_runs": 2000, "parameter": "k",
                                 "parameter_value": k})
        for setting, m in s["esg_at_k1.5"].items():
            bps, mix = setting.split("bps_")
            w.add("T2-02_runs", {**base(meta, "T2-02", "H3"), "method": table, "seed": 42, "fold": setting,
                                 "metric": "mean_pool_return_pct", "value": m, "n_runs": 2000,
                                 "parameter": f"esg_bps ({mix})", "parameter_value": float(bps)})
    for c in res["calibration_deployed_model"]:
        for m in ("n", "mean_pd", "observed"):
            w.add("T1-02_calibration", {**base(meta, "T1-02", "H2"), "method": "xgboost_deployed", "seed": 42,
                                        "fold": "test", "tier": c["tier"], "metric": m, "value": c[m],
                                        "wilson_low": c["wilson95"][0], "wilson_high": c["wilson95"][1]})


def export_hash(w, meta, res):
    for c in res["pipeline"]["cases"]:
        w.add("T2-03_pipeline", {**base(meta, "T2-03", "H9"), **c})
    d = res["dictionary"]
    for kind in ("unsalted", "salted"):
        for i, (found, sec, tried) in enumerate(zip(d[f"{kind}_found"], d[f"{kind}_seconds"], d[f"{kind}_tried"])):
            w.add("T2-03_dictionary", {**base(meta, "T2-03", "H9"), "method": kind, "record": i, "recovered": found,
                                       "seconds": sec, "candidates_tried": tried,
                                       "candidates_per_record": d["candidates_per_record"],
                                       "hashes_per_second": d["hashes_per_second_single_core"]})


def export_gas(w, meta, res):
    est = {"request_loan": (184900, "week4_estimate"), "approve_loan": (235000, "week4_estimate"),
           "repay_loan": (79300, "week4_estimate"), "deposit": (60033, "week4_measured"),
           "withdraw": (48344, "week4_measured"), "liquidate_loan": (71604, "week4_measured"),
           "cancel_request": (58894, "week4_measured")}
    cols = ["scenario_id", "contract", "function", "input_size", "state", "gas_used", "estimated_gas",
            "estimate_source", "network", "git_commit", "code_sha256", "run_date", "machine"]
    for contract, fc in res["first_call"].items():
        for fn, g in fc.items():
            e = est.get(fn, (None, ""))
            w.add("T5-01_gas", {**base(meta, "T5-01", "H6"), "contract": contract, "function": fn, "input_size": 0,
                                "state": "new", "gas_used": g, "estimated_gas": e[0], "estimate_source": e[1],
                                "network": "eth-tester"}, cols)
    for contract, sizes in res["raw"].items():
        for n, fns in sizes.items():
            for fn, values in fns.items():
                e = est.get(fn, (None, ""))
                for g in values:
                    w.add("T5-01_gas", {**base(meta, "T5-01", "H6"), "contract": contract, "function": fn,
                                        "input_size": int(n), "state": "overwrite", "gas_used": g,
                                        "estimated_gas": e[0], "estimate_source": e[1], "network": "eth-tester"}, cols)
    for r in res["sync_cost"]:
        w.add("T5-01_sync", {**base(meta, "T5-01", "H6"), "contract": "week5", "function": "deposit",
                             "idle_days": r["days_since_last_sync"], "gas_used": r["deposit_gas"],
                             "network": "eth-tester"})


def export_t406(w, meta, res):
    for contract, cases in res.items():
        for case, c in cases.items():
            for lender in ("A", "B"):
                w.add("T4-06_runs", {**base(meta, "T4-06", "H5"), "contract": contract, "case": case,
                                     "lender": lender, "received_eth": c[f"{lender}_receives_eth"],
                                     "pool_value_seen_by_A_eth": c["pool_value_seen_by_A_eth"]})


def export_oracle(w, meta, res):
    for a in res["attacks"]:
        w.add("T4-10_attacks", {**base(meta, "T4-10", ""), **a})
    for g in res["gas"]:
        w.add("T4-10_gas", {**base(meta, "T4-10", ""), **g, "network": "eth-tester"})


def export_mutation(w, meta, res):
    for m in res["mutants"]:
        w.add("T4-08_mutation", {**base(meta, "T4-08", "H5"), "mutant": m["mutant"], "fuzz_profile":
                                 res.get("fuzz_profile", ""), "unit_tests_fail": m["unit_tests_fail"],
                                 "unit_seconds": m["unit"]["seconds"], "fuzz_fails": m["fuzz_fails"],
                                 "fuzz_seconds": m["fuzz"]["seconds"], "killed": m["killed"]})


def export_tests(w, meta, res, name):
    for c in res["cases"]:
        scen = next((s.split()[0] for s, names in SCENARIOS.items() if c["name"].split("[")[0] in names), "")
        w.add("T3_T4_tests", {**base(meta, scen or "T3", "H5"), "suite": name, "test_id": c["name"],
                              "file": c["file"], "case": SCENARIOS_LABEL.get(scen, ""), "expected": "pass",
                              "observed": c["status"], "passed": c["status"] == "passed", "seconds": c["seconds"]})


SCENARIOS_LABEL = {s.split()[0]: " ".join(s.split()[1:]) for s in SCENARIOS}


def export_backtest(w, meta, res, run):
    for k in ("loans_approved", "repaid", "defaults", "onchain_return_pct", "offchain_return_pct", "difference_wei",
              "tier_mismatch_vs_notebook", "total_seconds"):
        if k in res:
            w.add("T6-01_runs", {**base(meta, "T6-01", "H4"), "method": "onchain_backtest", "seed": run,
                                 "fold": "test", "metric": k, "value": res[k]}, RUN_COLS)


def export_flow(w, meta, res, scen, run):
    w.add(f"{scen}_runs", {**base(meta, scen, "H4"), "run": run, "network": res.get("network", ""),
                           "status": res.get("status", ""), "difference_wei": res.get("difference_wei", ""),
                           "audit_consistent": (res.get("audit_right_salt") or {}).get("consistent"),
                           "wrong_salt_detected": not (res.get("audit_wrong_salt") or {}).get("input_hash_matches", True),
                           "passed": res.get("passed"),
                           "seconds_total": round(sum(s["seconds"] for s in res.get("steps", [])), 3)})


def export_latency(w, meta, res):
    for t in res["tx"]:
        w.add("T5-02_latency", {"scenario_id": "T5-02", "function": t["function"], "window": res["window"],
                                "tx_hash": t["tx"], "latency_s": t["seconds"], "network": "sepolia",
                                "rpc": t.get("rpc", ""), "git_commit": meta.get("git_commit") or "uncommitted",
                                "run_date": meta["run_utc"][:10], "sent_utc": t["utc"], "block_number": t["block"],
                                "blocks_waited": t["blocks_waited"], "resends": t["resends"], "status": t["status"],
                                "gas_used": t["gas_used"],
                                "effective_gas_price_gwei": t["effective_gas_price"] / 1e9,
                                "cost_eth": t["cost_wei"] / 1e18, "machine": meta["machine"]})


def main():
    w = Writer()
    for machine, scen, name, meta, res in runs():
        if scen == "T1-01":
            export_models(w, meta, res)
        elif scen == "T1-03":
            export_pool(w, meta, res)
        elif scen == "T2-03":
            export_hash(w, meta, res)
        elif scen == "T5-01":
            export_gas(w, meta, res)
        elif scen == "T4-06":
            export_t406(w, meta, res)
        elif scen == "T4-10":
            export_oracle(w, meta, res)
        elif scen == "T4-08" and name == "mutation":
            export_mutation(w, meta, res)
        elif scen == "T3-T4" and "cases" in res:
            export_tests(w, meta, res, name)
        elif scen == "T6-01":
            export_backtest(w, meta, res, int(name.replace("run", "").split("_")[0]))
        elif scen == "T6-02":
            export_flow(w, meta, res, "T6-02", name)
        elif scen == "T6-03" and name.endswith("_finish"):
            export_flow(w, meta, {"status": f"{res['repaid_status']}/{res['defaults_status']}",
                                  "difference_wei": res["difference_wei"], "audit_right_salt":
                                  {"consistent": res["repaid_audit"]["consistent"] and res["defaults_audit"]["consistent"]},
                                  "audit_wrong_salt": res["repaid_audit_wrong_salt"], "passed": res["passed"],
                                  "network": "sepolia"}, "T6-03", name)
        elif scen == "T5-02" and name.startswith("latency"):
            export_latency(w, meta, res)
        # fuzz action counts and JUnit XML files are copied as they are
    for mdir in sorted(LOGS.glob("*")):
        if _exported(mdir):
            for x in sorted((mdir / "T3-T4").glob("fuzz_action_counts*.json")):
                for k, v in json.loads(x.read_text()).items():
                    w.add("T4-08_fuzz_actions", {"scenario_id": "T4-08", "config_id": config_id("T4-08"),
                                                 "machine": mdir.name, "file": x.name, "action": k,
                                                 "successful_calls": v})
    w.close()
    for mdir in sorted(LOGS.glob("*")):
        if _exported(mdir):
            for x in (mdir / "T3-T4").glob("*.xml"):
                dst = RAW / f"T3_T4_{x.stem}_{mdir.name}.xml"
                shutil.copy(x, dst)
                print("copied", dst.relative_to(ROOT))

if __name__ == "__main__":
    main()

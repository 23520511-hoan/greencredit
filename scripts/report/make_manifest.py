"""
Write results/RESULTS_MANIFEST.csv: one row per table, figure or key number used in the slides or the report,
with its source raw file, the command that builds it, the commit and run date of the source data.

Run from the repository root:  python scripts/report/make_manifest.py      (part of `make results`)
"""
import csv
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
TAB = "python scripts/report/make_tables.py"
FIG = "python scripts/report/make_paper_figures.py"
# result_id, type, file, scenario, hypothesis, source raw file(s), command, slide, paper use, note
ROWS = [
    ("R1", "table", "results/tables/Tab_T1-01_main.csv", "T1-01", "H1", "T1-01_runs.csv", TAB, "2, 7", "Table 2", "paired difference, Holm"),
    ("R2", "figure", "results/figures/Fig_T1-01_auc_by_method.pdf", "T1-01", "H1", "T1-01_runs.csv", FIG, "7", "Fig. 2", ""),
    ("R3", "figure", "results/figures/Fig_T1-02_calibration.pdf", "T1-02", "H2", "T1-02_calibration.csv", FIG, "8", "Fig. 3a", "review item"),
    ("R4", "figure", "results/figures/Fig_T1-03_pool_return.pdf", "T1-03", "H3", "T1-03_runs.csv", FIG, "9", "Fig. 3b", ""),
    ("R5", "table", "results/tables/Tab_T1-03_pool.csv; results/tables/Tab_T7-01_correlation.csv", "T1-03, T7-01", "H3, H8",
     "T1-03_runs.csv; T1-03_backtest.csv; T7-01_runs.csv", TAB, "2, 9", "Table 3", ""),
    ("R6", "figure", "results/figures/Fig_T2-02_break_even.pdf", "T2-02", "H3", "T2-02_runs.csv", FIG, "9", "Fig. 4a", ""),
    ("R7", "figure", "results/figures/Fig_T7-01_ploss_vs_rho.pdf", "T7-01", "H8", "T7-01_runs.csv", FIG, "12", "Fig. 4b", ""),
    ("R8", "figure", "results/figures/Fig_T5-01_gas_by_function.pdf; results/tables/Tab_T5-01_gas.csv", "T5-01", "H6",
     "T5-01_gas.csv", f"{FIG}; {TAB}", "10", "Fig. 5", ""),
    ("R9", "table", "results/tables/Tab_T3_T4_tests.csv; results/tables/Tab_T4-08_mutation.csv; results/tables/Tab_T4-06_stale_value.csv",
     "T3, T4", "H5", "T3_T4_tests.csv; T4-08_mutation.csv; T4-06_runs.csv", TAB, "11", "Table 4", ""),
    ("R10", "figure", "results/figures/Fig_T4-06_stale_value.pdf", "T4-06", "H5", "T4-06_runs.csv", FIG, "-", "-", "not shown; numbers in R9"),
    ("R11", "figure", "results/figures/Fig_T4-10_designs.pdf", "T4-10", "-", "T4-10_attacks.csv; T4-10_gas.csv", FIG, "-", "-", "not shown; table R12 used"),
    ("R12", "table", "results/tables/Tab_T4-10_designs.csv", "T4-10", "-", "T4-10_attacks.csv; T4-10_gas.csv", TAB, "2, 11", "Table 5", "added scenario"),
    ("R13", "table", "results/tables/Tab_H_verdicts.csv", "all", "H1-H9", "all raw files", TAB, "2, 13", "Table 6", ""),
    ("R14", "number", "results/tables/Tab_T1-02_policy.csv (xgboost_tiers)", "T1-02", "H2", "T1-02_runs.csv", TAB, "8", "Abstract, Sect. 5.1", "9.84% default, 83% approval"),
    ("R15", "number", "results/tables/Tab_T6-01_backtest.csv", "T6-01", "H4", "T6-01_runs.csv", TAB, "12", "Abstract, Sect. 5.5", "0 wei, 3/3 runs"),
    ("R16", "table", "results/tables/Tab_T2-03_pipeline.csv; results/tables/Tab_T2-03_dictionary.csv", "T2-03", "H9",
     "T2-03_pipeline.csv; T2-03_dictionary.csv", TAB, "10", "Table 6 (H9)", ""),
    ("R17", "table", "results/tables/Tab_T7-02_subgroups.csv", "T7-02", "H2", "T7-02_runs.csv", TAB, "12", "Sect. 5.5", ""),
    ("R18", "table", "results/tables/Tab_T5-01_sync.csv; results/tables/Tab_T5-01_complete_loan.csv", "T5-01", "H6", "T5-01_sync.csv; T5-01_gas.csv",
     TAB, "10", "Sect. 5.3", ""),
    ("R19", "table", "results/tables/Tab_T2-01_class_weights.csv", "T2-01", "H1", "T2-01_runs.csv", TAB, "-", "Sect. 5.2", ""),
    ("R20", "figure", "results/figures/Fig_method_workflow.pdf", "-", "-", "-", FIG, "4", "Fig. 1", "drawn by script"),
    ("R21", "table", "results/tables/Tab_T6-02_runs.csv", "T6-02", "H4", "T6-02_runs.csv", TAB, "12", "Sect. 5.5", "in-memory chain"),
    ("R22", "table", "results/tables/Tab_T4-08_fuzz_actions.csv", "T4-08", "H5", "T4-08_fuzz_actions.csv", TAB, "11", "Table 4", ""),
    ("R23", "table", "results/tables/Tab_T5-02_latency.csv", "T5-02", "H7", "T5-02_latency.csv", "python scripts/report/aggregate.py latency results/raw/T5-02_latency.csv; " + TAB,
     "2, 10, 13", "Sect. 5.4, Table 6 (H7)", "windows 1 and 2 (03/12); Week 5 report used window 1 only"),
]


def src_info(raw_files):
    commits, dates, codes = set(), set(), set()
    for f in raw_files.split("; "):
        p = ROOT / "results" / "raw" / f
        if p.exists():
            df = pd.read_csv(p, nrows=50000, keep_default_na=False)
            if "git_commit" in df:
                commits |= set(df["git_commit"].astype(str))
            if "run_date" in df:
                dates |= set(df["run_date"].astype(str))
            if "code_sha256" in df:
                codes |= set(df["code_sha256"].astype(str))
    # runs made outside a Git checkout: point to the frozen code by its hash (same content as tag m2-freeze)
    commits = {c if c != "uncommitted" else "code " + "/".join(sorted(codes)) + " (= m2-freeze)" for c in commits}
    return ";".join(sorted(commits)), ";".join(sorted(dates))


def main():
    out = ROOT / "results" / "RESULTS_MANIFEST.csv"
    with open(out, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["result_id", "type", "file", "scenario_id", "hypothesis", "source_data", "script_command", "git_commit",
                    "run_date", "slide_no", "paper_use", "note"])
        for rid, typ, file, sc, hyp, raw, cmd, slide, paper, note in ROWS:
            commit, date = src_info(raw) if raw not in ("-", "all raw files") else ("", "")
            src = "; ".join(f"results/raw/{r}" for r in raw.split("; ")) if raw not in ("-", "all raw files") else raw
            w.writerow([rid, typ, file, sc, hyp, src, cmd, commit, date, slide, paper, note])
    print(f"wrote {out.relative_to(ROOT)} ({len(ROWS)} rows)")


if __name__ == "__main__":
    main()

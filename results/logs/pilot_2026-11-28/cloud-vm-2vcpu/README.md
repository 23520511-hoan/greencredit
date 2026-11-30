# Week 5 results: cloud VM (2 vCPU Intel Xeon 2.3 GHz, 8 GB, Linux), 28 Nov 2026 (UTC+7)

Every `*.json` has a `meta` block (run date, machine, OS, CPU, Python and package versions, command, configuration)
and a `result` block. Logs are in `logs/`; figures of the report in `figures/`.

| Folder | Scenario | Content |
| --- | --- | --- |
| `T1-01/` | T1-01, T1-02, T2-01, T7-02, calibration | 5 training seeds; per-seed test PDs (`test_pd_seed*.csv`) |
| `T1-03/` | T1-03, T2-02, T7-01, bootstrap for H3 | pool return, sensitivity, correlated defaults |
| `T2-03/` | T2-03 (H9) | manifest vs file hash; dictionary attack on 20 records |
| `T3-T4/` | T3, T4-01..09, T4-08 | JUnit XML and per-scenario summary; fuzz action counts |
| `T4-06/` | T4-06 | Week 4 vs Week 5 contract, registered inputs |
| `T4-08/` | mutation check | 5 injected bugs, unit tests and thorough fuzz |
| `T5-01/` | T5-01 (H6) | gas by pool size, Week 4 baseline, sync-loop cost |
| `T6-01/` | T6-01 (H4) | 3 fresh back-test runs |
| `T6-02/` | T6-02 | 3 runs of the DApp flow on the in-memory chain |

Failed or superseded attempts are kept, not deleted:
- `logs/T5-01_gas_failed_first_attempt.log`: the script crashed in its last part (time travel by 0 days); fixed and rerun.
- `logs/T4-08_fuzz_before_coverage_fix.log`, `T3-T4/*_before_coverage_fix.*`: the thorough fuzz with the Week 4 action design;
  it passed, but action counts showed that almost no loan was approved or repaid, so the fuzzer was improved.
- `logs/T4-08_fuzz_failed_account_balance.log`: the improved fuzzer ran a test account out of ETH after 189 runs
  (test-harness problem, not a contract failure); fixed by topping up from spare test accounts and rerun.
- `logs/T4-08_mutation_quickfuzz_first_attempt.log`: first mutation run with the quick fuzz profile and a mutant
  (M4) that did not compile; superseded by `T4-08/mutation.json`.

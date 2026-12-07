# Response to the Week 5 feedback (received 07/12/2026)

Section numbers refer to the final report (`v2.0-final`). New analyses E0–E6 are exploratory (designed after the
review) and logged in `results/DEVIATIONS.md` rows 22–25.

| # | Comment | What we changed | Evidence |
|---|---------|-----------------|----------|
| 1 | The data set has no time column, so no temporal validation is possible | Stated as a limit (Sect. 7); the course report keeps the current data. For the paper track we audited Lending Club (2,260,668 loans × 151 columns, issue years 2007–2018): matured 36-month test cohorts 2014 (162,570) and 2015 (283,026), default rate 12.3% → 14.9% from 2013 to 2015, loss given default ≈ 0.89, first estimate of the default correlation ρ = 0.012 [0.005, 0.022] | `e0/bao_cao_khao_sat.md`, `e0/*.csv`, report Sect. 5.4, 6, 7 |
| 2 | XGBoost vs. LR is not a contribution | Removed from the contributions; reported as a check with its full uncertainty (Sect. 1, 5.1) | Report Sect. 1 |
| 3 | Uncertainty is underestimated (5 training seeds on one split) | E2: DeLong test on the test set (ΔAUC 0.092, 95% CI 0.082–0.102), paired bootstrap B = 2,000 (same interval), five random splits (0.089, SD 0.005). The CI is about 8× wider than the training-seed CI; H1 still holds | `analysis/final/e2_uncertainty.py`, `results/tables/final/Tab_E2_uncertainty.csv`, report Table 1 |
| 4 | "Recalibrated" table changes the policy, not the model; optimise the policy | Renamed "adjusted lending policy" (P2). E1: calibration (Platt, isotonic) and how it changes break-even pricing. E3: six policies on the same scores, incl. a search under a tail-risk limit P(R<0) ≤ 5% (P4: collateral 35.7% → 21.0%, return 6.26% → 9.65%, paired CI of the difference 2.99–3.78 pp) and the degenerate unconstrained maximum (every tier at 80% / 25%) | `analysis/final/e1_calibration.py`, `e3_policy.py`, report Sect. 3.2, 5.2, 5.3, Tables 2–3, Fig. 2 |
| 5 | Drop ESG from the contributions; no "green lending" claim | ESG removed from contributions, title and analyses; the `esgGroup` field stays in the frozen contract and is described as a legacy field (effect on return 0.011 pp) | Report title, Sect. 1, 3.4 |
| 6 | Strategic default and the identity assumption | Assumptions A1–A3 stated (Sect. 3.5). E5: share of good borrowers who default when 1 + r − c > π. With 10% such borrowers P2 needs π ≥ 0.9, P4 π = 1.0, the 80%-collateral policy P4b π ≥ 0.4 | `analysis/final/e4_e5_limits.py`, report Sect. 3.5, 5.4, Fig. 3b |
| 7 | Loss given default and collateral price risk | Return formula generalised with a liquidation discount h and a collateral price change s (Eq. 1). E4: at h = 30%, s = −50% P2 falls to 2.85%, P4b to 0.21%, P4 only to 8.49% | Report Eq. 1, Sect. 5.4, Fig. 3a |
| 8 | The attack matrix is an acceptance test; one table | T3/T4 cases, attacks A1–A8, the four delivery designs and T6 runs merged into one acceptance table | Report Table 5 |
| 9 | Sepolia window 2; official source for the Glamsterdam gas repricing; subgroups as a fairness analysis | Window 2 and T6-03 finished (H7, H4 supported on Sepolia). EIP-7773 (Sepolia activation 2026-10-06) and EIP-8037 cited. E6: approval of repayers, calibration and terms per age group and loan purpose; trade-off between calibration within groups and equal opportunity discussed | `results/tables/Tab_T5-02_latency.csv`, `Tab_T6-03_runs.csv`, `analysis/final/e6_fairness.py`, report Sect. 4, 5.5, 5.6, Table 4 |

Reproduce all E-results: `bash analysis/final/run_all.sh` (about 10 minutes on 2 vCPU; needs `data/credit_risk_dataset.csv`).

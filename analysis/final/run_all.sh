#!/usr/bin/env bash
# Final report analyses E0-E7 in order, then their tables and figures (about 45 minutes on 2 vCPU).
# Run from the repository root in the app environment:  bash analysis/final/run_all.sh
set -euo pipefail
cd "$(dirname "$0")"
export GC_THREADS="${GC_THREADS:-2}"
python fit.py
python e1_calibration.py
python e2_uncertainty.py
python e3_policy.py
python e4_e5_limits.py
python e6_fairness.py
python e7_onchain_p4.py
python make_report.py

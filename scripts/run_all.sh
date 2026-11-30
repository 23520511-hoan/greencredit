#!/usr/bin/env bash
# Week 5: run every registered experiment that does not need Sepolia, on this machine, then rebuild
# results/raw/, every table and every figure.
#   run outputs (JSON with run date, machine, versions, commit, code hash, config):  results/logs/<machine>/<scenario>/
#   console logs:                                                                   results/logs/<machine>/console/
# Nothing written by another machine is overwritten.
#
#   export GC_MACHINE=laptop-dai            # short name of this machine (no spaces)
#   export APE_ENV=~/greencredit-ape        # contract environment (requirements-chain.txt)
#   export APP_ENV=~/greencredit-app        # app environment (requirements-app.txt + requirements-results.txt)
#   bash scripts/run_all.sh                 # full run: about 3 h on 2 cores (two jobs run in parallel)
#   bash scripts/run_all.sh --quick         # smoke run, about 30 min (NOT the registered numbers of runs)
#
# Needs data/credit_risk_dataset.csv (see data/README.md). Sepolia (T5-02, T6-03): scripts/sepolia_run.py.
# Local Geth (T6-02): start `geth --dev ...`, run `ape run geth_demo_setup ...`, then
#   $APP_ENV/bin/python scripts/t6_flow.py --rpc http://127.0.0.1:8545 --run 1   (fresh setup before each run)
set -uo pipefail
cd "$(dirname "$0")/.."
QUICK=0; [[ "${1:-}" == "--quick" ]] && QUICK=1
: "${GC_MACHINE:=$(hostname)}"; export GC_MACHINE
: "${APE_ENV:=$HOME/greencredit-ape}"; : "${APP_ENV:=$HOME/greencredit-app}"
APE="$APE_ENV/bin"; APP="$APP_ENV/bin"
OUT="results/logs/$GC_MACHINE"; LOG="$OUT/console"; mkdir -p "$LOG" "$OUT/T3-T4"
test -f data/credit_risk_dataset.csv || { echo "data/credit_risk_dataset.csv missing (see data/README.md)"; exit 1; }
export PATH="$APP:$PATH"      # vyper CLI for the eth-tester scripts
export GC_THREADS=1           # two jobs run in parallel below: one XGBoost thread each

step() {            # step <name> <command...>: run, time and log one experiment; failures are logged, not hidden
  local name=$1; shift
  local t0=$SECONDS
  echo "== $(date '+%F %T') start $name"
  if "$@" > "$LOG/$name.log" 2>&1; then echo "   ok $name ($((SECONDS - t0)) s)" | tee -a "$LOG/steps.txt"
  else echo "   FAILED $name ($((SECONDS - t0)) s), see $LOG/$name.log" | tee -a "$LOG/steps.txt"; fi
}

{ echo "machine: $GC_MACHINE"; date -u '+start: %FT%TZ'; uname -a; nproc; free -g 2>/dev/null | head -2
  git rev-parse --short=7 HEAD 2>/dev/null; "$APP/python" analysis/week5/runmeta.py
  "$APE/python" --version; "$APE/ape" --version
  "$APP/python" -c "import xgboost,sklearn,numpy;print(xgboost.__version__,sklearn.__version__,numpy.__version__)"
} > "$LOG/environment.txt" 2>&1

# job 1: contract side (Ape) and the long back-tests
job_chain() {
  step contract_compile "$APE/ape" compile --force
  step T3-T4_unit_tests "$APE/ape" test -q --junitxml "$OUT/T3-T4/unit_tests.xml" --ignore=tests/test_invariants.py
  step T3-T4_summary "$APP/python" analysis/week5/summarise_tests.py "$OUT/T3-T4/unit_tests.xml" unit_tests
  if [[ $QUICK == 1 ]]; then
    step T4-08_fuzz_quick env FUZZ_STATS="$OUT/T3-T4/fuzz_action_counts_quick.json" "$APE/ape" test -q tests/test_invariants.py
  else
    step T4-08_fuzz_thorough env FUZZ=thorough FUZZ_STATS="$OUT/T3-T4/fuzz_action_counts.json" \
      "$APE/ape" test -q tests/test_invariants.py --junitxml "$OUT/T3-T4/fuzz_thorough.xml"
    step T4-08_fuzz_summary "$APP/python" analysis/week5/summarise_tests.py "$OUT/T3-T4/fuzz_thorough.xml" fuzz_thorough
    step T4-08_mutation env PATH="$APE:$PATH" "$APE/python" analysis/week5/mutation.py
  fi
  step T6-01_backtest_run1 "$APP/python" analysis/onchain_backtest.py --run 1
  [[ $QUICK == 1 ]] || step T6-01_backtest_run2 "$APP/python" analysis/onchain_backtest.py --run 2
}

# job 2: models, pool, hashing, gas, end-to-end flows
job_analysis() {
  step app_tests "$APP/python" -m pytest -q scoring app
  if [[ $QUICK == 1 ]]; then step T1-01_models "$APP/python" analysis/week5/exp_models.py --seeds 0 1
  else step T1-01_models "$APP/python" analysis/week5/exp_models.py; fi
  step T1-03_pool "$APP/python" analysis/week5/exp_pool.py
  step T4-06_stale_value "$APP/python" analysis/week5/exp_t406.py
  step T4-10_oracle_designs "$APP/python" analysis/week5/exp_oracle_designs.py
  for i in 1 2 3; do step "T6-02_memory_run$i" "$APP/python" scripts/t6_flow.py --memory --run "$i"; done
  if [[ $QUICK == 1 ]]; then
    step T2-03_hash "$APP/python" analysis/week5/exp_hash.py --records 2 --workers 1
    step T5-01_gas "$APP/python" analysis/week5/exp_gas.py --sizes 1 100 --baseline-sizes 1
  else
    step T2-03_hash "$APP/python" analysis/week5/exp_hash.py --workers 1
    step T5-01_gas "$APP/python" analysis/week5/exp_gas.py
    step T6-01_backtest_run3 "$APP/python" analysis/onchain_backtest.py --run 3
  fi
}

job_chain & P1=$!
job_analysis & P2=$!
wait $P1 $P2

step export_raw "$APP/python" scripts/report/export_raw.py
step make_results make -s results PY="$APP/python"
date -u '+end: %FT%TZ' >> "$LOG/environment.txt"
echo "done: run outputs in $OUT, raw files in results/raw, tables and figures in results/tables and results/figures."
echo "Compare with another machine:  $APP/python analysis/week5/compare_machines.py <machine A> $GC_MACHINE"

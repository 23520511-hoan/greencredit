#!/usr/bin/env bash
# Everything still open for the final report that needs a team machine, in one command (WSL / Ubuntu):
#   1. two Python environments with exactly the package versions of the cloud-VM runs (tools/env/*-lock.txt)
#   2. T6-02 on a local Geth node (geth --dev): 3 fresh runs        -> results/logs/laptop-hoan-geth/T6-02/
#   3. the full registered rerun on this machine (scripts/run_all.sh) -> results/logs/laptop-hoan/ (not pooled)
#   4. comparison with the cloud VM (analysis/week5/compare_machines.py)
#
# From PowerShell (repository on D:):
#   wsl -d IS355 --cd /mnt/d/IS355_Project/GreenCredit -- bash tools/run_remaining.sh
# Takes about 2-3 hours; keep the window open and the laptop awake. sudo asks for the WSL password once if geth or
# make is missing. Environments go to ~/gc-envs inside WSL. Nothing on another machine's folder is overwritten.
set -uo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.local/bin:$PATH"
ENVS="$HOME/gc-envs"; APP_ENV="$ENVS/app"; APE_ENV="$ENVS/ape"
TEAM=laptop-hoan; GETH_M=laptop-hoan-geth; RPC=http://127.0.0.1:8545
mkdir -p "results/logs/$TEAM/console"
LOG="results/logs/$TEAM/console/run_remaining.log"
exec > >(tee -a "$LOG") 2>&1
say() { echo; echo "=== $(date '+%F %T') $*"; }

say "0. checks"
test -f data/credit_risk_dataset.csv || { echo "MISSING data/credit_risk_dataset.csv (Kaggle Credit Risk Dataset, see data/README.md). Copy it to D:\\IS355_Project\\GreenCredit\\data\\ and run again."; exit 1; }
command -v uv >/dev/null || { curl -LsSf https://astral.sh/uv/install.sh | sh; export PATH="$HOME/.local/bin:$PATH"; }
need=()
command -v make >/dev/null || need+=(make)
command -v geth >/dev/null || need+=(geth)
if ((${#need[@]})); then
  echo "installing: ${need[*]} (sudo password of WSL user $(whoami))"
  sudo apt-get update -qq
  [[ " ${need[*]} " == *" make "* ]] && sudo apt-get install -y -qq make
  if [[ " ${need[*]} " == *" geth "* ]]; then
    sudo apt-get install -y -qq software-properties-common && sudo add-apt-repository -y ppa:ethereum/ethereum \
      && sudo apt-get update -qq && sudo apt-get install -y -qq ethereum
  fi
fi
command -v geth >/dev/null && geth version | head -2 || echo "geth not available: step 2 will be skipped"

say "1. environments (exact versions of the cloud-VM runs)"
[[ -x "$APP_ENV/bin/python" ]] || uv venv -q --python 3.13 "$APP_ENV"
[[ -x "$APE_ENV/bin/python" ]] || uv venv -q --python 3.12 "$APE_ENV"
uv pip install -q --python "$APP_ENV/bin/python" -r tools/env/app-lock.txt || { echo "app environment failed"; exit 1; }
uv pip install -q --python "$APE_ENV/bin/python" -r tools/env/ape-lock.txt || { echo "ape environment failed"; exit 1; }
"$APP_ENV/bin/python" -c "import xgboost, sklearn, web3; print('app ok', xgboost.__version__, sklearn.__version__, web3.__version__)"
"$APE_ENV/bin/ape" --version
APP="$APP_ENV/bin/python"

say "2. T6-02 on local Geth (3 runs, fresh chain and contract each)"
if command -v geth >/dev/null; then
  for run in 1 2 3; do
    dd=$(mktemp -d /tmp/geth-dev.XXXX)
    geth --dev --datadir "$dd" --http --http.addr 127.0.0.1 --http.port 8545 --http.api eth,net,web3 \
      --verbosity 2 > "results/logs/$TEAM/console/geth_run$run.log" 2>&1 &
    GPID=$!
    for i in $(seq 1 30); do "$APP" -c "from web3 import Web3; import sys; sys.exit(0 if Web3(Web3.HTTPProvider('$RPC')).is_connected() else 1)" 2>/dev/null && break; sleep 1; done
    if GC_MACHINE=$GETH_M "$APP" tools/geth_setup.py --rpc $RPC --datadir "$dd" && GC_MACHINE=$GETH_M "$APP" scripts/t6_flow.py --rpc $RPC --run $run; then
      echo "T6-02 geth run $run: done"
    else
      echo "T6-02 geth run $run: FAILED (see output above)"
    fi
    kill $GPID 2>/dev/null; wait $GPID 2>/dev/null; rm -rf "$dd" .env.demo
  done
else
  echo "skipped (no geth)"
fi

say "3. full rerun on this machine (about 2-3 h): results/logs/$TEAM, not pooled with the main runs"
grep -q "^$TEAM " results/logs/not_exported.txt || \
  printf '%-11s full rerun of the frozen configuration on a team machine, compared with compare_machines.py, not pooled (DEVIATIONS #26)\n' "$TEAM" >> results/logs/not_exported.txt
bak=$(mktemp -d); cp -r results/figures "$bak/"
tr -d '\r' < scripts/run_all.sh > tools/.run_all_lf.sh      # same script; safe if Git checked it out with CRLF
GC_MACHINE=$TEAM APE_ENV="$APE_ENV" APP_ENV="$APP_ENV" bash tools/.run_all_lf.sh
rm -f tools/.run_all_lf.sh
rm -rf results/figures && cp -r "$bak/figures" results/figures && rm -rf "$bak"   # figures do not depend on these runs

say "4. tables with the Geth runs, comparison with the cloud VM"
"$APP" scripts/report/export_raw.py && make -s tables manifest PY="$APP"
"$APP" analysis/week5/compare_machines.py cloud-vm-2vcpu $TEAM
cat "results/logs/$TEAM/console/steps.txt"
echo; cat results/tables/Tab_T6-02_runs.csv
echo; grep -E "^H4" results/tables/Tab_H_verdicts.csv
say "done. Log: $LOG. Now in PowerShell: git status, then commit and push results/ and tools/."

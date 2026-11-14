# GreenCredit

**Blockchain-based Green Lending with ESG-Linked Terms and AI Default-Risk Scoring**
IS355 – Blockchain Technology, University of Information Technology (VNU-HCM) · Group G15 – GreenCredit

A research prototype of a green-lending platform. An off-chain XGBoost model estimates each borrower's probability of default; the result, together with a simulated ESG group, sets the collateral ratio and interest rate of a partially collateralised loan. The terms reach a Vyper smart contract only as an EIP-712 signed attestation, and the whole loan lifecycle (request, approval, repayment, liquidation) is recorded on-chain.

> ESG data is simulated (see [data/README.md](data/README.md)). The project demonstrates a mechanism; it makes no claim about real ESG impact or about a link between ESG and default risk.

## Repository structure

| Path | Content |
| --- | --- |
| `contracts/GreenLending.vy` | Lending pool and loan lifecycle (Vyper 0.4.3) |
| `tests/` | 33 contract tests (`ape test`): accepted and rejected cases |
| `scripts/signer.py` | EIP-712 score attestation (scoring service) |
| `scripts/deploy.py`, `scripts/demo_flow.py` | Deployment; end-to-end demo with gas and confirmation time |
| `notebooks/` | 01 data exploration · 02 model, tier back-test, fairness, pool stress test (run on Kaggle) |
| `app/` | Streamlit dashboard (read-only skeleton) |
| `docs/` | Related work, trust model, changes from the proposal, progress reports |
| `data/` | Dataset download instructions (CSV files are not committed) |

## Run it

### Data and model (Kaggle or Windows)
Open the notebooks on Kaggle and attach the two datasets in `data/README.md`, or locally:
```powershell
py -3.13 -m venv .venv ; .\.venv\Scripts\Activate.ps1 ; pip install -r requirements-ml.txt
```

### Smart contract (WSL Ubuntu; Ape does not run natively on Windows)
```bash
python3 -m venv ~/greencredit-ape && source ~/greencredit-ape/bin/activate
pip install -r requirements-chain.txt
ape compile
ape test                 # 33 tests
ape test --gas           # gas per function
ape run demo_flow        # one full loan on the local test chain
```
On a local Geth dev node (as in the course labs):
```bash
export GREENCREDIT_ACCOUNTS=is355_,auditor_   # admin/lender, borrower
export APE_PASSPHRASE=...                      # never commit it
ape run demo_flow --network ethereum:local:http://127.0.0.1:8545
```

### Dashboard
```bash
pip install -r requirements-app.txt
streamlit run app/app.py
```

## Current results (Week 3)

| Item | Result |
| --- | --- |
| Default model, test set | XGBoost ROC-AUC 0.903 vs logistic regression 0.811 (difference 95% CI 0.082–0.103) |
| Tier policy | Default rate of approved loans 9.9% vs 21.9% when approving all; 83% approved |
| Pool stress test | Proposal tier table: −3.4% at 1.5× defaults; recalibrated table: +2.3% |
| Contract tests | 33 passed |
| Gas (local) | deploy 2.19M · request 217k · approve with EIP-712 check 248k · repay 62k |

## Security

Never commit private keys, mnemonics, passphrases or RPC keys; pass them as environment variables. See [docs/trust_model.md](docs/trust_model.md) for what the blockchain does and does not guarantee.

## Team

| Member | Student ID | Main responsibility |
| --- | --- | --- |
| Trần Quốc Đại (Leader) | 23520219 | Smart contract, deployment, report assembly |
| Đào Huy Hoàn | 23520511 | Data, default-risk model, ESG simulation, signer, integration |
| Phạm Tấn Bách | 23520089 | Streamlit DApp, web3.py integration |
| Huỳnh Đoàn Minh Quang | 23521282 | Related work, diagrams, report writing |
| Phạm Mạnh Hùng | 23520575 | Contract tests, gas measurement, security analysis |

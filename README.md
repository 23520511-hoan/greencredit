# GreenCredit

**Blockchain-based Green Lending with ESG-Linked Terms and AI Default-Risk Scoring**
IS355 – Blockchain Technology, University of Information Technology (VNU-HCM) · Group G15 – GreenCredit

A research prototype of a green-lending platform. An off-chain machine-learning model estimates each borrower's probability of default; the result, together with a simulated ESG group, sets the collateral ratio and interest rate of a partially collateralised loan. The terms reach a Vyper smart contract only as an EIP-712 signed attestation, and the whole loan lifecycle (request, approval, repayment, liquidation) is recorded on-chain.

> ESG data is simulated (see [data/README.md](data/README.md)). The project demonstrates a mechanism; it makes no claim about real ESG impact or about a link between ESG and default risk.

## Repository structure

| Folder | Content |
| --- | --- |
| `contracts/` | `GreenLending.vy` smart contract (Vyper 0.4.3) |
| `tests/` | Contract tests (`ape test`): accepted and rejected cases |
| `scripts/` | Deployment and EIP-712 signer scripts |
| `notebooks/` | Data exploration and model notebooks (run on Kaggle) |
| `analysis/` | Pool financial-sustainability stress test |
| `app/` | Streamlit DApp |
| `data/` | Dataset download instructions (CSV files are not committed) |
| `docs/` | Progress reports and the log of changes from the proposal |

## Setup

### 1. Data and AI (Windows or Kaggle)

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-ml.txt
```

Or open the notebooks on Kaggle and attach the two datasets listed in `data/README.md`.

### 2. Smart contract (WSL Ubuntu)

Ape does not run natively on Windows; use WSL.

```bash
python3 -m venv ~/greencredit-ape
source ~/greencredit-ape/bin/activate
pip install -r requirements-chain.txt
ape plugins install vyper
ape compile
ape test
```

## Security

Never commit private keys, mnemonics, passphrases or RPC keys. Keep them in a local `.env` file, which is ignored by Git.

## Team

| Member | Student ID | Main responsibility |
| --- | --- | --- |
| Trần Quốc Đại (Leader) | 23520219 | Smart contract, deployment, report assembly |
| Đào Huy Hoàn | 23520511 | Data, default-risk model, ESG simulation, signer, integration |
| Phạm Tấn Bách | 23520089 | Streamlit DApp, web3.py integration |
| Huỳnh Đoàn Minh Quang | 23521282 | Related work, diagrams, report writing |
| Phạm Mạnh Hùng | 23520575 | Contract tests, gas measurement, security analysis |

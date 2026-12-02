"""Read-only access to a deployed GreenLending contract (used by the Streamlit app and its test)."""
import json
from pathlib import Path

import pandas as pd
from web3 import Web3

ABI = json.loads((Path(__file__).parent / "abi" / "GreenLending.json").read_text())
STATUS = {1: "REQUESTED", 2: "ACTIVE", 4: "REPAID", 8: "DEFAULTED", 16: "CANCELLED"}
TIER = {0: "-", 1: "A", 2: "B", 3: "C"}
ESG = {0: "-", 1: "Low", 2: "Medium", 3: "High"}
LOAN_FIELDS = ["borrower", "principal", "collateral", "duration", "input_hash", "tier", "esg_group",
               "rate_bps", "model_hash", "start", "due", "status"]
WEI = 10 ** 18


def contract(w3: Web3, address: str):
    return w3.eth.contract(address=Web3.to_checksum_address(address), abi=ABI)


def pool_overview(c) -> dict:
    f = c.functions
    return {"pool_value_eth": f.pool_value().call() / WEI,
            "available_liquidity_eth": f.available_liquidity().call() / WEI,
            "outstanding_principal_eth": f.total_lent().call() / WEI,
            "locked_collateral_eth": f.locked_collateral().call() / WEI,
            "loans": f.loan_count().call(), "paused": f.paused().call(), "signer": f.signer().call()}


def tier_table(c) -> pd.DataFrame:
    f = c.functions
    return pd.DataFrame([{"tier": TIER[t], "collateral_pct": f.tier_collateral_bps(t).call() / 100,
                          "base_rate_pct": f.tier_rate_bps(t).call() / 100} for t in (1, 2, 3)])


def loans(c) -> pd.DataFrame:
    rows = []
    for i in range(c.functions.loan_count().call()):
        loan = dict(zip(LOAN_FIELDS, c.functions.loans(i).call()))
        rows.append({"loan_id": i, "borrower": loan["borrower"], "principal_eth": loan["principal"] / WEI,
                     "collateral_eth": loan["collateral"] / WEI, "tier": TIER[loan["tier"]],
                     "esg_group": ESG[loan["esg_group"]], "rate_pct": loan["rate_bps"] / 100,
                     "status": STATUS.get(loan["status"], str(loan["status"])),
                     "model_hash": "0x" + loan["model_hash"].hex()[:12] + "..."})
    return pd.DataFrame(rows)


def approvals(c) -> pd.DataFrame:
    logs = c.events.LoanApproved.get_logs(from_block=0)
    return pd.DataFrame([{"block": e.blockNumber, "loan_id": e.args.loan_id, "tier": TIER[e.args.tier],
                          "esg_group": ESG[e.args.esg_group], "rate_pct": e.args.rate_bps / 100,
                          "tx": e.transactionHash.hex()} for e in logs])

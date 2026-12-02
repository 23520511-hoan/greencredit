"""Check app/chain.py against a contract deployed on an in-memory chain (eth-tester).  Run: pytest app/"""
import json
import subprocess
import sys
from pathlib import Path

from eth_account import Account
from web3 import EthereumTesterProvider, Web3

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parents[1]))
import chain  # noqa: E402
from scripts.signer import sign_attestation  # noqa: E402

ROOT = Path(__file__).parents[1]


def test_dashboard_reads_a_full_loan():
    bytecode = subprocess.check_output(["vyper", "-f", "bytecode", str(ROOT / "contracts/GreenLending.vy")]).decode().strip()
    w3 = Web3(EthereumTesterProvider())
    admin, borrower = w3.eth.accounts[:2]
    key = "0x" + "a1" * 32
    signer = Account.from_key(key).address
    tx = w3.eth.contract(abi=chain.ABI, bytecode=bytecode).constructor(signer).transact({"from": admin})
    c = chain.contract(w3, w3.eth.get_transaction_receipt(tx).contractAddress)
    c.functions.deposit().transact({"from": admin, "value": 5 * 10 ** 18})
    c.functions.request_loan(10 ** 18, 30 * 86400, b"\x11" * 32).transact({"from": borrower, "value": 3 * 10 ** 17})
    expiry = w3.eth.get_block("latest").timestamp + 3600
    att = sign_attestation(key, chain_id=w3.eth.chain_id, contract=c.address, borrower=borrower, loan_id=0,
                           principal=10 ** 18, duration=30 * 86400, tier=1,
                           esg_group=2, model_hash=b"\x22" * 32, input_hash=b"\x11" * 32, nonce=1, expiry=expiry)
    c.functions.approve_loan(0, 1, 2, b"\x22" * 32, 1, expiry, att["v"], att["r"], att["s"]).transact({"from": borrower})

    ov = chain.pool_overview(c)
    assert ov["loans"] == 1 and ov["outstanding_principal_eth"] == 1.0
    assert list(chain.tier_table(c)["base_rate_pct"]) == [7.0, 20.0, 20.0]
    loans = chain.loans(c)
    assert loans.loc[0, "status"] == "ACTIVE" and loans.loc[0, "rate_pct"] == 7.0
    assert chain.approvals(c).loc[0, "tier"] == "A"

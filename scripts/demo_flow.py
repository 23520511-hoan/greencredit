"""
End-to-end demo of one loan: deploy -> deposit -> request -> sign attestation -> approve -> repay.
Prints gas used and confirmation time per step and saves them to outputs/gas_<network>.csv.

Local test chain:   ape run demo_flow
Local Geth node:    export GREENCREDIT_ACCOUNTS=is355_,auditor_ ; export APE_PASSPHRASE=... ;
                    ape run demo_flow --network ethereum:local:http://127.0.0.1:8545
Secrets come only from environment variables; nothing is hard-coded.
"""
import csv
import os
import sys
import time
from pathlib import Path

from ape import accounts, chain, networks, project
from ape.exceptions import ContractLogicError
from eth_account import Account

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.signer import ESG_CODES, TIER_CODES, hash_input_record, principal_wei, sign_attestation  # noqa: E402

ETH = 10 ** 18
MODEL_HASH = os.environ.get("MODEL_HASH", "0xb2b115b324869208a26bc20908be27225d4d2b2c89f2fdaee6d26189a78989e4")


def load_roles():
    names = os.environ.get("GREENCREDIT_ACCOUNTS")
    if not names:
        return accounts.test_accounts[0], accounts.test_accounts[1]
    admin, borrower = (accounts.load(n.strip()) for n in names.split(","))
    for a in (admin, borrower):
        a.set_autosign(True, passphrase=os.environ["APE_PASSPHRASE"])
    return admin, borrower


def timed(label, rows, fn, *args, **kwargs):
    t0 = time.perf_counter()
    result = fn(*args, **kwargs)
    meta = getattr(result, "creation_metadata", None)
    receipt = meta.receipt if meta is not None else result
    rows.append({"step": label, "gas_used": receipt.gas_used,
                 "confirm_seconds": round(time.perf_counter() - t0, 3), "tx": receipt.txn_hash})
    print(f"{label:<14} gas {receipt.gas_used:>8,}   {rows[-1]['confirm_seconds']:.3f} s")
    return result


def main():
    admin, borrower = load_roles()
    key = os.environ.get("SIGNER_PRIVATE_KEY") or Account.create().key.hex()
    signer = Account.from_key(key)
    net = networks.provider.network.name
    print(f"Network: {net} | admin/lender {admin.address} | borrower {borrower.address} | signer {signer.address}\n")

    rows = []
    lending = timed("deploy", rows, admin.deploy, project.GreenLending, signer.address)
    timed("deposit", rows, lending.deposit, sender=admin, value=2 * ETH)

    record = {"applicant": "demo-001", "loan_amnt": 5000, "loan_intent": "EDUCATION"}   # stays off-chain
    input_hash = hash_input_record(record)
    principal = principal_wei(record)                       # 5,000 USD -> 0.5 ETH at 1 ETH = 10,000 USD
    timed("request_loan", rows, lending.request_loan, principal, 30 * 86400, input_hash,
          sender=borrower, value=ETH * 15 // 100)
    loan_id = lending.loan_count() - 1

    expiry = chain.blocks.head.timestamp + 3600
    att = sign_attestation(key, chain_id=chain.chain_id, contract=lending.address, borrower=borrower.address,
                           loan_id=loan_id, principal=principal, duration=30 * 86400, tier=TIER_CODES["A"], esg_group=ESG_CODES["Low"],
                           model_hash=MODEL_HASH, input_hash=input_hash, nonce=1, expiry=expiry)
    args = (loan_id, TIER_CODES["A"], ESG_CODES["Low"], MODEL_HASH, 1, expiry, att["v"], att["r"], att["s"])
    timed("approve_loan", rows, lending.approve_loan, *args, sender=borrower)
    print(f"  rate {lending.loans(loan_id).rate_bps / 100:.2f}% (tier A 7% - 1 pp Low ESG)")

    try:
        lending.approve_loan(*args, sender=borrower)
    except ContractLogicError as e:
        print(f"  replay of the same attestation rejected: {e}")

    due = lending.amount_due(loan_id)
    timed("repay_loan", rows, lending.repay_loan, loan_id, sender=borrower, value=due)
    print(f"\nContract {lending.address} | loan status {lending.loans(loan_id).status} (4 = REPAID) "
          f"| pool value {lending.pool_value() / ETH:.6f} ETH")

    out = ROOT / "outputs"
    out.mkdir(exist_ok=True)
    with open(out / f"gas_{net}.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)
    print(f"Saved outputs/gas_{net}.csv")

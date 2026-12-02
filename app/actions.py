"""
Write actions on a GreenLending contract with web3.py, plus the audit check.
Every action signs with the caller's private key (local development chains only) and
returns the transaction receipt, so the app can show gas used and confirmation time.
"""
import time
from dataclasses import dataclass

from eth_account import Account
from web3 import Web3

from chain import LOAN_FIELDS, WEI

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.signer import WEI_PER_USD, hash_input_record, principal_wei  # noqa: E402


@dataclass
class TxResult:
    tx_hash: str
    gas_used: int
    seconds: float
    status: int


def send(w3: Web3, fn, key: str, value_wei: int = 0) -> TxResult:
    acct = Account.from_key(key)
    tx = fn.build_transaction({"from": acct.address, "value": value_wei,
                               "nonce": w3.eth.get_transaction_count(acct.address),
                               "chainId": w3.eth.chain_id})
    signed = acct.sign_transaction(tx)
    t0 = time.perf_counter()
    h = w3.eth.send_raw_transaction(signed.raw_transaction)
    r = w3.eth.wait_for_transaction_receipt(h, timeout=120)
    return TxResult("0x" + h.hex().removeprefix("0x"), r.gasUsed, round(time.perf_counter() - t0, 3), r.status)


def eth(x: float) -> int:
    return int(round(x * WEI))


# ------------------------------------------------------------- lender
def deposit(w3, c, key, amount_eth):
    return send(w3, c.functions.deposit(), key, eth(amount_eth))


def withdraw(w3, c, key, shares):
    return send(w3, c.functions.withdraw(int(shares)), key)


def liquidate(w3, c, key, loan_id):
    return send(w3, c.functions.liquidate_loan(int(loan_id)), key)


# ------------------------------------------------------------- borrower
def loan_eth(record) -> float:
    """Loan size in ETH implied by the application (demo rate 1 ETH = 10,000 USD)."""
    return principal_wei(record) / WEI


def request_loan(w3, c, key, days, collateral_eth, record):
    """Only the hash of the application record goes on-chain. The principal is the application's
    loan amount: the scoring service refuses to sign any other principal."""
    input_hash = hash_input_record(record)
    loan_id = c.functions.loan_count().call()
    res = send(w3, c.functions.request_loan(principal_wei(record), int(days * 86400), input_hash), key,
               eth(collateral_eth))
    return loan_id, res


def score_and_sign(w3, c, svc, key, loan_id, record, esg_score, expiry=None):
    """Read the on-chain request and let the service sign exactly that principal and duration."""
    loan = dict(zip(LOAN_FIELDS, c.functions.loans(int(loan_id)).call()))
    return svc.decide(record, esg_score, borrower=Account.from_key(key).address, loan_id=int(loan_id),
                      principal=loan["principal"], duration=loan["duration"], contract=c.address,
                      chain_id=w3.eth.chain_id, expiry=expiry)


def approve(w3, c, key, loan_id, decision):
    a = decision.attestation
    fn = c.functions.approve_loan(int(loan_id), decision.tier, decision.esg_group, bytes.fromhex(decision.model_hash[2:]),
                                  a["nonce"], a["expiry"], a["v"], a["r"], a["s"])
    return send(w3, fn, key)


def repay(w3, c, key, loan_id):
    due = c.functions.amount_due(int(loan_id)).call()
    return send(w3, c.functions.repay_loan(int(loan_id)), key, due)


def cancel(w3, c, key, loan_id):
    return send(w3, c.functions.cancel_request(int(loan_id)), key)


# ------------------------------------------------------------- admin
def set_paused(w3, c, key, state: bool):
    return send(w3, c.functions.set_paused(bool(state)), key)


def set_tier(w3, c, key, tier, collateral_pct, rate_pct):
    return send(w3, c.functions.set_tier(int(tier), int(round(collateral_pct * 100)), int(round(rate_pct * 100))), key)


# ------------------------------------------------------------- audit
def audit(c, loan_id, record, service) -> dict:
    """Re-run the published model on the borrower's record and compare with what is on-chain."""
    loan = dict(zip(LOAN_FIELDS, c.functions.loans(int(loan_id)).call()))
    pd_ = service.predict_pd(record)
    tier = service.tier(pd_)
    checks = {
        "input_hash_matches": loan["input_hash"] == hash_input_record(record),
        "model_hash_matches": "0x" + loan["model_hash"].hex() == service.model_hash,
        "tier_matches": loan["tier"] == tier,
    }
    return {"recomputed_pd": round(pd_, 4), "recomputed_tier": tier, "onchain_tier": loan["tier"],
            **checks, "consistent": all(checks.values())}

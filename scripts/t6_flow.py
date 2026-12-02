"""
T6-02: the DApp borrower flow, end to end, through the same functions the Streamlit buttons call
(app/actions.py): deposit -> score -> request -> sign + approve -> repay -> audit (right salt, wrong salt).
Checks the pool value against the off-chain calculation to the wei and saves the result with run metadata.

  In-memory chain (no node needed):   python scripts/t6_flow.py --memory --run 1
  Local Geth (after `ape run geth_demo_setup`, which writes .env.demo):
                                      python scripts/t6_flow.py --rpc http://127.0.0.1:8545 --run 1
Every run deploys nothing new on Geth: it uses CONTRACT_ADDRESS from .env.demo; run geth_demo_setup again
for a fresh contract before each run (fresh environment, as registered in Week 4).
"""
import argparse
import sys
import time
from pathlib import Path

from eth_account import Account
from web3 import Web3

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "app"), str(ROOT / "analysis" / "week5")]
import actions  # noqa: E402
import chain  # noqa: E402
import demo_chain  # noqa: E402
from runmeta import save  # noqa: E402
from scoring import ScoringService, new_application  # noqa: E402

APPLICANT = {"person_income": 60000, "person_emp_length": 5, "loan_amnt": 8000, "cb_person_cred_hist_length": 5,
             "person_home_ownership": "RENT", "loan_intent": "EDUCATION", "cb_person_default_on_file": "N"}
APPLICANT["loan_percent_income"] = round(APPLICANT["loan_amnt"] / APPLICANT["person_income"], 2)
DAYS, COLLATERAL_ETH, DEPOSIT_ETH, ESG_SCORE = 30, 0.4, 5.0, 15.0


def connect(args):
    if args.memory:
        w3, address = demo_chain.start()
        keys = {"lender": demo_chain.DEMO_KEYS["admin / lender"], "borrower": demo_chain.DEMO_KEYS["borrower"],
                "signer": demo_chain.SIGNER_KEY}
        return w3, chain.contract(w3, address), keys, "in-memory (eth-tester)"
    env = dict(line.split("=", 1) for line in (ROOT / ".env.demo").read_text().split() if "=" in line)
    w3 = Web3(Web3.HTTPProvider(args.rpc))
    keys = {"lender": env["ADMIN_LENDER_KEY"], "borrower": env["BORROWER_KEY"], "signer": env["SIGNER_PRIVATE_KEY"]}
    return w3, chain.contract(w3, env["CONTRACT_ADDRESS"]), keys, f"rpc {args.rpc} (chain id {w3.eth.chain_id})"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--memory", action="store_true")
    ap.add_argument("--rpc", default="http://127.0.0.1:8545")
    ap.add_argument("--run", type=int, default=1)
    args = ap.parse_args()
    w3, c, keys, net = connect(args)
    svc = ScoringService(signer_key=keys["signer"])
    record = new_application(APPLICANT)
    steps = []

    def step(name, res):
        steps.append({"step": name, "gas": res.gas_used, "seconds": res.seconds, "status": res.status})
        assert res.status == 1, name

    pv0 = c.functions.pool_value().call()
    step("deposit", actions.deposit(w3, c, keys["lender"], DEPOSIT_ETH))
    score = svc.decide(record, ESG_SCORE)
    loan_id, res = actions.request_loan(w3, c, keys["borrower"], DAYS, COLLATERAL_ETH, record)
    step("request_loan", res)
    dec = actions.score_and_sign(w3, c, svc, keys["borrower"], loan_id, record, ESG_SCORE,
                                 expiry=w3.eth.get_block("latest").timestamp + 3600)
    step("approve_loan", actions.approve(w3, c, keys["borrower"], loan_id, dec))
    loan = dict(zip(chain.LOAN_FIELDS, c.functions.loans(loan_id).call()))
    due = c.functions.amount_due(loan_id).call()
    step("repay_loan", actions.repay(w3, c, keys["borrower"], loan_id))
    status = chain.STATUS[c.functions.loans(loan_id).call()[11]]
    interest = loan["principal"] * loan["rate_bps"] * loan["duration"] // (10_000 * 365 * 86400)
    expected = pv0 + actions.eth(DEPOSIT_ETH) + interest
    pv1 = c.functions.pool_value().call()
    audit_ok = actions.audit(c, loan_id, record, svc)
    audit_bad = actions.audit(c, loan_id, {**record, "salt": "00" * 16}, svc)
    out = {"network": net, "loan_id": loan_id, "pd": round(score.pd, 4), "tier": score.tier_name,
           "esg": score.esg_name, "principal_wei": loan["principal"], "rate_bps": loan["rate_bps"],
           "amount_due_wei": due, "status": status, "pool_value_wei": pv1, "expected_pool_value_wei": expected,
           "difference_wei": pv1 - expected, "audit_right_salt": audit_ok, "audit_wrong_salt": audit_bad,
           "steps": steps,
           "passed": status == "REPAID" and pv1 == expected and audit_ok["consistent"]
           and not audit_bad["input_hash_matches"]}
    for s in steps:
        print(f"{s['step']:<13} gas {s['gas']:>8,}  {s['seconds']:.3f} s")
    print(f"status {status} | pool value diff {pv1 - expected} wei | audit {audit_ok['consistent']} | "
          f"wrong salt detected {not audit_bad['input_hash_matches']} | PASSED {out['passed']}")
    tag = "memory" if args.memory else "geth"
    save("T6-02", f"{tag}_run{args.run}", out, {"applicant": APPLICANT, "days": DAYS, "collateral_eth": COLLATERAL_ETH,
                                                "deposit_eth": DEPOSIT_ETH, "esg_score": ESG_SCORE,
                                                "started": time.strftime("%Y-%m-%d %H:%M:%S")})


if __name__ == "__main__":
    main()

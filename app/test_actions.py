"""Full DApp flow on the in-memory demo chain.  Run: pytest app/"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parents[1]))
import actions  # noqa: E402
import chain  # noqa: E402
import demo_chain  # noqa: E402
from eth_account import Account  # noqa: E402
from scoring import ScoringService, new_application  # noqa: E402

GOOD = new_application({"person_income": 85000, "person_emp_length": 8, "loan_amnt": 5000, "loan_percent_income": 0.06,
        "cb_person_cred_hist_length": 9, "person_home_ownership": "OWN", "loan_intent": "EDUCATION",
        "cb_person_default_on_file": "N"})
LENDER, BORROWER = demo_chain.DEMO_KEYS["admin / lender"], demo_chain.DEMO_KEYS["borrower"]


def setup():
    w3, address = demo_chain.start()
    return w3, chain.contract(w3, address), ScoringService(signer_key=demo_chain.SIGNER_KEY)


def test_score_request_approve_repay_and_audit():
    w3, c, svc = setup()
    assert actions.deposit(w3, c, LENDER, 10).status == 1
    loan_id, res = actions.request_loan(w3, c, BORROWER, 2, 30, 0.5, GOOD)
    assert res.status == 1
    dec = svc.decide(GOOD, 15.0, borrower=Account.from_key(BORROWER).address, loan_id=loan_id,
                     contract=c.address, chain_id=w3.eth.chain_id, expiry=w3.eth.get_block("latest").timestamp + 3600)
    assert dec.tier == 1 and dec.esg_group == 1
    assert actions.approve(w3, c, BORROWER, loan_id, dec).status == 1
    assert chain.loans(c).loc[0, "rate_pct"] == 6.0           # tier A 7% - 1 pp Low ESG
    assert actions.audit(c, loan_id, GOOD, svc)["consistent"]
    assert not actions.audit(c, loan_id, {**GOOD, "person_income": 20000}, svc)["input_hash_matches"]
    assert not actions.audit(c, loan_id, {**GOOD, "salt": "00" * 16}, svc)["input_hash_matches"]
    assert actions.repay(w3, c, BORROWER, loan_id).status == 1
    assert chain.loans(c).loc[0, "status"] == "REPAID"
    assert chain.pool_overview(c)["pool_value_eth"] > 10


def test_default_and_liquidation_after_time_travel():
    w3, c, svc = setup()
    actions.deposit(w3, c, LENDER, 10)
    loan_id, _ = actions.request_loan(w3, c, BORROWER, 1, 10, 0.5, GOOD)
    dec = svc.decide(GOOD, 30.0, borrower=Account.from_key(BORROWER).address, loan_id=loan_id,
                     contract=c.address, chain_id=w3.eth.chain_id, expiry=w3.eth.get_block("latest").timestamp + 3600)
    actions.approve(w3, c, BORROWER, loan_id, dec)
    demo_chain.time_travel(w3, 20)
    assert actions.liquidate(w3, c, LENDER, loan_id).status == 1
    assert chain.loans(c).loc[0, "status"] == "DEFAULTED"
    assert abs(chain.pool_overview(c)["pool_value_eth"] - 9.5) < 1e-9

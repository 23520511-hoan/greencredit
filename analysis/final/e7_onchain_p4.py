"""E7 (exploratory, after the Week 5 review): the tail-constrained policy P4 of E3 enforced by the contract.

The T6-01 back-test checked the contract with the adjusted policy P2 only. Here the same in-memory back-test runs with
P4 instead: the scoring service uses P4's tier edges and the admin sets P4's collateral and rate per tier with
`set_tier` (the contract code is unchanged). Every test applicant is scored by the deployed model; approved loans are
requested, approved with real EIP-712 attestations, then repaid or liquidated by their actual outcome. ESG plays no
role (every application gets the neutral group, no rate adjustment). The on-chain pool return is compared with
Eq. (1) on the same loans.

Note: the deployed model (trained with seed 42) is not the seed-0 model of E3, so approvals and return differ
somewhat from Table 3; the check here is on-chain = off-chain for P4's table.
Run (app environment, about 1 h on 2 vCPU):  python analysis/final/e7_onchain_p4.py
"""
import json
import math
import sys
import time

import pandas as pd
from eth_account import Account

from common import RESULTS, ROOT, save

sys.path[:0] = [str(ROOT), str(ROOT / "app"), str(ROOT / "analysis")]
import actions  # noqa: E402
import chain  # noqa: E402
import demo_chain  # noqa: E402
from onchain_backtest import TERM_DAYS, test_rows  # noqa: E402
from scoring import ScoringService, new_application  # noqa: E402
from scripts.signer import principal_wei  # noqa: E402

NEUTRAL_ESG = 20.0        # inside the middle ESG group: no rate adjustment
FEATS = ["person_income", "person_emp_length", "loan_amnt", "loan_percent_income", "cb_person_cred_hist_length",
         "person_home_ownership", "loan_intent", "cb_person_default_on_file"]


def main():
    limit = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else 0   # smoke test only
    p4 = {r["policy"]: r for r in json.loads((RESULTS / "E3" / "policies.json").read_text())["result"]["rows"]}["P4"]
    edges = [float(e) for e in p4["edges"]]
    bps = {i + 1: (round(p4["table"][t][0] * 10_000), round(p4["table"][t][1] * 10_000)) for i, t in enumerate("ABC")}

    rows = test_rows()
    w3, address = demo_chain.start()
    c = chain.contract(w3, address)
    svc = ScoringService(signer_key=demo_chain.SIGNER_KEY)
    svc.schema = dict(svc.schema, tier_edges=edges)
    admin = demo_chain.DEMO_KEYS["admin / lender"]
    for t, (cb, rb) in bps.items():
        actions.send(w3, c.functions.set_tier(t, cb, rb), admin)
    table = {t: (c.functions.tier_collateral_bps(t).call(), c.functions.tier_rate_bps(t).call()) for t in (1, 2, 3)}
    assert table == bps, (table, bps)

    borrower_key = "0x" + "e1" * 32
    borrower = Account.from_key(borrower_key).address
    tester = w3.provider.ethereum_tester
    w3.eth.send_transaction({"from": w3.eth.accounts[1], "to": borrower, "value": 900_000 * 10 ** 18})
    w3.eth.send_transaction({"from": w3.eth.accounts[2], "to": Account.from_key(admin).address, "value": 900_000 * 10 ** 18})

    candidates = rows.to_dict("records")[: limit or None]
    principals = [principal_wei(r) for r in candidates]
    deposit = int(sum(principals) * 1.02) + 10 ** 18
    actions.send(w3, c.functions.deposit(), admin, deposit)
    t0 = time.time()
    loans = []
    for r, principal in zip(candidates, principals):
        record = new_application({k: (None if isinstance(r[k], float) and math.isnan(r[k]) else r[k]) for k in FEATS})
        tier = svc.tier(svc.predict_pd(record))
        if tier == 0:
            continue
        coll = -(-principal * table[tier][0] // 10_000)
        loan_id = c.functions.loan_count().call()
        actions.send(w3, c.functions.request_loan(principal, TERM_DAYS * 86400, svc.decide(record, 0).input_hash),
                     borrower_key, coll)
        dec = svc.decide(record, NEUTRAL_ESG, borrower=borrower, loan_id=loan_id, principal=principal,
                         duration=TERM_DAYS * 86400, contract=c.address, chain_id=w3.eth.chain_id, nonce=loan_id + 1,
                         expiry=w3.eth.get_block("latest").timestamp + 10 ** 7)
        assert dec.tier == tier and dec.esg_group == 2
        actions.approve(w3, c, borrower_key, loan_id, dec)
        loans.append({"loan_id": loan_id, "tier": tier, "principal": principal, "collateral": coll,
                      "default": int(r["loan_status"])})
    tester.time_travel(w3.eth.get_block("latest").timestamp + (TERM_DAYS - 1) * 86400)
    for ln in loans:
        if not ln["default"]:
            actions.repay(w3, c, borrower_key, ln["loan_id"])
    tester.time_travel(w3.eth.get_block("latest").timestamp + 5 * 86400)
    for ln in loans:
        if ln["default"]:
            actions.liquidate(w3, c, admin, ln["loan_id"])

    onchain = c.functions.pool_value().call() - deposit
    offchain = 0
    for ln in loans:
        if ln["default"]:
            offchain -= ln["principal"] - ln["collateral"]
        else:
            offchain += ln["principal"] * table[ln["tier"]][1] * TERM_DAYS * 86400 // (10_000 * 365 * 86400)
    lent = sum(ln["principal"] for ln in loans)
    by_tier = pd.DataFrame(loans).groupby("tier").agg(loans=("loan_id", "count"), defaults=("default", "sum"))
    out = {"policy": "P4", "edges": edges, "table_bps": {str(k): v for k, v in bps.items()},
           "loans_scored": len(candidates), "loans_approved": len(loans),
           "approval": round(len(loans) / len(candidates), 4), "defaults": int(sum(ln["default"] for ln in loans)),
           "by_tier": {str(k): v for k, v in by_tier.to_dict(orient="index").items()},
           "mean_collateral_pct": round(sum(ln["collateral"] for ln in loans) / lent * 100, 3),
           "onchain_return_pct": round(onchain / lent * 100, 4), "offchain_return_pct": round(offchain / lent * 100, 4),
           "difference_wei": int(onchain - offchain), "onchain_profit_wei": int(onchain),
           "offchain_profit_wei": int(offchain), "lent_wei": int(lent), "seconds": round(time.time() - t0, 1)}
    print(json.dumps(out, indent=2))
    if limit:
        return
    save("E7", "onchain_p4", out, {"model": "deployed (seed 42)", "esg": "neutral group 2", "term_days": TERM_DAYS})


if __name__ == "__main__":
    main()

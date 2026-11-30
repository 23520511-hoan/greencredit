"""
End-to-end back-test on an in-memory EVM (eth-tester / py-evm).

Every approved loan of the Notebook 02 test set goes through the real contract:
scoring service -> EIP-712 attestation -> request_loan -> approve_loan -> repay_loan (repaid loans)
or liquidate_loan after due date + grace (defaulted loans, using the real outcome).
The pool return measured on-chain is compared with the off-chain formula of Notebook 02,
and gas is recorded for every transaction.

Run (app environment):  python analysis/onchain_backtest.py [--limit N]
Needs data/credit_risk_dataset.csv and NB02 test predictions (for the simulated ESG groups).
"""
import argparse
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from eth_account import Account
from sklearn.model_selection import train_test_split

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "app")]
import actions  # noqa: E402
import chain  # noqa: E402
import demo_chain  # noqa: E402
from scoring import ScoringService, new_application  # noqa: E402
from scripts.signer import principal_wei  # noqa: E402

USD_PER_ETH = 10_000          # scale: a USD 8,000 application becomes a 0.8 ETH loan
TERM_DAYS = 365               # same 1-year assumption as the stress test
ESG_SCORE = {1: 10.0, 2: 20.0, 3: 30.0}   # representative scores inside each simulated group


def test_rows():
    df = pd.read_csv(ROOT / "data" / "credit_risk_dataset.csv").drop_duplicates()
    df = df[(df["person_age"] <= 100) & (df["person_emp_length"].isna() | (df["person_emp_length"] <= 60))].reset_index(drop=True)
    idx = np.arange(len(df))
    _, tmp = train_test_split(idx, test_size=0.4, stratify=df["loan_status"], random_state=42)
    _, te = train_test_split(tmp, test_size=0.5, stratify=df.loc[tmp, "loan_status"], random_state=42)
    return df.loc[te].reset_index(drop=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--predictions", default=str(ROOT / "analysis" / "results" / "test_predictions.csv"))
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--run", type=int, default=0, help="run number (T6-01: 1-3); saves results/week5/T6-01/run<N>.json")
    args = ap.parse_args()

    rows = test_rows()
    pred = pd.read_csv(args.predictions)
    assert len(pred) == len(rows) and (pred["loan_amnt"].values == rows["loan_amnt"].values).all()
    rows["esg_num"] = pred["esg_num"].values
    rows["nb_tier"] = pred["tier_num"].values

    w3, address = demo_chain.start()
    c = chain.contract(w3, address)
    svc = ScoringService(signer_key=demo_chain.SIGNER_KEY)
    lender = demo_chain.DEMO_KEYS["admin / lender"]
    borrower_key = "0x" + "e1" * 32
    borrower = Account.from_key(borrower_key).address
    tester = w3.provider.ethereum_tester
    w3.eth.send_transaction({"from": w3.eth.accounts[1], "to": borrower, "value": 900_000 * 10 ** 18})
    w3.eth.send_transaction({"from": w3.eth.accounts[2], "to": Account.from_key(lender).address, "value": 900_000 * 10 ** 18})
    table = {t: (c.functions.tier_collateral_bps(t).call(), c.functions.tier_rate_bps(t).call()) for t in (1, 2, 3)}

    gas, loans, mismatch = [], [], 0
    feats = ["person_income", "person_emp_length", "loan_amnt", "loan_percent_income", "cb_person_cred_hist_length",
             "person_home_ownership", "loan_intent", "cb_person_default_on_file"]
    candidates = rows.to_dict("records")
    if args.limit:
        candidates = candidates[: args.limit]

    principals = [principal_wei(r) for r in candidates]            # loan_amnt x 10**14 wei (1 ETH = 10,000 USD)
    actions.send(w3, c.functions.deposit(), lender, int(sum(principals) * 1.02) + 10 ** 18)
    t0 = time.time()
    for r, principal in zip(candidates, principals):
        record = new_application({k: (None if isinstance(r[k], float) and math.isnan(r[k]) else r[k]) for k in feats})
        tier = svc.tier(svc.predict_pd(record))
        if tier != r["nb_tier"]:
            mismatch += 1
        if tier == 0:
            continue
        coll = -(-principal * table[tier][0] // 10_000)
        loan_id = c.functions.loan_count().call()
        res_req = actions.send(w3, c.functions.request_loan(principal, TERM_DAYS * 86400, svc.decide(record, 0).input_hash), borrower_key, coll)
        dec = svc.decide(record, ESG_SCORE[r["esg_num"]], borrower=borrower, loan_id=loan_id, principal=principal,
                         duration=TERM_DAYS * 86400, contract=c.address, chain_id=w3.eth.chain_id, nonce=loan_id + 1, expiry=w3.eth.get_block("latest").timestamp + 10 ** 7)
        res_app = actions.approve(w3, c, borrower_key, loan_id, dec)
        gas += [("request_loan", res_req.gas_used), ("approve_loan", res_app.gas_used)]
        loans.append({"loan_id": loan_id, "tier": tier, "esg": dec.esg_group, "principal": principal,
                      "collateral": coll, "default": int(r["loan_status"])})
    t_approve = time.time() - t0

    # repay non-defaulted loans before the due date, then liquidate defaulted loans after due + grace
    tester.time_travel(w3.eth.get_block("latest").timestamp + (TERM_DAYS - 1) * 86400)
    for ln in loans:
        if not ln["default"]:
            gas.append(("repay_loan", actions.repay(w3, c, borrower_key, ln["loan_id"]).gas_used))
    tester.time_travel(w3.eth.get_block("latest").timestamp + 5 * 86400)
    for ln in loans:
        if ln["default"]:
            gas.append(("liquidate_loan", actions.liquidate(w3, c, lender, ln["loan_id"]).gas_used))

    # compare with the off-chain formula of Notebook 02 (same loans, same terms)
    deposit = int(sum(principals) * 1.02) + 10 ** 18
    onchain_profit = c.functions.pool_value().call() - deposit
    adj = {1: -100, 2: 0, 3: 100}
    offchain_profit = 0
    for ln in loans:
        rate = table[ln["tier"]][1] + adj[ln["esg"]]
        if ln["default"]:
            offchain_profit -= ln["principal"] - ln["collateral"]
        else:
            offchain_profit += ln["principal"] * rate * TERM_DAYS * 86400 // (10_000 * 365 * 86400)
    lent = sum(ln["principal"] for ln in loans)
    g = pd.DataFrame(gas, columns=["function", "gas"]).groupby("function")["gas"].agg(["count", "mean", "min", "max"]).round(0)
    out = {
        "loans_scored": len(candidates), "loans_approved": len(loans),
        "tier_mismatch_vs_notebook": mismatch,
        "defaults": int(sum(ln["default"] for ln in loans)),
        "onchain_return_pct": round(onchain_profit / lent * 100, 4),
        "offchain_return_pct": round(offchain_profit / lent * 100, 4),
        "difference_wei": int(onchain_profit - offchain_profit),
        "approve_phase_seconds": round(t_approve, 1),
        "gas": g.reset_index().to_dict(orient="records"),
    }
    out["total_seconds"] = round(time.time() - t0, 1)
    out["onchain_profit_wei"] = int(onchain_profit)
    out["offchain_profit_wei"] = int(offchain_profit)
    out["lent_wei"] = int(lent)
    out["gas_raw"] = {f: [g_ for f_, g_ in gas if f_ == f] for f in sorted({f_ for f_, _ in gas})}
    if args.run:
        sys.path.insert(0, str(ROOT / "analysis" / "week5"))
        from runmeta import save
        save("T6-01", f"run{args.run}" + (f"_limit{args.limit}" if args.limit else ""), out,
             {"limit": args.limit, "term_days": TERM_DAYS, "usd_per_eth": USD_PER_ETH, "esg_score": ESG_SCORE})
    else:
        res_dir = ROOT / "analysis" / "results"
        res_dir.mkdir(parents=True, exist_ok=True)
        name = f"onchain_backtest_limit{args.limit}.json" if args.limit else "onchain_backtest.json"
        (res_dir / name).write_text(json.dumps({k: v for k, v in out.items() if k != "gas_raw"}, indent=2))
    print(json.dumps({k: v for k, v in out.items() if k != "gas_raw"}, indent=2))


if __name__ == "__main__":
    main()

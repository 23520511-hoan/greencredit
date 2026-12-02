"""
Week 5 experiment T4-06 with the inputs registered in Week 4, on the Week 4 contract (baseline) and on the
Week 5 contract: lenders A and B deposit 10 ETH each; one 10 ETH tier-A loan with 2 ETH collateral passes
due + grace; A withdraws 10 shares (half the pool) before anyone liquidates; the loan is liquidated; B withdraws
all. Also the variant where A withdraws inside the grace period (after the write-down day, before liquidation
is possible).

Run (app environment, repository root):  python analysis/week5/exp_t406.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from exp_gas import DAY, ETH, Pool  # noqa: E402
from runmeta import save  # noqa: E402


def scenario(version, wait_days):
    p = Pool(version)
    a, b = p.lender, p.admin
    p.tx(p.c.functions.deposit(), a, 10 * ETH)
    p.tx(p.c.functions.deposit(), b, 10 * ETH)
    lid = p.c.functions.loan_count().call()
    p.tx(p.c.functions.request_loan(10 * ETH, 30 * DAY, b"\x01" * 32), p.borrower, 2 * ETH)
    p.approve(lid, tier=1, esg=2)
    p.travel(wait_days)
    pv_before = p.c.functions.pool_value().call()
    bal = p.w3.eth.get_balance
    a0 = bal(a)
    h = p.c.functions.withdraw(10 * ETH).transact({"from": a})
    r = p.w3.eth.get_transaction_receipt(h)
    paid_a = bal(a) - a0 + r.gasUsed * r.effectiveGasPrice
    if wait_days < 33:
        p.travel(33 - wait_days + 1)
    p.tx(p.c.functions.liquidate_loan(lid), b)
    b0 = bal(b)
    h = p.c.functions.withdraw(p.c.functions.shares(b).call()).transact({"from": b})
    r = p.w3.eth.get_transaction_receipt(h)
    paid_b = bal(b) - b0 + r.gasUsed * r.effectiveGasPrice
    return {"pool_value_seen_by_A_eth": pv_before / ETH, "A_receives_eth": paid_a / ETH, "B_receives_eth": paid_b / ETH,
            "loss_borne_by_A_eth": 10 - paid_a / ETH, "loss_borne_by_B_eth": 10 - paid_b / ETH,
            "loss_shifted_to_B_eth": (paid_a - paid_b) / 2 / ETH}


def main():
    out = {}
    for version in ("week4_baseline", "week5"):
        out[version] = {"after_due_plus_grace": scenario(version, 34),
                        "inside_grace_after_writedown_day": scenario(version, 31.5)}
        print(version, out[version])
    save("T4-06", "stale_value", out, {"deposits_eth": [10, 10], "loan_eth": 10, "collateral_eth": 2,
                                       "duration_days": 30, "grace_days": 3})


if __name__ == "__main__":
    main()

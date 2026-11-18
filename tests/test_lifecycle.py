import ape
from conftest import DAY, ETH, INPUT_HASH, approve

REQUESTED, ACTIVE, REPAID, DEFAULTED, CANCELLED = 1, 2, 4, 8, 16


def test_request_locks_collateral(requested, borrower):
    loan = requested.loans(0)
    assert loan.status == REQUESTED and loan.borrower == borrower.address
    assert requested.locked_collateral() == ETH // 2
    assert requested.available_liquidity() == 10 * ETH


def test_invalid_requests_rejected(funded, borrower):
    with ape.reverts("Zero amount"):
        funded.request_loan(0, 30 * DAY, INPUT_HASH, sender=borrower, value=ETH)
    with ape.reverts("Bad duration"):
        funded.request_loan(ETH, 400 * DAY, INPUT_HASH, sender=borrower, value=ETH)
    with ape.reverts("Collateral required"):
        funded.request_loan(ETH, 30 * DAY, INPUT_HASH, sender=borrower, value=0)


def test_approve_pays_out_with_esg_adjusted_rate(requested, borrower, attest):
    before = requested.available_liquidity()
    tx = approve(requested, borrower, attest(requested, 0, tier=1, esg=1))
    loan = requested.loans(0)
    assert loan.status == ACTIVE
    assert loan.rate_bps == 600          # tier A 7% - 1 pp for Low ESG
    assert requested.available_liquidity() == before - 2 * ETH
    assert tx.events[0].tier == 1


def test_high_esg_pays_premium(funded, borrower, attest):
    funded.request_loan(ETH, 30 * DAY, INPUT_HASH, sender=borrower, value=ETH)
    approve(funded, borrower, attest(funded, 0, tier=3, esg=3), tier=3, esg=3)
    assert funded.loans(0).rate_bps == 2100   # tier C 20% + 1 pp for High ESG


def test_insufficient_collateral_for_tier_rejected(requested, borrower, attest):
    # 0.5 ETH on a 2 ETH loan is 25%: enough for tier A (20%), not for tier B (50%)
    with ape.reverts("Insufficient collateral"):
        approve(requested, borrower, attest(requested, 0, tier=2, esg=2), tier=2, esg=2)


def test_pool_liquidity_limit(lending, lender, borrower, attest):
    lending.deposit(sender=lender, value=ETH)
    lending.request_loan(2 * ETH, 30 * DAY, INPUT_HASH, sender=borrower, value=ETH)
    with ape.reverts("Pool liquidity too low"):
        approve(lending, borrower, attest(lending, 0))


def test_repay_returns_collateral_and_pays_interest(requested, borrower, attest):
    approve(requested, borrower, attest(requested, 0))
    due = requested.amount_due(0)
    assert due == 2 * ETH + 2 * ETH * 600 * 30 * DAY // (10000 * 365 * DAY)
    requested.repay_loan(0, sender=borrower, value=due)
    assert requested.loans(0).status == REPAID
    assert requested.locked_collateral() == 0
    assert requested.pool_value() == 10 * ETH + (due - 2 * ETH)


def test_repay_overpayment_refunded(requested, borrower, attest):
    approve(requested, borrower, attest(requested, 0))
    due = requested.amount_due(0)
    requested.repay_loan(0, sender=borrower, value=due + ETH)
    assert requested.pool_value() == 10 * ETH + (due - 2 * ETH)   # the extra 1 ETH went back


def test_underpayment_and_wrong_payer_rejected(requested, borrower, stranger, attest):
    approve(requested, borrower, attest(requested, 0))
    due = requested.amount_due(0)
    with ape.reverts("Insufficient repayment"):
        requested.repay_loan(0, sender=borrower, value=due - 1)
    with ape.reverts("Only borrower"):
        requested.repay_loan(0, sender=stranger, value=due)


def test_liquidation_only_after_due_plus_grace(requested, borrower, lender, chain, attest):
    approve(requested, borrower, attest(requested, 0))
    with ape.reverts("Not overdue"):
        requested.liquidate_loan(0, sender=lender)
    chain.pending_timestamp += 33 * DAY + 1
    requested.liquidate_loan(0, sender=lender)
    assert requested.loans(0).status == DEFAULTED
    assert requested.pool_value() == 10 * ETH - 2 * ETH + ETH // 2   # principal lost, collateral kept


def test_liquidation_by_non_lender_rejected(requested, borrower, stranger, chain, attest):
    approve(requested, borrower, attest(requested, 0))
    chain.pending_timestamp += 40 * DAY
    with ape.reverts("Only lender"):
        requested.liquidate_loan(0, sender=stranger)


def test_late_repayment_rejected(requested, borrower, chain, attest):
    approve(requested, borrower, attest(requested, 0))
    chain.pending_timestamp += 40 * DAY
    due = requested.amount_due(0)
    with ape.reverts("Overdue: liquidation only"):
        requested.repay_loan(0, sender=borrower, value=due)


def test_withdraw_cannot_take_lent_funds(requested, borrower, lender, attest):
    approve(requested, borrower, attest(requested, 0))
    with ape.reverts("Not enough free liquidity"):
        requested.withdraw(requested.shares(lender), sender=lender)


def test_cancel_refunds_collateral(requested, borrower, stranger):
    with ape.reverts("Only borrower"):
        requested.cancel_request(0, sender=stranger)
    requested.cancel_request(0, sender=borrower)
    assert requested.loans(0).status == CANCELLED
    assert requested.locked_collateral() == 0

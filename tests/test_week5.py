"""
Week 5 regression tests for the three contract issues raised in the Week 4 review.
  T4-02b  the attestation binds principal and duration (a signature for one loan size cannot fund another)
  T4-06   overdue loans are valued at their collateral before liquidation (no stale share price)
  T4-09   send() forwards 2,300 gas: contract wallets with a costly receive cannot borrow or withdraw
"""
import ape
from conftest import DAY, ETH, INPUT_HASH, approve

ACTIVE, REPAID, DEFAULTED = 2, 4, 8


# ------------------------------------------------------------------ T4-02b principal / duration binding
def test_signature_for_smaller_principal_rejected(funded, borrower, attest):
    """Scoring service saw an application for 1 ETH; the borrower requested 5 ETH on-chain."""
    funded.request_loan(5 * ETH, 30 * DAY, INPUT_HASH, sender=borrower, value=5 * ETH)
    with ape.reverts("Bad signature"):
        approve(funded, borrower, attest(funded, 0, principal=ETH))


def test_signature_for_shorter_duration_rejected(funded, borrower, attest):
    funded.request_loan(ETH, 365 * DAY, INPUT_HASH, sender=borrower, value=ETH)
    with ape.reverts("Bad signature"):
        approve(funded, borrower, attest(funded, 0, duration=30 * DAY))


def test_matching_principal_and_duration_accepted(funded, borrower, attest):
    funded.request_loan(ETH, 30 * DAY, INPUT_HASH, sender=borrower, value=ETH)
    approve(funded, borrower, attest(funded, 0, principal=ETH, duration=30 * DAY))
    assert funded.loans(0).status == ACTIVE


# ------------------------------------------------------------------ T4-06 stale pool value
def _two_lenders_one_loan(lending, admin, lender, borrower, attest):
    """Two lenders with 10 ETH each; a 2 ETH tier-A loan with 0.5 ETH collateral (write-down 1.5 ETH)."""
    lending.deposit(sender=lender, value=10 * ETH)
    lending.deposit(sender=admin, value=10 * ETH)
    lending.request_loan(2 * ETH, 30 * DAY, INPUT_HASH, sender=borrower, value=ETH // 2)
    approve(lending, borrower, attest(lending, 0))
    return lending.loans(0)


def _to_writedown_day(chain, loan):
    """Move time to the first day boundary after the due date (still inside the 3-day grace period)."""
    chain.pending_timestamp = (loan.due // DAY + 1) * DAY + 60


def test_pool_value_written_down_after_due(lending, admin, lender, borrower, chain, attest):
    loan = _two_lenders_one_loan(lending, admin, lender, borrower, attest)
    assert lending.pool_value() == 20 * ETH
    _to_writedown_day(chain, loan)
    assert lending.pool_value() == 20 * ETH - (2 * ETH - ETH // 2)    # valued at collateral
    with ape.reverts("Not overdue"):                                  # liquidation not yet possible
        lending.liquidate_loan(0, sender=lender)


def test_early_withdrawer_cannot_escape_default_loss(lending, admin, lender, borrower, chain, attest):
    """T4-06: lender A exits after the due date but before liquidation; both lenders must bear the loss equally."""
    loan = _two_lenders_one_loan(lending, admin, lender, borrower, attest)
    _to_writedown_day(chain, loan)
    shares = lending.shares(lender)
    tx = lending.withdraw(shares, sender=lender)
    paid_a = tx.events[0].amount
    assert paid_a == 10 * ETH - (2 * ETH - ETH // 2) // 2             # 9.25 ETH, not the stale 10 ETH
    chain.pending_timestamp = loan.due + 3 * DAY + 1
    before = lending.pool_value()
    lending.liquidate_loan(0, sender=admin)
    assert lending.pool_value() == before                              # liquidation no longer moves the price
    paid_b = lending.withdraw(lending.shares(admin), sender=admin).events[0].amount
    assert paid_b == paid_a                                            # equal loss, 0 wei difference


def test_new_depositor_does_not_buy_at_stale_price(lending, admin, lender, borrower, stranger, chain, attest):
    loan = _two_lenders_one_loan(lending, admin, lender, borrower, attest)
    _to_writedown_day(chain, loan)
    lending.deposit(sender=stranger, value=ETH)
    # 1 ETH buys shares at the written-down price 18.5/20, so it gets more than 1 ETH of shares
    assert lending.shares(stranger) == ETH * 20 * ETH // (20 * ETH - 3 * ETH // 2)


def test_repay_in_grace_reverses_writedown(lending, admin, lender, borrower, chain, attest):
    loan = _two_lenders_one_loan(lending, admin, lender, borrower, attest)
    _to_writedown_day(chain, loan)
    lending.sync(sender=admin)                                         # bucket moved into overdue_writedown
    assert lending.overdue_writedown() == 3 * ETH // 2
    due = lending.amount_due(0)
    lending.repay_loan(0, sender=borrower, value=due)
    assert lending.overdue_writedown() == 0
    assert lending.pool_value() == 20 * ETH + (due - 2 * ETH)


def test_repay_before_due_clears_scheduled_bucket(lending, admin, lender, borrower, attest):
    loan = _two_lenders_one_loan(lending, admin, lender, borrower, attest)
    bucket = loan.due // DAY + 1
    assert lending.writedown_by_day(bucket) == 3 * ETH // 2
    lending.repay_loan(0, sender=borrower, value=lending.amount_due(0))
    assert lending.writedown_by_day(bucket) == 0


def test_fully_collateralised_loan_has_no_writedown(funded, borrower, chain, attest):
    funded.request_loan(ETH, 30 * DAY, INPUT_HASH, sender=borrower, value=ETH)
    approve(funded, borrower, attest(funded, 0))
    chain.pending_timestamp += 32 * DAY
    assert funded.pool_value() == 10 * ETH


def test_grace_period_must_be_at_least_one_day(lending, admin):
    with ape.reverts("Bad parameters"):
        lending.set_grace_period(DAY - 1, sender=admin)
    lending.set_grace_period(DAY, sender=admin)
    assert lending.grace_period() == DAY


# ------------------------------------------------------------------ T4-09 contract wallets and the 2,300-gas stipend
WALLET = """# pragma version 0.4.3
interface Pool:
    def request_loan(amount: uint256, duration: uint256, input_hash: bytes32) -> uint256: payable
    def approve_loan(loan_id: uint256, tier: uint8, esg_group: uint8, model_hash: bytes32, nonce: uint256, expiry: uint256, v: uint8, r: bytes32, s: bytes32): nonpayable
    def repay_loan(loan_id: uint256): payable
    def deposit(): payable
    def withdraw(share_amount: uint256): nonpayable

POOL: immutable(address)
COSTLY: immutable(bool)
received: public(uint256)

@deploy
def __init__(pool: address, costly: bool):
    POOL = pool
    COSTLY = costly

@external
@payable
def request(amount: uint256, duration: uint256, h: bytes32) -> uint256:
    return extcall Pool(POOL).request_loan(amount, duration, h, value=msg.value)

@external
def approve(loan_id: uint256, tier: uint8, esg: uint8, mh: bytes32, nonce: uint256, expiry: uint256, v: uint8, r: bytes32, s: bytes32):
    extcall Pool(POOL).approve_loan(loan_id, tier, esg, mh, nonce, expiry, v, r, s)

@external
@payable
def repay(loan_id: uint256):
    extcall Pool(POOL).repay_loan(loan_id, value=msg.value)

@external
@payable
def lend():
    extcall Pool(POOL).deposit(value=msg.value)

@external
def exit(share_amount: uint256):
    extcall Pool(POOL).withdraw(share_amount)

@external
@payable
def __default__():
    # a costly receive (one storage write, like a wallet that books every payment) needs > 2,300 gas
    if COSTLY:
        self.received += msg.value
"""


def _wallet(owner, lending, costly):
    return owner.deploy(ape.compilers.compile_source("vyper", WALLET, contractName="Wallet"), lending.address, costly)


def test_cheap_contract_wallet_can_borrow_and_repay(funded, borrower, attest):
    from conftest import MODEL_HASH
    w = _wallet(borrower, funded, False)
    w.request(ETH, 30 * DAY, INPUT_HASH, sender=borrower, value=ETH)
    sig, expiry = attest(funded, 0, who=w)
    w.approve(0, 1, 1, MODEL_HASH, 1, expiry, sig["v"], sig["r"], sig["s"], sender=borrower)
    w.repay(0, sender=borrower, value=funded.amount_due(0))
    assert funded.loans(0).status == REPAID


def test_costly_contract_wallet_cannot_borrow(funded, borrower, attest):
    from conftest import MODEL_HASH
    w = _wallet(borrower, funded, True)
    w.request(ETH, 30 * DAY, INPUT_HASH, sender=borrower, value=ETH)
    sig, expiry = attest(funded, 0, who=w)
    with ape.reverts():                       # send() of the principal runs out of the 2,300-gas stipend
        w.approve(0, 1, 1, MODEL_HASH, 1, expiry, sig["v"], sig["r"], sig["s"], sender=borrower)
    assert funded.loans(0).status == 1        # still REQUESTED; collateral can only come back via cancel,
                                              # which also uses send() -> stuck until the wallet changes


def test_costly_contract_wallet_lender_cannot_withdraw(lending, lender, attest):
    w = _wallet(lender, lending, True)
    w.lend(sender=lender, value=ETH)
    assert lending.shares(w) == ETH
    with ape.reverts():
        w.exit(ETH, sender=lender)
    assert lending.shares(w) == ETH           # 100% of this lender's deposit is locked

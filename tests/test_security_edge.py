"""
Edge-of-design security scenarios with quantified outcomes (Week 4 plan).
  T4-03  leaked signer key: exposure before rotation, rejection after pause + rotation
  T4-05  reentrancy from a malicious borrower or lender contract (repay, cancel, withdraw)
  T4-07  strategic default by an unidentified borrower, one loan per tier
"""
import ape
import pytest
from conftest import DAY, ETH, INPUT_HASH, MODEL_HASH, OTHER_KEY, SIGNER_KEY
from eth_account import Account
from scripts.signer import sign_attestation

REQUESTED, ACTIVE, REPAID, DEFAULTED, CANCELLED = 1, 2, 4, 8, 16


def _sign(chain, c, borrower, loan_id, key, tier=1, esg=2, nonce=1):
    loan = c.loans(loan_id)
    expiry = chain.pending_timestamp + 3600
    sig = sign_attestation(key, chain_id=chain.chain_id, contract=c.address, borrower=borrower, loan_id=loan_id,
                           principal=loan.principal, duration=loan.duration, tier=tier, esg_group=esg,
                           model_hash=MODEL_HASH, input_hash=INPUT_HASH, nonce=nonce, expiry=expiry)
    return (loan_id, tier, esg, MODEL_HASH, nonce, expiry, sig["v"], sig["r"], sig["s"])


# ------------------------------------------------------------------ T4-03
def test_leaked_signer_key_exposure_and_rotation(lending, admin, lender, stranger, chain):
    attacker = stranger
    lending.deposit(sender=lender, value=10 * ETH)
    for i in range(10):                                   # 10 x 1 ETH, 0.2 ETH collateral, self-signed tier A
        lending.request_loan(ETH, 30 * DAY, INPUT_HASH, sender=attacker, value=ETH // 5)
        lending.approve_loan(*_sign(chain, lending, attacker.address, i, SIGNER_KEY, nonce=100 + i), sender=attacker)
    assert lending.cash() == 0                            # the whole pool was drawn
    chain.pending_timestamp += 34 * DAY
    for i in range(10):
        lending.liquidate_loan(i, sender=lender)
    loss = 10 * ETH - lending.pool_value()
    assert loss == 10 * (ETH - ETH // 5) == 8 * ETH       # exposure = principal - collateral, 80% of the cash

    # response: pause, rotate, unpause; the old key no longer works
    lending.deposit(sender=lender, value=ETH)
    lending.set_paused(True, sender=admin)
    with ape.reverts("Paused"):
        lending.request_loan(ETH // 10, 30 * DAY, INPUT_HASH, sender=attacker, value=ETH // 10)
    new_signer = Account.from_key(OTHER_KEY)
    lending.set_signer(new_signer.address, sender=admin)
    lending.set_paused(False, sender=admin)
    lending.request_loan(ETH // 10, 30 * DAY, INPUT_HASH, sender=attacker, value=ETH // 50)
    with ape.reverts("Bad signature"):
        lending.approve_loan(*_sign(chain, lending, attacker.address, 10, SIGNER_KEY, nonce=200), sender=attacker)


# ------------------------------------------------------------------ T4-05
REENTER = """# pragma version 0.4.3
interface Pool:
    def request_loan(amount: uint256, duration: uint256, input_hash: bytes32) -> uint256: payable
    def approve_loan(loan_id: uint256, tier: uint8, esg_group: uint8, model_hash: bytes32, nonce: uint256, expiry: uint256, v: uint8, r: bytes32, s: bytes32): nonpayable
    def repay_loan(loan_id: uint256): payable
    def cancel_request(loan_id: uint256): nonpayable
    def deposit(): payable
    def withdraw(share_amount: uint256): nonpayable

POOL: immutable(address)
MODE: immutable(uint256)        # 1 = re-enter repay, 2 = re-enter cancel, 3 = re-enter withdraw
THRESHOLD: immutable(uint256)   # payments below this trigger the attack (the principal payout does not)

@deploy
def __init__(pool: address, mode: uint256, threshold: uint256):
    POOL = pool
    MODE = mode
    THRESHOLD = threshold

@external
@payable
def request(amount: uint256, duration: uint256) -> uint256:
    return extcall Pool(POOL).request_loan(amount, duration, empty(bytes32), value=msg.value)

@external
def approve(loan_id: uint256, tier: uint8, esg: uint8, mh: bytes32, nonce: uint256, expiry: uint256, v: uint8, r: bytes32, s: bytes32):
    extcall Pool(POOL).approve_loan(loan_id, tier, esg, mh, nonce, expiry, v, r, s)

@external
@payable
def repay(loan_id: uint256):
    extcall Pool(POOL).repay_loan(loan_id, value=msg.value)

@external
def cancel(loan_id: uint256):
    extcall Pool(POOL).cancel_request(loan_id)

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
    if msg.value < THRESHOLD:
        if MODE == 1:
            extcall Pool(POOL).repay_loan(0, value=0)
        elif MODE == 2:
            extcall Pool(POOL).cancel_request(0)
        else:
            extcall Pool(POOL).withdraw(1)
"""


def _attacker(owner, pool, mode, threshold):
    return owner.deploy(ape.compilers.compile_source("vyper", REENTER, contractName="Reenter"), pool.address, mode, threshold)


def _sign_raw(chain, c, who, loan_id):
    loan = c.loans(loan_id)
    expiry = chain.pending_timestamp + 3600
    sig = sign_attestation(SIGNER_KEY, chain_id=chain.chain_id, contract=c.address, borrower=who, loan_id=loan_id,
                           principal=loan.principal, duration=loan.duration, tier=1, esg_group=2,
                           model_hash=MODEL_HASH, input_hash=c.loans(loan_id).input_hash, nonce=1, expiry=expiry)
    return (loan_id, 1, 2, MODEL_HASH, 1, expiry, sig["v"], sig["r"], sig["s"])


def test_reentrant_repay_blocked(funded, borrower, chain):
    m = _attacker(borrower, funded, 1, ETH)                 # principal (1 ETH) accepted; refund (0.5 ETH) attacks
    m.request(ETH, 30 * DAY, sender=borrower, value=ETH // 2)
    m.approve(*_sign_raw(chain, funded, m.address, 0), sender=borrower)
    cash, bal = funded.cash(), funded.balance
    with ape.reverts():
        m.repay(0, sender=borrower, value=funded.amount_due(0))
    assert funded.loans(0).status == ACTIVE and funded.cash() == cash and funded.balance == bal


def test_reentrant_cancel_blocked(funded, borrower):
    m = _attacker(borrower, funded, 2, 10 * ETH)
    m.request(ETH, 30 * DAY, sender=borrower, value=ETH // 2)
    bal = funded.balance
    with ape.reverts():
        m.cancel(0, sender=borrower)
    assert funded.loans(0).status == REQUESTED and funded.locked_collateral() == ETH // 2 and funded.balance == bal


def test_reentrant_withdraw_blocked(lending, lender):
    m = _attacker(lender, lending, 3, 10 * ETH)
    m.lend(sender=lender, value=2 * ETH)
    with ape.reverts():
        m.exit(ETH, sender=lender)
    assert lending.shares(m) == 2 * ETH and lending.cash() == 2 * ETH and lending.balance == 2 * ETH


# ------------------------------------------------------------------ T4-07
@pytest.mark.parametrize("tier,coll_bps", [(1, 2000), (2, 5000), (3, 8000)])
def test_strategic_default_gain_per_tier(funded, borrower, lender, chain, tier, coll_bps):
    collateral = ETH * coll_bps // 10_000
    funded.request_loan(ETH, 30 * DAY, INPUT_HASH, sender=borrower, value=collateral)
    before_b = borrower.balance
    tx = funded.approve_loan(*_sign(chain, funded, borrower.address, 0, SIGNER_KEY, tier=tier), sender=borrower)
    chain.pending_timestamp += 34 * DAY
    funded.liquidate_loan(0, sender=lender)
    gain = borrower.balance - before_b + tx.total_fees_paid            # principal received, never repaid
    net_gain = gain - collateral                                        # minus the collateral given up
    assert net_gain == ETH - collateral                                 # 0.8 / 0.5 / 0.2 ETH
    assert 10 * ETH - funded.pool_value() == ETH - collateral           # the pool loses exactly that

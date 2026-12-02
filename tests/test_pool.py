import ape
from conftest import ETH


def test_deploy_sets_roles_and_tier_table(lending, admin, signer):
    assert lending.admin() == admin.address
    assert lending.signer() == signer.address
    assert [lending.tier_collateral_bps(t) for t in (1, 2, 3)] == [2000, 5000, 8000]
    assert [lending.tier_rate_bps(t) for t in (1, 2, 3)] == [700, 2000, 2000]
    assert lending.grace_period() == 3 * 86400


def test_deposit_mints_shares(lending, lender):
    tx = lending.deposit(sender=lender, value=10 * ETH)
    assert lending.shares(lender) == 10 * ETH
    assert lending.pool_value() == 10 * ETH
    assert tx.events[0].amount == 10 * ETH


def test_zero_deposit_rejected(lending, lender):
    with ape.reverts("Zero deposit"):
        lending.deposit(sender=lender, value=0)


def test_tiny_first_deposit_rejected(lending, lender):
    with ape.reverts("First deposit too small"):
        lending.deposit(sender=lender, value=10 ** 15)


def test_withdraw_all_shares(funded, lender):
    funded.withdraw(funded.shares(lender), sender=lender)
    assert funded.shares(lender) == 0
    assert funded.pool_value() == 0


def test_withdraw_more_than_owned_rejected(funded, lender, stranger):
    with ape.reverts("Bad share amount"):
        funded.withdraw(funded.shares(lender) + 1, sender=lender)
    with ape.reverts("Bad share amount"):
        funded.withdraw(1, sender=stranger)


FORCE_SEND = """# pragma version 0.4.3
@external
@payable
def boom(target: address):
    selfdestruct(target)
"""


def test_forced_eth_does_not_inflate_share_price(lending, lender, stranger):
    """Classic inflation attack: deposit the minimum, withdraw down to 1 share, force ETH in, wait for a victim."""
    attacker = stranger
    lending.deposit(sender=attacker, value=10 ** 16)
    lending.withdraw(10 ** 16 - 1, sender=attacker)              # nothing stops this: 1 share left
    bomb = attacker.deploy(ape.compilers.compile_source("vyper", FORCE_SEND, contractName="ForceSend"))
    bomb.boom(lending.address, sender=attacker, value=5 * ETH)   # SELFDESTRUCT still moves ETH after EIP-6780
    assert lending.balance == 5 * ETH + 1
    assert lending.pool_value() == 1 and lending.cash() == 1     # forced ETH is not counted
    lending.deposit(sender=lender, value=ETH)
    assert lending.shares(lender) == ETH                         # victim gets the fair 1 wei = 1 share
    before = attacker.balance
    tx = lending.withdraw(1, sender=attacker)
    assert attacker.balance == before + 1 - tx.total_fees_paid   # attacker recovers 1 wei, loses the 5 ETH


def test_deposit_that_mints_no_shares_rejected(requested, lender, borrower, attest):
    from conftest import approve
    approve(requested, borrower, attest(requested, 0))
    requested.repay_loan(0, sender=borrower, value=requested.amount_due(0))   # interest: 1 share > 1 wei
    with ape.reverts("Deposit mints no shares"):
        requested.deposit(sender=lender, value=1)


def test_cash_tracks_balance_minus_collateral(requested, borrower, attest):
    from conftest import approve
    assert requested.cash() + requested.locked_collateral() == requested.balance
    approve(requested, borrower, attest(requested, 0))
    assert requested.cash() + requested.locked_collateral() == requested.balance
    requested.repay_loan(0, sender=borrower, value=requested.amount_due(0) + ETH)   # overpayment refunded
    assert requested.cash() + requested.locked_collateral() == requested.balance

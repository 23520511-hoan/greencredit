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

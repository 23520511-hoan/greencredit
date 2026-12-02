import ape
from conftest import DAY, ETH, INPUT_HASH, OTHER_KEY, approve
from eth_account import Account


def test_admin_functions_are_protected(lending, stranger):
    with ape.reverts("Only admin"):
        lending.set_signer(stranger, sender=stranger)
    with ape.reverts("Only admin"):
        lending.set_tier(1, 1000, 100, sender=stranger)
    with ape.reverts("Only admin"):
        lending.set_esg_adjustment(1, 0, 0, sender=stranger)
    with ape.reverts("Only admin"):
        lending.set_grace_period(0, sender=stranger)
    with ape.reverts("Only admin"):
        lending.set_paused(True, sender=stranger)


def test_invalid_parameters_rejected(lending, admin):
    with ape.reverts("Bad tier"):
        lending.set_tier(4, 1000, 100, sender=admin)
    with ape.reverts("Bad parameters"):
        lending.set_tier(1, 10001, 100, sender=admin)
    with ape.reverts("Zero address"):
        lending.set_signer("0x" + "00" * 20, sender=admin)


def test_signer_rotation_invalidates_old_key(requested, admin, borrower, attest):
    """Response to a leaked signer key: the admin rotates the signer."""
    new_signer = Account.from_key(OTHER_KEY)
    requested.set_signer(new_signer.address, sender=admin)
    with ape.reverts("Bad signature"):
        approve(requested, borrower, attest(requested, 0))            # old key
    approve(requested, borrower, attest(requested, 0, key=OTHER_KEY))  # new key works
    assert requested.loans(0).status == 2


def test_pause_blocks_new_business_but_not_exits(requested, admin, borrower, lender, attest):
    requested.set_paused(True, sender=admin)
    with ape.reverts("Paused"):
        requested.deposit(sender=lender, value=ETH)
    with ape.reverts("Paused"):
        requested.request_loan(ETH, 30 * DAY, INPUT_HASH, sender=borrower, value=ETH)
    with ape.reverts("Paused"):
        approve(requested, borrower, attest(requested, 0))
    requested.cancel_request(0, sender=borrower)                        # borrower can still exit
    requested.withdraw(requested.shares(lender), sender=lender)         # lender can still exit
    assert requested.pool_value() == 0


def test_default_esg_adjustment_and_pause_flag(lending, admin):
    assert [lending.esg_discount_bps(g) for g in (1, 2, 3)] == [100, 0, 0]
    assert [lending.esg_premium_bps(g) for g in (1, 2, 3)] == [0, 0, 100]
    assert lending.paused() is False
    lending.set_paused(True, sender=admin)
    assert lending.paused() is True

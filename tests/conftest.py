import os
import sys

import pytest
from eth_account import Account

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts.signer import sign_attestation  # noqa: E402

ETH = 10 ** 18
DAY = 86400
MODEL_HASH = bytes.fromhex("b2b115b324869208a26bc20908be27225d4d2b2c89f2fdaee6d26189a78989e4")
INPUT_HASH = b"\x11" * 32
# Fixed test-only keys (never used outside the local test chain)
SIGNER_KEY = "0x" + "a1" * 32
OTHER_KEY = "0x" + "b2" * 32


@pytest.fixture
def admin(accounts):
    return accounts[0]


@pytest.fixture
def lender(accounts):
    return accounts[1]


@pytest.fixture
def borrower(accounts):
    return accounts[2]


@pytest.fixture
def stranger(accounts):
    return accounts[3]


@pytest.fixture
def signer():
    return Account.from_key(SIGNER_KEY)


@pytest.fixture
def lending(project, admin, signer):
    return admin.deploy(project.GreenLending, signer.address)


@pytest.fixture
def funded(lending, lender):
    lending.deposit(sender=lender, value=10 * ETH)
    return lending


@pytest.fixture
def attest(chain, borrower):
    """Return a function that signs an attestation for a loan on this contract."""
    def _attest(contract, loan_id, tier=1, esg=1, nonce=1, expiry=None, key=SIGNER_KEY,
                chain_id=None, verifying=None, who=None, principal=None, duration=None):
        if expiry is None:
            expiry = chain.pending_timestamp + 3600
        loan = contract.loans(loan_id)          # by default sign the loan exactly as requested
        return sign_attestation(key, chain_id=chain_id or chain.chain_id,
                                contract=verifying or contract.address, borrower=(who or borrower).address,
                                loan_id=loan_id,
                                principal=loan.principal if principal is None else principal,
                                duration=loan.duration if duration is None else duration,
                                tier=tier, esg_group=esg, model_hash=MODEL_HASH,
                                input_hash=INPUT_HASH, nonce=nonce, expiry=expiry), expiry
    return _attest


@pytest.fixture
def requested(funded, borrower):
    """A 2 ETH, 30-day loan request with 0.5 ETH collateral (enough for tier A, 20%)."""
    funded.request_loan(2 * ETH, 30 * DAY, INPUT_HASH, sender=borrower, value=ETH // 2)
    return funded


def approve(contract, borrower, att, loan_id=0, tier=1, esg=1, nonce=1):
    sig, expiry = att
    return contract.approve_loan(loan_id, tier, esg, MODEL_HASH, nonce, expiry,
                                 sig["v"], sig["r"], sig["s"], sender=borrower)

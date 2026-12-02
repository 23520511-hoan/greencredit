import ape
from conftest import DAY, ETH, INPUT_HASH, MODEL_HASH, OTHER_KEY, approve


def test_expired_attestation_rejected(requested, borrower, chain, attest):
    att = attest(requested, 0, expiry=chain.pending_timestamp + 60)
    chain.pending_timestamp += 120
    with ape.reverts("Attestation expired"):
        approve(requested, borrower, att)


def test_same_loan_cannot_be_approved_twice(requested, borrower, attest):
    att = attest(requested, 0)
    approve(requested, borrower, att)
    with ape.reverts("Not requested"):
        approve(requested, borrower, att)


def test_nonce_cannot_be_reused_on_another_loan(requested, borrower, attest):
    approve(requested, borrower, attest(requested, 0, nonce=7), nonce=7)
    requested.request_loan(ETH, 30 * DAY, INPUT_HASH, sender=borrower, value=ETH)
    with ape.reverts("Nonce used"):
        approve(requested, borrower, attest(requested, 1, nonce=7), loan_id=1, nonce=7)


def test_tampered_tier_rejected(funded, borrower, attest):
    funded.request_loan(ETH, 30 * DAY, INPUT_HASH, sender=borrower, value=ETH)
    att = attest(funded, 0, tier=3, esg=3)               # signer said tier C
    with ape.reverts("Bad signature"):
        approve(funded, borrower, att, tier=1, esg=3)    # borrower claims tier A


def test_unregistered_signer_rejected(requested, borrower, attest):
    with ape.reverts("Bad signature"):
        approve(requested, borrower, attest(requested, 0, key=OTHER_KEY))


def test_signature_for_another_chain_rejected(requested, borrower, chain, attest):
    with ape.reverts("Bad signature"):
        approve(requested, borrower, attest(requested, 0, chain_id=chain.chain_id + 1))


def test_signature_for_another_contract_rejected(requested, borrower, attest):
    with ape.reverts("Bad signature"):
        approve(requested, borrower, attest(requested, 0, verifying="0x" + "33" * 20))


def test_only_borrower_can_submit(requested, stranger, attest):
    sig, expiry = attest(requested, 0)
    with ape.reverts("Only borrower"):
        requested.approve_loan(0, 1, 1, MODEL_HASH, 1, expiry, sig["v"], sig["r"], sig["s"], sender=stranger)


def test_rejected_tier_has_no_valid_attestation(requested, borrower, attest):
    sig, expiry = attest(requested, 0)
    with ape.reverts("Rejected or bad tier"):
        requested.approve_loan(0, 0, 1, MODEL_HASH, 1, expiry, sig["v"], sig["r"], sig["s"], sender=borrower)


def test_domain_separator_matches_eip712(lending, chain):
    """The contract's EIP-712 domain must equal the one the off-chain signer uses."""
    from eth_abi import encode
    from eth_utils import keccak
    typehash = keccak(text="EIP712Domain(string name,string version,uint256 chainId,address verifyingContract)")
    expected = keccak(encode(["bytes32", "bytes32", "bytes32", "uint256", "address"],
                             [typehash, keccak(text="GreenLending"), keccak(text="1"), chain.chain_id, lending.address]))
    assert lending.DOMAIN_SEPARATOR() == expected


def test_nonce_is_recorded_after_use(requested, borrower, attest):
    assert not requested.used_nonces(5)
    approve(requested, borrower, attest(requested, 0, nonce=5), nonce=5)
    assert requested.used_nonces(5)


def test_tampered_esg_group_rejected(funded, borrower, attest):
    funded.request_loan(ETH, 30 * DAY, INPUT_HASH, sender=borrower, value=ETH)
    att = attest(funded, 0, tier=1, esg=3)               # signer said High ESG risk
    with ape.reverts("Bad signature"):
        approve(funded, borrower, att, tier=1, esg=1)    # borrower claims Low (1 pp discount)


def test_tampered_model_hash_rejected(requested, borrower, attest):
    sig, expiry = attest(requested, 0)
    with ape.reverts("Bad signature"):
        requested.approve_loan(0, 1, 1, b"\x99" * 32, 1, expiry, sig["v"], sig["r"], sig["s"], sender=borrower)

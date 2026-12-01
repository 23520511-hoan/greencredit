"""
Generate the two comparison designs of T4-10 from contracts/GreenLending.vy, so that they differ from the
deployed contract ONLY in how a score reaches approve_loan:

  GreenLending_push.vy      single-key push oracle: the oracle account itself calls approve_loan(loan_id, principal,
                            tier, esg_group, model_hash); no signature, nonce or expiry. The principal argument is
                            checked against storage (the oracle approves exactly the amount it scored).
  GreenLending_multisig.vy  2-of-3 EIP-712 attestation: the same typed struct as GreenLending.vy, signed by two of
                            three registered signers (distinct).

Run from the repository root:  python analysis/week5/designs/make_designs.py
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SRC = (ROOT / "contracts" / "GreenLending.vy").read_text()
OUT = Path(__file__).parent

OLD_APPROVE_HEAD = '''def approve_loan(loan_id: uint256, tier: uint8, esg_group: uint8, model_hash: bytes32,
                 nonce: uint256, expiry: uint256, v: uint8, r: bytes32, s: bytes32):
    assert not self.paused, "Paused"
    loan: Loan = self.loans[loan_id]
    assert loan.status == LoanStatus.REQUESTED, "Not requested"
    assert msg.sender == loan.borrower, "Only borrower"
    assert block.timestamp <= expiry, "Attestation expired"
    assert not self.used_nonces[nonce], "Nonce used"
    assert tier >= 1 and tier <= 3, "Rejected or bad tier"
    assert esg_group >= 1 and esg_group <= 3, "Bad ESG group"

    # principal and duration are read from storage, so a signature only fits the
    # exact loan the scoring service saw
    struct_hash: bytes32 = keccak256(abi_encode(
        ATTESTATION_TYPEHASH, loan.borrower, loan_id, loan.principal, loan.duration,
        tier, esg_group, model_hash, loan.input_hash, nonce, expiry,
    ))
    digest: bytes32 = keccak256(concat(b"\\x19\\x01", DOMAIN_SEPARATOR, struct_hash))
    recovered: address = ecrecover(digest, v, r, s)
    assert recovered != empty(address) and recovered == self.signer, "Bad signature"
    self.used_nonces[nonce] = True
'''

PUSH_HEAD = '''def approve_loan(loan_id: uint256, principal: uint256, tier: uint8, esg_group: uint8, model_hash: bytes32):
    # T4-10 comparison design: single-key push oracle (no signature; the oracle pays the gas)
    assert not self.paused, "Paused"
    loan: Loan = self.loans[loan_id]
    assert loan.status == LoanStatus.REQUESTED, "Not requested"
    assert msg.sender == self.signer, "Only oracle"
    assert principal == loan.principal, "Wrong principal"
    assert tier >= 1 and tier <= 3, "Rejected or bad tier"
    assert esg_group >= 1 and esg_group <= 3, "Bad ESG group"
'''

MULTI_HEAD = '''def approve_loan(loan_id: uint256, tier: uint8, esg_group: uint8, model_hash: bytes32,
                 nonce: uint256, expiry: uint256, v1: uint8, r1: bytes32, s1: bytes32,
                 v2: uint8, r2: bytes32, s2: bytes32):
    # T4-10 comparison design: the same attestation, signed by 2 of 3 registered signers
    assert not self.paused, "Paused"
    loan: Loan = self.loans[loan_id]
    assert loan.status == LoanStatus.REQUESTED, "Not requested"
    assert msg.sender == loan.borrower, "Only borrower"
    assert block.timestamp <= expiry, "Attestation expired"
    assert not self.used_nonces[nonce], "Nonce used"
    assert tier >= 1 and tier <= 3, "Rejected or bad tier"
    assert esg_group >= 1 and esg_group <= 3, "Bad ESG group"

    struct_hash: bytes32 = keccak256(abi_encode(
        ATTESTATION_TYPEHASH, loan.borrower, loan_id, loan.principal, loan.duration,
        tier, esg_group, model_hash, loan.input_hash, nonce, expiry,
    ))
    digest: bytes32 = keccak256(concat(b"\\x19\\x01", DOMAIN_SEPARATOR, struct_hash))
    a: address = ecrecover(digest, v1, r1, s1)
    b: address = ecrecover(digest, v2, r2, s2)
    assert a != empty(address) and b != empty(address) and a != b, "Bad signature"
    assert self.is_signer[a] and self.is_signer[b], "Bad signature"
    self.used_nonces[nonce] = True
'''


def build():
    assert SRC.count(OLD_APPROVE_HEAD) == 1, "approve_loan head changed: update make_designs.py"
    push = SRC.replace(OLD_APPROVE_HEAD, PUSH_HEAD)
    push = push.replace("@title GreenLending (v1.0, Week 5)", "@title GreenLending, T4-10 design: single-key push oracle")
    (OUT / "GreenLending_push.vy").write_text(push)

    multi = SRC.replace(OLD_APPROVE_HEAD, MULTI_HEAD)
    multi = multi.replace("@title GreenLending (v1.0, Week 5)", "@title GreenLending, T4-10 design: 2-of-3 multisig attestation")
    old_state = "signer: public(address)"
    assert multi.count(old_state) == 1
    multi = multi.replace(old_state, "is_signer: public(HashMap[address, bool])   # T4-10: three registered signers\n" + old_state)
    old_init = "def __init__(initial_signer: address):"
    assert multi.count(old_init) == 1
    multi = multi.replace(old_init, "def __init__(initial_signer: address, signer2: address, signer3: address):")
    old_set = "    self.signer = initial_signer\n"
    assert multi.count(old_set) == 1
    multi = multi.replace(old_set, old_set + "    self.is_signer[initial_signer] = True\n    self.is_signer[signer2] = True\n"
                                             "    self.is_signer[signer3] = True\n")
    (OUT / "GreenLending_multisig.vy").write_text(multi)
    print("wrote", OUT / "GreenLending_push.vy", "and", OUT / "GreenLending_multisig.vy")


if __name__ == "__main__":
    build()

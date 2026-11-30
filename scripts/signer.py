"""
EIP-712 score attestation for the GreenLending contract.

The off-chain scoring service (the "signer") turns a model decision into a signed
attestation that the contract verifies in approve_loan(). The type string and the
domain below must match the contract exactly.

Library use (tests, DApp):
    from scripts.signer import sign_attestation, hash_input_record
CLI use (prints an example attestation; never prints the key):
    SIGNER_PRIVATE_KEY=0x... ape run signer
"""
import json
import os
import time

from eth_account import Account
from eth_account.messages import encode_typed_data
from eth_utils import keccak

DOMAIN_NAME = "GreenLending"
DOMAIN_VERSION = "1"

ATTESTATION_TYPES = {
    "EIP712Domain": [
        {"name": "name", "type": "string"},
        {"name": "version", "type": "string"},
        {"name": "chainId", "type": "uint256"},
        {"name": "verifyingContract", "type": "address"},
    ],
    "ScoreAttestation": [
        {"name": "borrower", "type": "address"},
        {"name": "loanId", "type": "uint256"},
        {"name": "principal", "type": "uint256"},
        {"name": "duration", "type": "uint256"},
        {"name": "tier", "type": "uint8"},
        {"name": "esgGroup", "type": "uint8"},
        {"name": "modelHash", "type": "bytes32"},
        {"name": "inputHash", "type": "bytes32"},
        {"name": "nonce", "type": "uint256"},
        {"name": "expiry", "type": "uint256"},
    ],
}

TIER_CODES = {"A": 1, "B": 2, "C": 3}          # Rejected applicants get no attestation
ESG_CODES = {"Low": 1, "Medium": 2, "High": 3}

MAX_DURATION = 365 * 86400   # same as the contract

# The dataset is in USD; the prototype maps it to ETH at a fixed demo rate of
# 1 ETH = 10,000 USD (the same rate as the on-chain back-test), i.e. 10**14 wei per USD.
WEI_PER_USD = 10 ** 14


def principal_wei(record: dict, wei_per_usd: int = WEI_PER_USD) -> int:
    """Principal (wei) that the application record allows: loan_amnt (USD) x wei_per_usd.
    Testnet runs may use a smaller scale (e.g. 10**11 on Sepolia) to save test ETH."""
    return int(round(float(record["loan_amnt"]))) * int(wei_per_usd)


def _b32(value) -> bytes:
    """Accept bytes or a 0x-hex string and return exactly 32 bytes."""
    if isinstance(value, str):
        value = bytes.fromhex(value[2:] if value.startswith("0x") else value)
    if len(value) != 32:
        raise ValueError("expected 32 bytes")
    return bytes(value)


def hash_input_record(record: dict) -> bytes:
    """keccak256 of the applicant record as canonical JSON. Only this hash goes on-chain."""
    canonical = json.dumps(record, sort_keys=True, separators=(",", ":"), default=str)
    return keccak(text=canonical)


def build_typed_data(chain_id: int, contract: str, borrower: str, loan_id: int, principal: int,
                     duration: int, tier: int, esg_group: int, model_hash, input_hash, nonce: int,
                     expiry: int) -> dict:
    return {
        "types": ATTESTATION_TYPES,
        "primaryType": "ScoreAttestation",
        "domain": {"name": DOMAIN_NAME, "version": DOMAIN_VERSION,
                   "chainId": int(chain_id), "verifyingContract": str(contract)},
        "message": {"borrower": str(borrower), "loanId": int(loan_id),
                    "principal": int(principal), "duration": int(duration), "tier": int(tier),
                    "esgGroup": int(esg_group), "modelHash": _b32(model_hash),
                    "inputHash": _b32(input_hash), "nonce": int(nonce), "expiry": int(expiry)},
    }


def sign_attestation(private_key, **fields) -> dict:
    """Sign a ScoreAttestation. Returns v, r, s ready for approve_loan()."""
    if fields["tier"] not in (1, 2, 3):
        raise ValueError("only tiers 1-3 (A-C) receive an attestation")
    if fields["esg_group"] not in (1, 2, 3):
        raise ValueError("esg_group must be 1-3")
    signed = Account.sign_message(encode_typed_data(full_message=build_typed_data(**fields)), private_key)
    return {"v": signed.v, "r": signed.r.to_bytes(32, "big"), "s": signed.s.to_bytes(32, "big"),
            "signature": signed.signature.hex(), "signer": Account.from_key(private_key).address}


def main():
    key = os.environ.get("SIGNER_PRIVATE_KEY")
    if not key:
        raise SystemExit("Set SIGNER_PRIVATE_KEY in your shell (never commit it).")
    example = dict(chain_id=1337, contract="0x" + "11" * 20, borrower="0x" + "22" * 20, loan_id=0,
                   principal=8000 * WEI_PER_USD, duration=30 * 86400,
                   tier=TIER_CODES["A"], esg_group=ESG_CODES["Low"], model_hash="0x" + "00" * 32,
                   input_hash=hash_input_record({"example": True}), nonce=1, expiry=int(time.time()) + 3600)
    att = sign_attestation(key, **example)
    print("signer:", att["signer"])
    print("v, r, s:", att["v"], "0x" + att["r"].hex(), "0x" + att["s"].hex())


if __name__ == "__main__":
    main()

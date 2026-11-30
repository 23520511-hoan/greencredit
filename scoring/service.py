"""
Off-chain scoring service.

It reproduces the preprocessing of Notebook 02 (scoring/features.py), runs the saved XGBoost
booster, maps the probability of default (PD) to a tier and, for approved tiers, signs an
EIP-712 ScoreAttestation that the GreenLending contract verifies.

modelHash = SHA-256 of the model manifest (canonical JSON), which itself contains the SHA-256
of the model file, the feature schema and the preprocessing code, plus the XGBoost version.
Recomputing a decision therefore needs exactly the same model, preprocessing and library.

inputHash = keccak256 of the application record as canonical JSON (keys sorted, no spaces,
UTF-8). Every record carries a random 128-bit salt kept off-chain with the record, so the
hash cannot be confirmed by guessing a few likely values of the applicant's fields.

The attestation also binds the loan's principal and duration (Week 5). The service only signs
a principal equal to the amount in the application (loan_amnt USD x WEI_PER_USD), so a borrower
cannot be scored on a small application and then draw a larger loan.
"""
import hashlib
import json
import secrets
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import xgboost as xgb

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scoring.features import vector as _vector  # noqa: E402
from scoring.make_manifest import build as _build_manifest, canonical  # noqa: E402
from scripts.signer import MAX_DURATION, WEI_PER_USD, hash_input_record, principal_wei, sign_attestation  # noqa: E402

MODEL_DIR = Path(__file__).parent / "model"
TIER_NAMES = {0: "Rejected", 1: "A", 2: "B", 3: "C"}
ESG_NAMES = {1: "Low ESG risk", 2: "Medium ESG risk", 3: "High ESG risk"}


def new_application(fields: dict) -> dict:
    """Attach a fresh random salt to an application record (keep it off-chain with the record)."""
    return {**fields, "salt": secrets.token_hex(16)}


@dataclass
class Decision:
    pd: float
    tier: int                       # 0 = rejected, 1..3 = A..C
    esg_group: int                  # 1..3 = low..high ESG risk (simulated)
    model_hash: str
    input_hash: bytes
    attestation: Optional[dict] = field(default=None)   # v, r, s, nonce, expiry (None if rejected)

    @property
    def tier_name(self) -> str:
        return TIER_NAMES[self.tier]

    @property
    def esg_name(self) -> str:
        return ESG_NAMES[self.esg_group]


class ScoringService:
    def __init__(self, signer_key: Optional[str] = None, model_dir: Path = MODEL_DIR, strict: bool = True,
                 wei_per_usd: int = WEI_PER_USD):
        self.manifest = json.loads((Path(model_dir) / "manifest.json").read_text())
        if strict and _build_manifest() != self.manifest:
            raise RuntimeError("model, schema, preprocessing code or XGBoost version differs from manifest.json; "
                               "decisions would not be reproducible")
        self.model_hash = "0x" + hashlib.sha256(canonical(self.manifest)).hexdigest()
        self.schema = json.loads((Path(model_dir) / "schema.json").read_text())
        self.booster = xgb.Booster()
        self.booster.load_model(str(Path(model_dir) / self.manifest["model_file"]))
        self.signer_key = signer_key
        self.wei_per_usd = wei_per_usd

    def predict_pd(self, record: dict) -> float:
        return float(self.booster.inplace_predict(_vector(self.schema, record))[0])

    def tier(self, pd: float) -> int:
        a, b, c = self.schema["tier_edges"]
        return 1 if pd < a else 2 if pd < b else 3 if pd < c else 0

    def esg_group(self, esg_score: float) -> int:
        lo, hi = self.schema["esg_thresholds"]
        return 1 if esg_score < lo else 2 if esg_score < hi else 3

    def decide(self, record: dict, esg_score: float, *, borrower: str = None, loan_id: int = None,
               principal: int = None, duration: int = None, contract: str = None, chain_id: int = None,
               nonce: int = None, expiry: int = None, ttl_seconds: int = 3600) -> Decision:
        """Score a record. With borrower set, also sign an attestation for the on-chain loan request
        (loan_id, principal in wei, duration in seconds, as read from the contract)."""
        pd = self.predict_pd(record)
        tier = self.tier(pd)
        d = Decision(pd=pd, tier=tier, esg_group=self.esg_group(esg_score),
                     model_hash=self.model_hash, input_hash=hash_input_record(record))
        if tier == 0 or borrower is None:
            return d                                    # rejected, or score only
        if not self.signer_key:
            raise RuntimeError("signer key required to issue an attestation")
        if principal is None or duration is None:
            raise ValueError("principal and duration of the on-chain request are required")
        allowed = principal_wei(record, self.wei_per_usd)
        if int(principal) != allowed:
            raise ValueError(f"requested principal {principal} wei differs from the application "
                             f"({allowed} wei); no attestation issued")
        if not 0 < int(duration) <= MAX_DURATION:
            raise ValueError("duration out of range")
        nonce = nonce if nonce is not None else secrets.randbits(64)
        expiry = expiry if expiry is not None else int(time.time()) + ttl_seconds
        sig = sign_attestation(self.signer_key, chain_id=chain_id, contract=contract, borrower=borrower,
                               loan_id=loan_id, principal=int(principal), duration=int(duration), tier=tier,
                               esg_group=d.esg_group, model_hash=self.model_hash, input_hash=d.input_hash,
                               nonce=nonce, expiry=expiry)
        d.attestation = {"v": sig["v"], "r": sig["r"], "s": sig["s"], "nonce": nonce, "expiry": expiry}
        return d

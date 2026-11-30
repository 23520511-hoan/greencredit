"""
Write scoring/model/manifest.json. The on-chain modelHash is SHA-256 of this manifest
(canonical JSON), so it pins the model file, the schema, the preprocessing code and the
XGBoost version. Run after retraining:  python scoring/make_manifest.py
"""
import hashlib
import json
from pathlib import Path

import xgboost

HERE = Path(__file__).parent
MODEL = HERE / "model"


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def build() -> dict:
    return {
        "model_file": "xgb_default_model.json", "model_sha256": sha(MODEL / "xgb_default_model.json"),
        "schema_file": "schema.json", "schema_sha256": sha(MODEL / "schema.json"),
        "features_file": "scoring/features.py", "features_sha256": sha(HERE / "features.py"),
        "xgboost_version": xgboost.__version__,
        "trained_in": "notebooks/GreenCredit_02_Model_Pool.ipynb (Kaggle, split 60/20/20, seed 42)",
    }


def canonical(manifest: dict) -> bytes:
    return json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()


if __name__ == "__main__":
    m = build()
    (MODEL / "manifest.json").write_text(json.dumps(m, indent=2, sort_keys=True) + "\n")
    print("modelHash = 0x" + hashlib.sha256(canonical(m)).hexdigest())

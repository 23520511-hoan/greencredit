"""Run: pytest scoring/   (parity test needs data/credit_risk_dataset.csv and the Notebook 02 test predictions)"""
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scoring import ScoringService  # noqa: E402

GOOD = {"person_income": 85000, "person_emp_length": 8, "loan_amnt": 5000, "loan_percent_income": 0.06,
        "cb_person_cred_hist_length": 9, "person_home_ownership": "OWN", "loan_intent": "EDUCATION",
        "cb_person_default_on_file": "N"}
RISKY = {"person_income": 18000, "person_emp_length": 0, "loan_amnt": 9000, "loan_percent_income": 0.50,
         "cb_person_cred_hist_length": 2, "person_home_ownership": "RENT", "loan_intent": "DEBTCONSOLIDATION",
         "cb_person_default_on_file": "Y"}


def test_manifest_pins_the_notebook_model():
    s = ScoringService()
    assert s.manifest["model_sha256"] == "b2b115b324869208a26bc20908be27225d4d2b2c89f2fdaee6d26189a78989e4"
    assert s.model_hash.startswith("0x") and len(s.model_hash) == 66


def test_changed_preprocessing_is_refused(tmp_path):
    import json, shutil
    d = tmp_path / "model"
    shutil.copytree(ROOT / "scoring" / "model", d)
    m = json.loads((d / "manifest.json").read_text())
    m["xgboost_version"] = "0.0.0"
    (d / "manifest.json").write_text(json.dumps(m))
    with pytest.raises(RuntimeError):
        ScoringService(model_dir=d)


def test_salt_changes_the_input_hash():
    from scoring import new_application
    from scripts.signer import hash_input_record
    a, b = new_application(GOOD), new_application(GOOD)
    assert a["salt"] != b["salt"] and hash_input_record(a) != hash_input_record(b)
    assert ScoringService().predict_pd(a) == ScoringService().predict_pd(GOOD)   # salt is not a feature


def test_good_and_risky_applicants():
    s = ScoringService()
    assert s.tier(s.predict_pd(GOOD)) == 1
    assert s.tier(s.predict_pd(RISKY)) == 0


def test_tier_and_esg_boundaries():
    s = ScoringService()
    assert [s.tier(p) for p in (0.0999, 0.10, 0.2499, 0.25, 0.3999, 0.40)] == [1, 2, 2, 3, 3, 0]
    assert [s.esg_group(x) for x in (17.69, 17.7, 24.19, 24.2)] == [1, 2, 2, 3]


def test_unknown_category_rejected():
    with pytest.raises(ValueError):
        ScoringService().predict_pd({**GOOD, "loan_intent": "GAMBLING"})


def test_rejected_applicant_gets_no_attestation():
    s = ScoringService(signer_key="0x" + "a1" * 32)
    d = s.decide(RISKY, 20.0, borrower="0x" + "22" * 20, loan_id=0, contract="0x" + "11" * 20, chain_id=1337)
    assert d.tier == 0 and d.attestation is None


@pytest.mark.skipif(not (ROOT / "data" / "credit_risk_dataset.csv").exists() or not os.environ.get("NB02_PREDICTIONS"),
                    reason="needs the dataset and NB02_PREDICTIONS=<path to test_predictions.csv>")
def test_parity_with_notebook_02():
    """The service must reproduce the notebook's test-set PDs exactly (same split, same model)."""
    from sklearn.model_selection import train_test_split
    df = pd.read_csv(ROOT / "data" / "credit_risk_dataset.csv").drop_duplicates()
    df = df[(df["person_age"] <= 100) & (df["person_emp_length"].isna() | (df["person_emp_length"] <= 60))].reset_index(drop=True)
    idx = np.arange(len(df))
    _, tmp = train_test_split(idx, test_size=0.4, stratify=df["loan_status"], random_state=42)
    _, te = train_test_split(tmp, test_size=0.5, stratify=df.loc[tmp, "loan_status"], random_state=42)
    s = ScoringService()
    ours = np.array([s.predict_pd(r) for r in df.loc[te].to_dict("records")])
    theirs = pd.read_csv(os.environ["NB02_PREDICTIONS"])["pd"].to_numpy()
    assert np.allclose(ours, theirs, atol=1e-6)

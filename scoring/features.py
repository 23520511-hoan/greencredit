"""
Feature preprocessing of the default-risk model (must match Notebook 02 exactly).
This file is hashed into the model manifest: any change here changes the on-chain modelHash.
"""
import numpy as np


def vector(schema: dict, record: dict) -> np.ndarray:
    """Numeric features as given (missing -> NaN, handled by XGBoost), then one-hot categories in schema order."""
    row = []
    for col in schema["numeric"]:
        v = record.get(col)
        row.append(np.nan if v is None or v == "" else float(v))
    for col, cats in schema["categorical"].items():
        value = str(record[col]).upper()
        if value not in cats:
            raise ValueError(f"{col}: unknown value {record[col]!r}, expected one of {cats}")
        row.extend(1.0 if value == c else 0.0 for c in cats)
    return np.array([row], dtype=float)

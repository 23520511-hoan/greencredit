"""Write the compiled ABI to app/abi/GreenLending.json for the Streamlit DApp.   Usage: ape run export_abi"""
import json
from pathlib import Path

from ape import project


def main():
    out = Path(__file__).resolve().parents[1] / "app" / "abi" / "GreenLending.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    abi = [item.model_dump(mode="json", by_alias=True) for item in project.GreenLending.contract_type.abi]
    out.write_text(json.dumps(abi, indent=2))
    print(f"ABI written to {out}")

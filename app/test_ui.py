"""Headless UI test of the Streamlit app on the in-memory demo chain.  Run: pytest app/"""
from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).parent / "app.py")


def click(at, label):
    next(b for b in at.button if b.label == label).click()
    at.run(timeout=60)


def test_ui_full_loan_flow():
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    assert not at.exception
    # lender deposits
    click(at, "Deposit")
    assert any("Deposit: gas" in s.value for s in at.success)
    # borrower requests and gets approved
    next(s for s in at.sidebar.selectbox if s.label == "Act as").set_value("borrower")
    at.run()
    click(at, "Request loan")
    assert any("Request (loan #0)" in s.value for s in at.success)
    click(at, "Score, sign and approve")
    assert any("Approve: gas" in s.value for s in at.success), [e.value for e in at.error]
    click(at, "Repay loan")
    assert any("Repay: gas" in s.value for s in at.success), [e.value for e in at.error]
    click(at, "Re-check decision")
    assert not at.exception
    assert '"consistent": true' in at.json[0].value

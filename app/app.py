"""GreenCredit DApp.   Run:  streamlit run app/app.py
Modes: a local node (e.g. Geth dev at http://127.0.0.1:8545) or an in-memory demo chain.
Private keys typed here are for local development chains only."""
import json
import os
from pathlib import Path

import pandas as pd
import streamlit as st
from eth_account import Account
from web3 import Web3

import actions
import chain
import demo_chain
from scoring import ScoringService, new_application

st.set_page_config(page_title="GreenCredit", layout="wide")
st.title("GreenCredit")
st.caption("Green lending with AI default-risk tiers and ESG-linked terms. ESG groups are simulated.")

# ------------------------------------------------------------------ connection
mode = st.sidebar.radio("Network", ["In-memory demo chain", "Local node (RPC)"])
if mode == "In-memory demo chain":
    if "demo" not in st.session_state:
        st.session_state.demo = demo_chain.start()
    w3, address = st.session_state.demo
    keys = demo_chain.DEMO_KEYS
    signer_key = demo_chain.SIGNER_KEY
    st.sidebar.success(f"Demo contract {address[:10]}...")
    if st.sidebar.button("Advance time 40 days"):
        demo_chain.time_travel(w3, 40)
        st.sidebar.info("Chain time moved forward 40 days.")
else:
    env_file = Path(__file__).resolve().parents[1] / ".env.demo"      # written by `ape run geth_demo_setup`
    env = dict(l.split("=", 1) for l in env_file.read_text().split() if "=" in l) if env_file.exists() else {}
    rpc = st.sidebar.text_input("RPC URL", "http://127.0.0.1:8545")
    address = st.sidebar.text_input("GreenLending address", env.get("CONTRACT_ADDRESS", ""))
    w3 = Web3(Web3.HTTPProvider(rpc))
    if not w3.is_connected() or not address:
        st.info("Start the node, run `ape run geth_demo_setup`, then reload this page.")
        st.stop()
    if env:
        keys = {"admin / lender": env["ADMIN_LENDER_KEY"], "borrower": env["BORROWER_KEY"], "second lender": env["LENDER2_KEY"]}
    else:
        keys = {"account": st.sidebar.text_input("Your private key (local chains only)", type="password")}
    signer_key = env.get("SIGNER_PRIVATE_KEY") or os.environ.get("SIGNER_PRIVATE_KEY", "")
c = chain.contract(w3, address)
role = st.sidebar.selectbox("Act as", list(keys))
key = keys[role]
if key:
    st.sidebar.write(f"Address: `{Account.from_key(key).address}`")
    st.sidebar.write(f"Balance: {w3.eth.get_balance(Account.from_key(key).address) / 1e18:.4f} ETH")


@st.cache_resource
def service(k):
    return ScoringService(signer_key=k or None)


svc = service(signer_key)


def show(res, label):
    if res.status == 1:
        st.success(f"{label}: gas {res.gas_used:,}, confirmed in {res.seconds:.2f} s, tx {res.tx_hash[:12]}...")
    else:
        st.error(f"{label} failed (tx {res.tx_hash[:12]}...)")


def run(label, fn, *a):
    try:
        show(fn(*a), label)
    except Exception as e:  # revert reasons come back as exceptions
        st.error(f"{label} rejected: {e}")


tab_dash, tab_borrow, tab_lend, tab_admin, tab_audit = st.tabs(["Pool", "Borrower", "Lender", "Admin", "Audit"])

# ------------------------------------------------------------------ pool
with tab_dash:
    ov = chain.pool_overview(c)
    m = st.columns(4)
    m[0].metric("Pool value (ETH)", f"{ov['pool_value_eth']:.4f}")
    m[1].metric("Free liquidity (ETH)", f"{ov['available_liquidity_eth']:.4f}")
    m[2].metric("Outstanding principal (ETH)", f"{ov['outstanding_principal_eth']:.4f}")
    m[3].metric("Loans", ov["loans"])
    if ov["paused"]:
        st.warning("Paused: no new deposits, requests or approvals.")
    st.subheader("Tier table (on-chain)")
    st.dataframe(chain.tier_table(c), hide_index=True)
    st.subheader("Loans")
    st.dataframe(chain.loans(c), hide_index=True)

# ------------------------------------------------------------------ borrower
with tab_borrow:
    st.subheader("1. Application (stays off-chain; only its hash is stored)")
    f = st.columns(4)
    record = {
        "person_income": f[0].number_input("Annual income (USD)", 1000, 2_000_000, 60000, step=1000),
        "person_emp_length": f[1].number_input("Employment length (years)", 0, 60, 5),
        "loan_amnt": f[2].number_input("Loan amount in the application (USD)", 500, 35000, 8000, step=500),
        "cb_person_cred_hist_length": f[3].number_input("Credit history (years)", 0, 30, 5),
        "person_home_ownership": f[0].selectbox("Home ownership", ["RENT", "OWN", "MORTGAGE", "OTHER"]),
        "loan_intent": f[1].selectbox("Loan intent", ["EDUCATION", "MEDICAL", "VENTURE", "PERSONAL", "DEBTCONSOLIDATION", "HOMEIMPROVEMENT"]),
        "cb_person_default_on_file": f[2].selectbox("Previous default on file", ["N", "Y"]),
    }
    record["loan_percent_income"] = round(record["loan_amnt"] / record["person_income"], 2)
    if "salt" not in st.session_state or st.button("New application (new salt)"):
        st.session_state.salt = new_application({})["salt"]
    record["salt"] = st.session_state.salt   # random, kept off-chain with the record; stops hash guessing
    st.caption(f"Record salt: `{record['salt']}` (keep it with the record; it is needed for an audit)")
    esg_score = f[3].number_input("ESG risk score (simulated; lower = lower risk)", 0.0, 60.0, 15.0)
    d = svc.decide(record, esg_score)
    rate = chain.tier_table(c)
    st.info(f"Predicted PD {d.pd:.1%} → tier **{d.tier_name}**, ESG group **{d.esg_name}**")
    if d.tier:
        row = rate.iloc[d.tier - 1]
        st.write(f"Required collateral {row.collateral_pct:.0f}% · base rate {row.base_rate_pct:.1f}% "
                 f"(ESG adjustment {(-1 if d.esg_group == 1 else 1 if d.esg_group == 3 else 0):+d} pp)")

    st.subheader("2. Request the loan on-chain")
    g = st.columns(3)
    amount = actions.loan_eth(record)
    g[0].metric("Loan (ETH, from the application at 1 ETH = 10,000 USD)", f"{amount:.4f}")
    days = g[1].number_input("Duration (days)", 1, 365, 30)
    collateral = g[2].number_input("Collateral (ETH)", 0.0, 100.0, 0.5)
    if st.button("Request loan"):
        try:
            loan_id, res = actions.request_loan(w3, c, key, days, collateral, record)
            show(res, f"Request (loan #{loan_id})")
            st.session_state.last_record = record
        except Exception as e:
            st.error(f"Request rejected: {e}")

    st.subheader("3. Get the signed attestation and approve")
    loan_id = st.number_input("Loan id", 0, 10_000, max(0, chain.pool_overview(c)["loans"] - 1))
    if st.button("Score, sign and approve"):
        if d.tier == 0:
            st.error("Rejected by the model (PD ≥ 40%): no attestation is issued.")
        else:
            try:
                dec = actions.score_and_sign(w3, c, svc, key, loan_id, record, esg_score)
                run("Approve", actions.approve, w3, c, key, loan_id, dec)
            except ValueError as e:
                st.error(f"No attestation: {e}")

    st.subheader("4. Repay or cancel")
    h = st.columns(2)
    if h[0].button("Repay loan"):
        run("Repay", actions.repay, w3, c, key, loan_id)
    if h[1].button("Cancel request"):
        run("Cancel", actions.cancel, w3, c, key, loan_id)

# ------------------------------------------------------------------ lender
with tab_lend:
    addr = Account.from_key(key).address if key else None
    if addr:
        st.write(f"Your shares: {c.functions.shares(addr).call() / 1e18:.4f}")
    dep = st.number_input("Deposit (ETH)", 0.01, 1000.0, 5.0)
    if st.button("Deposit"):
        run("Deposit", actions.deposit, w3, c, key, dep)
    if st.button("Withdraw all shares") and addr:
        run("Withdraw", actions.withdraw, w3, c, key, c.functions.shares(addr).call())
    liq = st.number_input("Liquidate overdue loan id", 0, 10_000, 0)
    if st.button("Liquidate"):
        run("Liquidate", actions.liquidate, w3, c, key, liq)

# ------------------------------------------------------------------ admin
with tab_admin:
    st.write(f"Admin: `{c.functions.admin().call()}` · Signer: `{c.functions.signer().call()}`")
    a = st.columns(2)
    if a[0].button("Pause"):
        run("Pause", actions.set_paused, w3, c, key, True)
    if a[1].button("Unpause"):
        run("Unpause", actions.set_paused, w3, c, key, False)
    t = st.columns(4)
    tier = t[0].selectbox("Tier", [1, 2, 3], format_func=lambda x: "ABC"[x - 1])
    col = t[1].number_input("Collateral %", 0.0, 100.0, 20.0)
    rt = t[2].number_input("Base rate %", 0.0, 100.0, 7.0)
    if t[3].button("Update tier"):
        run("Set tier", actions.set_tier, w3, c, key, tier, col, rt)

# ------------------------------------------------------------------ audit
with tab_audit:
    st.write(f"Published model manifest hash (on-chain modelHash): `{svc.model_hash}`")
    st.caption("The manifest pins the model file, feature schema, preprocessing code and XGBoost version.")
    st.dataframe(chain.approvals(c), hide_index=True)
    aid = st.number_input("Loan id to audit", 0, 10_000, 0, key="aid")
    txt = st.text_area("Applicant record (JSON)", json.dumps(st.session_state.get("last_record", {}), indent=1))
    if st.button("Re-check decision"):
        try:
            st.json(actions.audit(c, aid, json.loads(txt), svc))
        except Exception as e:
            st.error(str(e))

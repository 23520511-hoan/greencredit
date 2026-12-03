"""
Sepolia runs for T5-02 (confirmation latency and cost, H7) and T6-03 (repaid + liquidated loan with audit, H4).
App environment. One funded Sepolia account plays lender, borrower and liquidator; a throw-away signer key is
generated at deploy time. Keys are read from the environment or typed at the prompt and are never printed;
the state file .sepolia_state.json (contract address, throw-away signer key) is ignored by Git.

  export SEPOLIA_RPC_URL=https://eth-sepolia.g.alchemy.com/v2/<your key>     # or Infura
  export SEPOLIA_PRIVATE_KEY=0x...        # optional: you are asked for it if missing (input hidden)

  1. python scripts/sepolia_run.py deploy                      # deploy, grace = 1 day, deposit 0.01 ETH (minimum first deposit)
  2. python scripts/sepolia_run.py latency --window 1          # 15 x (deposit, request, approve, repay)
     python scripts/sepolia_run.py latency --window 2          # same, in a second time window (e.g. evening)
  3. python scripts/sepolia_run.py t6 --run 1                  # (also --run 2, --run 3) one repaid + one defaulting loan
  4. (>= 1 day + 2 min later)  python scripts/sepolia_run.py finish   # liquidate, check pool value, audit

Each command saves results/logs/<machine>/<T5-02|T6-03>/... with the run date, machine and versions.
Cost estimate: about 0.03-0.1 SepoliaETH in gas at 1-3 gwei; 0.011 ETH is locked in the pool and returned by
`python scripts/sepolia_run.py withdraw` at the end.
"""
import argparse
import getpass
import json
import os
import statistics
import sys
import time
from pathlib import Path

from eth_account import Account
from web3 import Web3

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "app"), str(ROOT / "analysis" / "week5")]
import chain as chain_mod  # noqa: E402
from runmeta import save  # noqa: E402
from scoring import ScoringService, new_application  # noqa: E402
from scripts.signer import hash_input_record, principal_wei, sign_attestation  # noqa: E402

STATE = ROOT / ".sepolia_state.json"
ABI = chain_mod.ABI
BYTECODE = (ROOT / "app" / "abi" / "GreenLending.bin").read_text().strip()
DAY = 86400
WEI_PER_USD_TESTNET = 10 ** 11            # 8,000 USD -> 0.0008 ETH (saves test ETH; the mainnet-like scale is 10**14)
LAT_PRINCIPAL = 10 ** 15                  # 0.001 ETH loans for the latency runs (registered in Week 4)
LAT_DURATION = 120                        # seconds
APPLICANT = {"person_income": 60000, "person_emp_length": 5, "loan_amnt": 8000, "cb_person_cred_hist_length": 5,
             "person_home_ownership": "RENT", "loan_intent": "EDUCATION", "cb_person_default_on_file": "N",
             "loan_percent_income": 0.13}
RESEND_AFTER = 180                        # seconds without a receipt -> re-send same nonce, +12.5% fees


class Sepolia:
    def __init__(self):
        url = os.environ.get("SEPOLIA_RPC_URL") or input("Sepolia RPC URL: ").strip()
        from urllib.parse import urlparse
        self.rpc_host = urlparse(url).netloc            # provider host only; the API key in the path is never saved
        self.w3 = Web3(Web3.HTTPProvider(url, request_kwargs={"timeout": 60}))
        self.chain_id = self.w3.eth.chain_id
        assert self.chain_id == 11155111, "not Sepolia"
        key = os.environ.get("SEPOLIA_PRIVATE_KEY") or getpass.getpass("Sepolia private key (hidden): ").strip()
        self.acct = Account.from_key(key)
        self.state = json.loads(STATE.read_text()) if STATE.exists() else {}
        self.c = self.w3.eth.contract(address=self.state["contract"], abi=ABI) if "contract" in self.state else None
        # A hosted RPC URL is served by several nodes that can be a few blocks apart, so a read sent right after
        # a receipt may see the old state. Nonces are therefore counted locally, reads that depend on the last
        # transaction are made at its block, and gas is estimated again until a node that has that block answers.
        self.nonce = None
        self.last_block = None
        self.last_receipt = None

    def save_state(self):
        STATE.write_text(json.dumps(self.state, indent=1))

    def send(self, fn=None, value=0, deploy=False):
        """Send, wait for 1 confirmation (receipt), re-send with higher fees if stuck. Returns a timing record."""
        w3 = self.w3
        if self.nonce is None:
            self.nonce = w3.eth.get_transaction_count(self.acct.address, "pending")
        nonce = self.nonce
        base = w3.eth.get_block("latest").baseFeePerGas
        try:
            tip = max(w3.eth.max_priority_fee, Web3.to_wei(1, "gwei"))
        except Exception:
            tip = Web3.to_wei(1, "gwei")
        params = {"from": self.acct.address, "value": value, "nonce": nonce, "chainId": self.chain_id,
                  "maxPriorityFeePerGas": tip, "maxFeePerGas": 2 * base + tip, "gas": 1}
        tx = (w3.eth.contract(abi=ABI, bytecode=BYTECODE).constructor(self.state["signer_address"]) if deploy
              else fn).build_transaction(params)
        del tx["gas"]
        tx["gas"] = int(self.retry(lambda: w3.eth.estimate_gas(tx)) * 1.2)
        t0 = time.time()
        sent_block = w3.eth.block_number
        h = w3.eth.send_raw_transaction(self.acct.sign_transaction(tx).raw_transaction)
        self.nonce += 1
        resends = 0
        while True:
            try:
                r = w3.eth.get_transaction_receipt(h)
                if r is not None:
                    break
            except Exception:
                pass
            if time.time() - t0 > RESEND_AFTER * (resends + 1):
                resends += 1
                tx["maxPriorityFeePerGas"] = int(tx["maxPriorityFeePerGas"] * 1.125) + 1
                tx["maxFeePerGas"] = int(tx["maxFeePerGas"] * 1.125) + 1
                try:
                    h = w3.eth.send_raw_transaction(self.acct.sign_transaction(tx).raw_transaction)
                except Exception:
                    pass
            time.sleep(0.5)
        seconds = time.time() - t0
        self.last_block, self.last_receipt = r.blockNumber, r
        return {"tx": h.hex(), "status": r.status, "gas_used": r.gasUsed, "effective_gas_price": r.effectiveGasPrice,
                "cost_wei": r.gasUsed * r.effectiveGasPrice, "seconds": round(seconds, 2), "block": r.blockNumber,
                "blocks_waited": r.blockNumber - sent_block, "resends": resends, "contract": r.contractAddress,
                "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t0))}

    def retry(self, f, wait=60):
        """Call f() until it succeeds or `wait` seconds pass (a lagging node answers 'header not found' or reverts)."""
        t0 = time.time()
        while True:
            try:
                return f()
            except Exception:
                if time.time() - t0 > wait:
                    raise
                time.sleep(2)

    def call(self, fn):
        """Read at the block of the last receipt, so the read includes our own last transaction."""
        return self.retry(lambda: fn.call(block_identifier=self.last_block or "latest"))

    def requested_id(self):
        """Loan id from the LoanRequested event of the last receipt (not from a separate loan_count read)."""
        from web3.logs import DISCARD
        return self.c.events.LoanRequested().process_receipt(self.last_receipt, errors=DISCARD)[0]["args"]["loan_id"]

    def sign(self, loan_id, tier, esg, model_hash, nonce):
        loan = self.call(self.c.functions.loans(loan_id))
        expiry = self.w3.eth.get_block("latest").timestamp + 3600
        s = sign_attestation(self.state["signer_key"], chain_id=self.chain_id, contract=self.c.address,
                             borrower=self.acct.address, loan_id=loan_id, principal=loan[1], duration=loan[3],
                             tier=tier, esg_group=esg, model_hash=model_hash, input_hash=loan[4], nonce=nonce,
                             expiry=expiry)
        return (loan_id, tier, esg, model_hash, nonce, expiry, s["v"], s["r"], s["s"])

    def next_nonce(self):
        self.state["att_nonce"] = self.state.get("att_nonce", 0) + 1
        self.save_state()
        return self.state["att_nonce"]


def cmd_deploy(s: Sepolia, args):
    signer = Account.create()
    s.state = {"signer_key": signer.key.hex(), "signer_address": signer.address, "deposits_wei": 0, "t6": {}}
    rec = s.send(deploy=True)
    s.state["contract"] = rec["contract"]
    s.save_state()
    s.c = s.w3.eth.contract(address=rec["contract"], abi=ABI)
    g = s.send(s.c.functions.set_grace_period(DAY))
    d = s.send(s.c.functions.deposit(), value=Web3.to_wei(0.01, "ether"))
    s.state["deposits_wei"] += Web3.to_wei(0.01, "ether")
    s.save_state()
    print(f"deployed {rec['contract']} (gas {rec['gas_used']:,}); grace 1 day; pool 0.01 ETH")
    save("T5-02", "deploy", {"rpc": s.rpc_host, "deploy": rec, "set_grace_period": g, "deposit": d, "contract": rec["contract"]})


def cmd_latency(s: Sepolia, args):
    rows = []
    model_hash = b"\x22" * 32
    for i in range(args.n):
        d = s.send(s.c.functions.deposit(), value=10 ** 14)
        s.state["deposits_wei"] += 10 ** 14
        q = s.send(s.c.functions.request_loan(LAT_PRINCIPAL, LAT_DURATION, (i + 1).to_bytes(32, "big")),
                   value=LAT_PRINCIPAL // 2)
        lid = s.requested_id()
        a = s.send(s.c.functions.approve_loan(*s.sign(lid, 1, 2, model_hash, s.next_nonce())))
        due = s.call(s.c.functions.amount_due(lid))
        r = s.send(s.c.functions.repay_loan(lid), value=due)
        for name, rec in [("deposit", d), ("request_loan", q), ("approve_loan", a), ("repay_loan", r)]:
            rows.append({"function": name, "iteration": i, "rpc": s.rpc_host, **rec})
        print(f"{i + 1}/{args.n}: " + "  ".join(f"{n} {x['seconds']:.1f}s" for n, x in
                                                  [("dep", d), ("req", q), ("app", a), ("rep", r)]), flush=True)
    s.save_state()
    summary = {}
    for f in ("deposit", "request_loan", "approve_loan", "repay_loan"):
        xs = sorted(x["seconds"] for x in rows if x["function"] == f)
        summary[f] = {"n": len(xs), "median_s": statistics.median(xs), "p95_s": xs[int(0.95 * (len(xs) - 1) + 0.5)],
                      "max_s": xs[-1], "mean_gas": statistics.mean(x["gas_used"] for x in rows if x["function"] == f),
                      "mean_cost_eth": statistics.mean(x["cost_wei"] for x in rows if x["function"] == f) / 1e18}
    save("T5-02", f"latency_window{args.window}", {"window": args.window, "summary": summary, "tx": rows},
         {"iterations": args.n, "principal_wei": LAT_PRINCIPAL, "duration_s": LAT_DURATION})
    print(json.dumps(summary, indent=1))


def cmd_t6(s: Sepolia, args):
    svc = ScoringService(signer_key=s.state["signer_key"], wei_per_usd=WEI_PER_USD_TESTNET)
    out = {"run": args.run, "loans": {}}
    for role in ("repaid", "defaults"):
        record = new_application(APPLICANT)
        principal = principal_wei(record, WEI_PER_USD_TESTNET)
        q = s.send(s.c.functions.request_loan(principal, LAT_DURATION, hash_input_record(record)),
                   value=principal * 8 // 10)                             # enough collateral for any tier
        lid = s.requested_id()
        dec = svc.decide(record, 15.0, borrower=s.acct.address, loan_id=lid, principal=principal,
                         duration=LAT_DURATION, contract=s.c.address, chain_id=s.chain_id, nonce=s.next_nonce(),
                         expiry=s.retry(lambda: s.w3.eth.get_block(s.last_block)).timestamp + 3600)
        att = dec.attestation
        a = s.send(s.c.functions.approve_loan(lid, dec.tier, dec.esg_group, bytes.fromhex(dec.model_hash[2:]),
                                              att["nonce"], att["expiry"], att["v"], att["r"], att["s"]))
        entry = {"loan_id": lid, "tier": dec.tier, "pd": round(dec.pd, 4), "request": q, "approve": a,
                 "record": record}
        if role == "repaid":
            entry["repay"] = s.send(s.c.functions.repay_loan(lid), value=s.call(s.c.functions.amount_due(lid)))
        out["loans"][role] = entry
        print(f"run {args.run}: {role} loan {lid} tier {dec.tier} ok", flush=True)
    s.state["t6"][str(args.run)] = out
    s.save_state()
    save("T6-03", f"run{args.run}_start", {k: v for k, v in out.items()})


def expected_pool_value(s: Sepolia):
    now = s.retry(lambda: s.w3.eth.get_block(s.last_block or "latest")).timestamp
    total = s.state["deposits_wei"] - s.state.get("withdrawn_wei", 0)
    for lid in range(s.call(s.c.functions.loan_count())):
        ln = dict(zip(chain_mod.LOAN_FIELDS, s.call(s.c.functions.loans(lid))))
        interest = ln["principal"] * ln["rate_bps"] * ln["duration"] // (10_000 * 365 * DAY)
        wd = max(ln["principal"] - ln["collateral"], 0)
        if ln["status"] == 4:
            total += interest
        elif ln["status"] == 8 or (ln["status"] == 2 and now // DAY >= ln["due"] // DAY + 1):
            total -= wd
    return total


def cmd_finish(s: Sepolia, args):
    svc = ScoringService(signer_key=s.state["signer_key"], wei_per_usd=WEI_PER_USD_TESTNET)
    import actions                                                          # noqa: E402
    for run, out in s.state["t6"].items():
        d = out["loans"]["defaults"]
        if "liquidate" not in d:
            d["liquidate"] = s.send(s.c.functions.liquidate_loan(d["loan_id"]))
        res = {"run": int(run)}
        for role in ("repaid", "defaults"):
            ln = out["loans"][role]
            res[f"{role}_status"] = chain_mod.STATUS[s.call(s.c.functions.loans(ln["loan_id"]))[11]]
            res[f"{role}_audit"] = actions.audit(s.c, ln["loan_id"], ln["record"], svc)
            res[f"{role}_audit_wrong_salt"] = actions.audit(s.c, ln["loan_id"], {**ln["record"], "salt": "00" * 16}, svc)
        pv, exp = s.call(s.c.functions.pool_value()), expected_pool_value(s)
        res.update({"pool_value_wei": pv, "expected_wei": exp, "difference_wei": pv - exp,
                    "liquidate": d["liquidate"]})
        res["passed"] = (res["repaid_status"] == "REPAID" and res["defaults_status"] == "DEFAULTED" and pv == exp
                         and res["repaid_audit"]["consistent"] and res["defaults_audit"]["consistent"]
                         and not res["repaid_audit_wrong_salt"]["input_hash_matches"])
        print(f"run {run}: {res['repaid_status']} / {res['defaults_status']} | diff {pv - exp} wei | "
              f"passed {res['passed']}")
        save("T6-03", f"run{run}_finish", res)
    s.save_state()


def cmd_withdraw(s: Sepolia, args):
    sh = s.c.functions.shares(s.acct.address).call()
    amount = sh * s.c.functions.pool_value().call() // s.c.functions.total_shares().call()
    rec = s.send(s.c.functions.withdraw(sh))
    s.state["withdrawn_wei"] = s.state.get("withdrawn_wei", 0) + amount
    s.save_state()
    print(f"withdrew {amount / 1e18:.6f} ETH")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("deploy")
    p = sub.add_parser("latency")
    p.add_argument("--window", type=int, required=True)
    p.add_argument("--n", type=int, default=15)
    p = sub.add_parser("t6")
    p.add_argument("--run", type=int, required=True)
    sub.add_parser("finish")
    sub.add_parser("withdraw")
    args = ap.parse_args()
    s = Sepolia()
    {"deploy": cmd_deploy, "latency": cmd_latency, "t6": cmd_t6, "finish": cmd_finish, "withdraw": cmd_withdraw}[args.cmd](s, args)


if __name__ == "__main__":
    main()

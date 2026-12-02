"""
Week 5 experiment T5-01 (H6): gas per function by pool size, first write vs later calls, and the cost of the
Week 5 fixes against the Week 4 contract (baseline). Also the cost of the write-down sync loop as a function of
the number of days since the pool was last touched (new in Week 5).

For each contract and each pool size N in {1, 100, 1000, 5385} earlier loans: 10 calls each of deposit,
request_loan, approve_loan, repay_loan, liquidate_loan, cancel_request and withdraw with different amounts.

Run (app environment, repository root):  python analysis/week5/exp_gas.py [--sizes 1 100 1000 5385]
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
from eth_account import Account
from eth_account.messages import encode_typed_data
from web3 import EthereumTesterProvider, Web3

sys.path.insert(0, str(Path(__file__).parent))
from runmeta import ROOT, save  # noqa: E402

sys.path.insert(0, str(ROOT))
from scripts.signer import sign_attestation  # noqa: E402

ETH = 10 ** 18
DAY = 86400
KEY = "0x" + "d0" * 32
MH = b"\x22" * 32
CONTRACTS = {"week5": ROOT / "contracts" / "GreenLending.vy",
             "week4_baseline": ROOT / "analysis" / "week5" / "baseline" / "GreenLending_week4.vy"}
OLD_TYPES = [{"name": n, "type": t} for n, t in [("borrower", "address"), ("loanId", "uint256"), ("tier", "uint8"),
             ("esgGroup", "uint8"), ("modelHash", "bytes32"), ("inputHash", "bytes32"), ("nonce", "uint256"),
             ("expiry", "uint256")]]


def compile_(path):
    abi = json.loads(subprocess.check_output(["vyper", "-f", "abi", str(path)]).decode())
    code = subprocess.check_output(["vyper", "-f", "bytecode", str(path)]).decode().strip()
    return abi, code


class Pool:
    def __init__(self, version):
        self.version = version
        abi, code = compile_(CONTRACTS[version])
        self.w3 = Web3(EthereumTesterProvider())
        self.t = self.w3.provider.ethereum_tester
        self.admin, self.lender, self.borrower = self.w3.eth.accounts[:3]
        h = self.w3.eth.contract(abi=abi, bytecode=code).constructor(Account.from_key(KEY).address).transact({"from": self.admin})
        r = self.w3.eth.get_transaction_receipt(h)
        self.deploy_gas = r.gasUsed
        self.c = self.w3.eth.contract(address=r.contractAddress, abi=abi)
        self.nonce = 0

    def tx(self, fn, sender, value=0):
        h = fn.transact({"from": sender, "value": value})
        r = self.w3.eth.get_transaction_receipt(h)
        assert r.status == 1
        return r.gasUsed

    def sign(self, loan_id, tier=1, esg=2):
        self.nonce += 1
        loan = self.c.functions.loans(loan_id).call()
        expiry = self.w3.eth.get_block("latest").timestamp + 10 ** 8
        if self.version == "week5":
            s = sign_attestation(KEY, chain_id=self.w3.eth.chain_id, contract=self.c.address, borrower=self.borrower,
                                 loan_id=loan_id, principal=loan[1], duration=loan[3], tier=tier, esg_group=esg,
                                 model_hash=MH, input_hash=loan[4], nonce=self.nonce, expiry=expiry)
        else:
            data = {"types": {"EIP712Domain": [{"name": "name", "type": "string"}, {"name": "version", "type": "string"},
                                               {"name": "chainId", "type": "uint256"},
                                               {"name": "verifyingContract", "type": "address"}],
                              "ScoreAttestation": OLD_TYPES},
                    "primaryType": "ScoreAttestation",
                    "domain": {"name": "GreenLending", "version": "1", "chainId": self.w3.eth.chain_id,
                               "verifyingContract": self.c.address},
                    "message": {"borrower": self.borrower, "loanId": loan_id, "tier": tier, "esgGroup": esg,
                                "modelHash": MH, "inputHash": loan[4], "nonce": self.nonce, "expiry": expiry}}
            sg = Account.sign_message(encode_typed_data(full_message=data), KEY)
            s = {"v": sg.v, "r": sg.r.to_bytes(32, "big"), "s": sg.s.to_bytes(32, "big")}
        return (loan_id, tier, esg, MH, self.nonce, expiry, s["v"], s["r"], s["s"])

    def request(self, amount, days=365, coll_ratio=0.2):
        lid = self.c.functions.loan_count().call()
        g = self.tx(self.c.functions.request_loan(amount, days * DAY, lid.to_bytes(32, "big")), self.borrower,
                    int(amount * coll_ratio) + 1)
        return lid, g

    def approve(self, lid, tier=1, esg=2):
        return self.tx(self.c.functions.approve_loan(*self.sign(lid, tier, esg)), self.borrower)

    def travel(self, days):
        if days <= 0:
            return
        self.t.time_travel(self.w3.eth.get_block("latest").timestamp + int(days * DAY))
        self.t.mine_blocks(1)


def stats(values):
    a = np.array(values)
    return {"n": len(a), "mean": round(float(a.mean()), 1), "min": int(a.min()), "max": int(a.max()),
            "sd": round(float(a.std(ddof=1)), 1) if len(a) > 1 else 0.0}


def measure(p: Pool, calls=10):
    """10 calls of each function on the current pool; earlier loans stay ACTIVE (365 days)."""
    g = {k: [] for k in ["deposit", "request_loan", "approve_loan", "repay_loan", "liquidate_loan", "cancel_request",
                         "withdraw"]}
    for i in range(calls):
        g["deposit"].append(p.tx(p.c.functions.deposit(), p.lender, (i + 1) * ETH // 10))
    rep, liq = [], []
    for i in range(calls):
        lid, gr = p.request((i + 1) * ETH // 100, days=10, coll_ratio=0.8)
        g["request_loan"].append(gr)
        g["approve_loan"].append(p.approve(lid, tier=1 + i % 3, esg=1 + i % 3))
        rep.append(lid)
        lid, _ = p.request((i + 1) * ETH // 100, days=10, coll_ratio=0.8)
        p.approve(lid, tier=1 + i % 3, esg=1 + i % 3)
        liq.append(lid)
    for i in range(calls):
        lid, _ = p.request(ETH // 100, days=30)
        g["cancel_request"].append(p.tx(p.c.functions.cancel_request(lid), p.borrower))
    p.travel(9)                                       # repay before the 10-day loans are due
    for lid in rep:
        g["repay_loan"].append(p.tx(p.c.functions.repay_loan(lid), p.borrower, p.c.functions.amount_due(lid).call()))
    p.travel(5)                                       # 10-day loans are past due + 3-day grace
    for lid in liq:
        g["liquidate_loan"].append(p.tx(p.c.functions.liquidate_loan(lid), p.lender))
    for i in range(calls):
        g["withdraw"].append(p.tx(p.c.functions.withdraw(ETH // 100), p.lender))
    return {k: stats(v) for k, v in g.items()}, {k: v for k, v in g.items()}


def first_calls(version):
    """Gas of the very first call of each function on a fresh contract (empty storage slots)."""
    p = Pool(version)
    out = {"deploy": p.deploy_gas, "deposit": p.tx(p.c.functions.deposit(), p.lender, 1000 * ETH)}
    lid, out["request_loan"] = p.request(ETH, days=30)
    out["approve_loan"] = p.approve(lid)
    out["repay_loan"] = p.tx(p.c.functions.repay_loan(lid), p.borrower, p.c.functions.amount_due(lid).call())
    return out


def sync_cost():
    """Deposit gas after D days without any pool transaction (Week 5 write-down loop)."""
    rows = []
    for days in (0, 1, 7, 30, 90, 365):
        p = Pool("week5")
        p.tx(p.c.functions.deposit(), p.lender, 10 * ETH)
        for i in range(5):                            # five loans with different due dates -> 5 buckets
            lid, _ = p.request(ETH // 10, days=1 + 7 * i)
            p.approve(lid)
        p.travel(days)
        rows.append({"days_since_last_sync": days, "deposit_gas": p.tx(p.c.functions.deposit(), p.lender, ETH)})
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sizes", type=int, nargs="+", default=[1, 100, 1000, 5385])
    ap.add_argument("--baseline-sizes", type=int, nargs="+", default=[1, 100, 1000, 5385])
    args = ap.parse_args()
    out = {"first_call": {v: first_calls(v) for v in CONTRACTS}, "by_size": {}, "raw": {}}
    print(json.dumps(out["first_call"], indent=1), flush=True)
    for version, sizes in [("week5", args.sizes), ("week4_baseline", args.baseline_sizes)]:
        p = Pool(version)
        p.tx(p.c.functions.deposit(), p.lender, 10 ** 5 * ETH)
        made = 0
        out["by_size"][version], out["raw"][version] = {}, {}
        for n in sizes:
            while made < n:                           # earlier loans: 0.1-1.0 ETH, 365 days, stay ACTIVE
                lid, _ = p.request((made % 10 + 1) * ETH // 10)
                p.approve(lid)
                made += 1
            s, raw = measure(p)
            out["by_size"][version][str(n)] = s
            out["raw"][version][str(n)] = raw
            print(version, n, {k: v["mean"] for k, v in s.items()}, flush=True)
    complete = {}
    for version in CONTRACTS:
        for n, s in out["by_size"][version].items():
            complete.setdefault(version, {})[n] = round(s["request_loan"]["mean"] + s["approve_loan"]["mean"]
                                                        + s["repay_loan"]["mean"], 1)
    out["complete_loan_gas"] = complete
    out["sync_cost"] = sync_cost()
    print(json.dumps(out["sync_cost"], indent=1))
    save("T5-01", "gas", out, {"sizes": args.sizes, "baseline_sizes": args.baseline_sizes, "calls_per_config": 10})


if __name__ == "__main__":
    main()

"""
Week 5 experiment T4-10 (added in Week 5, suggested by the lecturer; see results/DEVIATIONS.md):
how the score reaches the contract. Four designs that differ only in approve_loan:

  eip712_week5     our design: borrower submits an EIP-712 attestation of one signer (binds principal and duration)
  eip712_week4     the Week 4 contract: same, but principal and duration are not signed (baseline)
  push_oracle      single-key push oracle: the oracle account calls approve_loan itself (no signature)
  multisig_2of3    the Week 5 attestation signed by 2 of 3 registered signers

For every design the same eight attacks are attempted on a fresh contract; an attack "succeeds" if the
approve transaction goes through. Gas of approve_loan (10 calls) and who pays it are measured as well.

Run (app environment, repository root):  python analysis/week5/exp_oracle_designs.py
"""
import sys
from pathlib import Path

from eth_account import Account
from eth_account.messages import encode_typed_data
from web3 import EthereumTesterProvider, Web3
from web3.exceptions import ContractLogicError

sys.path.insert(0, str(Path(__file__).parent))
from exp_gas import OLD_TYPES, compile_  # noqa: E402
from runmeta import ROOT, save  # noqa: E402

sys.path.insert(0, str(ROOT))
from scripts.signer import build_typed_data  # noqa: E402

ETH, DAY = 10 ** 18, 86400
KEYS = ["0x" + "d1" * 32, "0x" + "d2" * 32, "0x" + "d3" * 32]     # registered signer(s) / oracle
ATTACKER_KEY = "0x" + "e9" * 32
MH = b"\x22" * 32
TTL = 3600
DESIGNS = {
    "eip712_week5": ROOT / "contracts" / "GreenLending.vy",
    "eip712_week4": ROOT / "analysis" / "week5" / "baseline" / "GreenLending_week4.vy",
    "push_oracle": ROOT / "analysis" / "week5" / "designs" / "GreenLending_push.vy",
    "multisig_2of3": ROOT / "analysis" / "week5" / "designs" / "GreenLending_multisig.vy",
}
ATTACKS = [
    ("A1", "forged score (attacker's own key or account)"),
    ("A2", "tier changed by the borrower after scoring"),
    ("A3", "same approval submitted twice"),
    ("A4", "approval reused for another loan"),
    ("A5", "approval reused on another deployment"),
    ("A6", "stale score: submitted 2 h after a 1 h validity"),
    ("A7", "wrong loan amount: scored 1 ETH, requested 5 ETH"),
    ("A8", "one signer / oracle key leaked"),
]
_ABI = {}


class Chain:
    def __init__(self):
        self.w3 = Web3(EthereumTesterProvider())
        self.t = self.w3.provider.ethereum_tester
        self.admin, self.lender, self.borrower, self.funder = self.w3.eth.accounts[:4]
        # signer / oracle / attacker accounts need ETH only for the push oracle (it sends approve itself)
        for k in KEYS + [ATTACKER_KEY]:
            self.w3.eth.send_transaction({"from": self.funder, "to": Account.from_key(k).address, "value": 100 * ETH})

    def deploy(self, design):
        if design not in _ABI:
            _ABI[design] = compile_(DESIGNS[design])
        abi, code = _ABI[design]
        args = [Account.from_key(k).address for k in (KEYS if design == "multisig_2of3" else KEYS[:1])]
        h = self.w3.eth.contract(abi=abi, bytecode=code).constructor(*args).transact({"from": self.admin})
        c = self.w3.eth.contract(address=self.w3.eth.get_transaction_receipt(h).contractAddress, abi=abi)
        c.functions.deposit().transact({"from": self.lender, "value": 50 * ETH})
        return c

    def now(self):
        return self.w3.eth.get_block("latest").timestamp

    def travel(self, seconds):
        self.t.time_travel(self.now() + int(seconds))
        self.t.mine_blocks(1)

    def send_raw(self, fn, key):
        """Transaction signed with a private key (oracle / attacker accounts)."""
        acct = Account.from_key(key)
        fn.call({"from": acct.address})       # raises ContractLogicError with the revert reason
        tx = fn.build_transaction({"from": acct.address, "nonce": self.w3.eth.get_transaction_count(acct.address),
                                   "gas": 1_000_000, "maxFeePerGas": 10 ** 10, "maxPriorityFeePerGas": 10 ** 9})
        h = self.w3.eth.send_raw_transaction(acct.sign_transaction(tx).raw_transaction)
        return self.w3.eth.get_transaction_receipt(h)


def request(ch, c, principal=ETH, collateral=None, who=None):
    lid = c.functions.loan_count().call()
    c.functions.request_loan(principal, 30 * DAY, b"\x01" * 32).transact(
        {"from": who or ch.borrower, "value": collateral if collateral is not None else principal})
    return lid


def sig_week5(ch, c, key, lid, principal, duration, tier, esg, nonce, expiry):
    data = build_typed_data(ch.w3.eth.chain_id, c.address, ch.borrower, lid, principal, duration, tier, esg, MH,
                            b"\x01" * 32, nonce, expiry)
    s = Account.sign_message(encode_typed_data(full_message=data), key)
    return s.v, s.r.to_bytes(32, "big"), s.s.to_bytes(32, "big")


def sig_week4(ch, c, key, lid, tier, esg, nonce, expiry):
    data = {"types": {"EIP712Domain": [{"name": "name", "type": "string"}, {"name": "version", "type": "string"},
                                       {"name": "chainId", "type": "uint256"},
                                       {"name": "verifyingContract", "type": "address"}],
                      "ScoreAttestation": OLD_TYPES},
            "primaryType": "ScoreAttestation",
            "domain": {"name": "GreenLending", "version": "1", "chainId": ch.w3.eth.chain_id,
                       "verifyingContract": c.address},
            "message": {"borrower": ch.borrower, "loanId": lid, "tier": tier, "esgGroup": esg, "modelHash": MH,
                        "inputHash": b"\x01" * 32, "nonce": nonce, "expiry": expiry}}
    s = Account.sign_message(encode_typed_data(full_message=data), key)
    return s.v, s.r.to_bytes(32, "big"), s.s.to_bytes(32, "big")


class Approval:
    """A score issued off-chain for one loan: (loan id, scored principal, tier, esg, nonce, expiry, keys)."""

    def __init__(self, ch, c, design, lid, principal=ETH, tier=1, esg=2, nonce=1, expiry=None, keys=None):
        self.ch, self.c, self.design = ch, c, design
        self.lid, self.principal, self.tier, self.esg, self.nonce = lid, principal, tier, esg, nonce
        self.expiry = expiry or ch.now() + TTL
        self.keys = keys or (KEYS[:2] if design == "multisig_2of3" else KEYS[:1])
        duration = 30 * DAY
        if design == "eip712_week5":
            self.sigs = [sig_week5(ch, c, k, lid, principal, duration, tier, esg, nonce, self.expiry) for k in self.keys[:1]]
        elif design == "multisig_2of3":
            self.sigs = [sig_week5(ch, c, k, lid, principal, duration, tier, esg, nonce, self.expiry) for k in self.keys[:2]]
        elif design == "eip712_week4":
            self.sigs = [sig_week4(ch, c, k, lid, tier, esg, nonce, self.expiry) for k in self.keys[:1]]

    def submit(self, c=None, lid=None, tier=None):
        """Submit on contract c (default: the one it was issued for) for loan lid, optionally claiming another tier."""
        c = c or self.c
        lid = self.lid if lid is None else lid
        tier = self.tier if tier is None else tier
        if self.design == "push_oracle":
            fn = c.functions.approve_loan(lid, self.principal, tier, self.esg, MH)
            return self.ch.send_raw(fn, self.keys[0])
        flat = [x for s in self.sigs for x in s]
        fn = c.functions.approve_loan(lid, tier, self.esg, MH, self.nonce, self.expiry, *flat)
        h = fn.transact({"from": self.ch.borrower})
        return self.ch.w3.eth.get_transaction_receipt(h)


def attempt(f):
    """Run one attack; returns (succeeded, detail)."""
    try:
        r = f()
        if r is None:
            return None, "not applicable"
        return (True, "approve went through") if r.status == 1 else (False, "reverted (status 0)")
    except ContractLogicError as e:
        return False, "revert: " + str(e).split("execution reverted: ")[-1].strip("')\"")[:50]
    except Exception as e:                    # noqa: BLE001  (eth-tester surfaces reverts as TransactionFailed)
        return False, "revert: " + str(e).split("execution reverted: ")[-1].strip("')\"")[:50]


def run_design(design):
    ch = Chain()
    rows = []

    def fresh():
        c = ch.deploy(design)
        return c, request(ch, c)

    # A1 forged score
    c, lid = fresh()
    a = Approval(ch, c, design, lid, keys=[ATTACKER_KEY, ATTACKER_KEY])
    if design == "push_oracle":
        a.keys = [ATTACKER_KEY]
    rows.append(("A1",) + attempt(a.submit))
    # A2 tier changed by the borrower (scored tier C, borrower claims tier A)
    c, lid = fresh()
    a = Approval(ch, c, design, lid, tier=3)
    if design == "push_oracle":    # only the oracle can call: the borrower tries to call with tier A himself
        rows.append(("A2",) + attempt(lambda: ch.w3.eth.get_transaction_receipt(
            c.functions.approve_loan(lid, ETH, 1, 2, MH).transact({"from": ch.borrower}))))
    else:
        rows.append(("A2",) + attempt(lambda: a.submit(tier=1)))
    # A3 same approval twice
    c, lid = fresh()
    a = Approval(ch, c, design, lid)
    a.submit()
    rows.append(("A3",) + attempt(a.submit))
    # A4 reuse for another loan of the same borrower
    c, lid = fresh()
    lid2 = request(ch, c)
    a = Approval(ch, c, design, lid)
    rows.append(("A4",) + (attempt(lambda: None) if design == "push_oracle" else attempt(lambda: a.submit(lid=lid2))))
    # A5 reuse on another deployment (same chain, same loan id)
    c, lid = fresh()
    c2, lid_b = fresh()
    a = Approval(ch, c, design, lid)
    rows.append(("A5",) + (attempt(lambda: None) if design == "push_oracle" else attempt(lambda: a.submit(c=c2, lid=lid_b))))
    # A6 stale score: issued with a 1 h validity, submitted (or mined) 2 h later
    c, lid = fresh()
    a = Approval(ch, c, design, lid)
    ch.travel(2 * 3600)
    rows.append(("A6",) + attempt(a.submit))
    # A7 wrong amount: the service scored a 1 ETH application; the on-chain request is 5 ETH
    c = ch.deploy(design)
    lid = request(ch, c, principal=5 * ETH, collateral=5 * ETH)
    a = Approval(ch, c, design, lid, principal=ETH)
    rows.append(("A7",) + attempt(a.submit))
    # A8 one key leaked: the attacker holds KEYS[0] (and, for the multisig, nothing else)
    c, lid = fresh()
    keys = [KEYS[0], KEYS[0]] if design == "multisig_2of3" else [KEYS[0]]
    a = Approval(ch, c, design, lid, keys=keys)
    if design == "multisig_2of3":
        ok1 = attempt(a.submit)
        b = Approval(ch, c, design, lid, keys=[KEYS[0], ATTACKER_KEY], nonce=2)
        ok2 = attempt(b.submit)
        rows.append(("A8", bool(ok1[0] or ok2[0]), f"{ok1[1]} / {ok2[1]}"))
    else:
        rows.append(("A8",) + attempt(a.submit))

    # gas of approve_loan: 10 calls on one contract (tiers 1-3), who pays
    c = ch.deploy(design)
    gas = []
    for i in range(10):
        lid = request(ch, c, principal=(i + 1) * ETH // 10)
        r = Approval(ch, c, design, lid, principal=(i + 1) * ETH // 10, tier=1 + i % 3, esg=1 + i % 3,
                     nonce=100 + i).submit()
        assert r.status == 1, design
        gas.append(r.gasUsed)
    return rows, gas


def main():
    attack_rows, gas_rows, summary = [], [], {}
    names = dict(ATTACKS)
    for design in DESIGNS:
        rows, gas = run_design(design)
        for aid, ok, detail in rows:
            outcome = "n/a" if ok is None else ("succeeded" if ok else "blocked")
            attack_rows.append({"scenario_id": "T4-10", "design": design, "attack_id": aid, "attack": names[aid],
                                "outcome": outcome, "detail": detail})
        for i, g in enumerate(gas):
            gas_rows.append({"scenario_id": "T4-10", "contract": design, "function": "approve_loan", "call": i,
                             "gas_used": g, "paid_by": "oracle" if design == "push_oracle" else "borrower"})
        blocked = sum(r[1] is False for r in rows)
        applicable = sum(r[1] is not None for r in rows)
        summary[design] = {"blocked": blocked, "applicable": applicable, "mean_approve_gas": sum(gas) / len(gas),
                           "min_gas": min(gas), "max_gas": max(gas)}
        print(design, summary[design], [(r[0], r[1]) for r in rows], flush=True)
    save("T4-10", "oracle_designs", {"attacks": attack_rows, "gas": gas_rows, "summary": summary},
         {"designs": {k: str(v.relative_to(ROOT)) for k, v in DESIGNS.items()}, "ttl_s": TTL, "calls": 10})


if __name__ == "__main__":
    main()

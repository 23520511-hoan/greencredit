"""T6-02 on local Geth: fresh deployment for one run (same result as `ape run geth_demo_setup`, without an Ape account).

Uses the pre-funded developer account of `geth --dev` to fund the three public demo keys, deploys GreenLending
(bytecode app/abi/GreenLending.bin, identical to `vyper -f bytecode contracts/GreenLending.vy` with Vyper 0.4.3) from
the demo admin key with the demo scoring-service key as signer, and writes .env.demo (ignored by Git) for
scripts/t6_flow.py. The keys are public test keys: never use them on a real network.

    python tools/geth_setup.py [--rpc http://127.0.0.1:8545] [--datadir <geth --datadir>]
"""
import argparse
import sys
from pathlib import Path

from eth_account import Account
from web3 import Web3

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
from chain import ABI  # noqa: E402

BYTECODE = (ROOT / "app" / "abi" / "GreenLending.bin").read_text().strip()
DEMO_KEYS = {"ADMIN_LENDER_KEY": "0x" + "a0" * 32, "BORROWER_KEY": "0x" + "b0" * 32, "LENDER2_KEY": "0x" + "c0" * 32}
SIGNER_KEY = "0x" + "d0" * 32


def dev_key(datadir):
    """Private key of the developer account of `geth --dev` (keystore with an empty passphrase), or None."""
    if not datadir:
        return None
    files = sorted((Path(datadir) / "keystore").glob("UTC--*"))
    return Account.decrypt(files[0].read_text(), "") if files else None


def fund(w3, to, datadir=None):
    key = dev_key(datadir)
    if key is None:                                   # unlocked developer account (geth --dev, eth-tester)
        h = w3.eth.send_transaction({"from": w3.eth.accounts[0], "to": to, "value": 10 * 10 ** 18})
    else:                                             # sign locally with the developer key
        acct = Account.from_key(key)
        tx = {"from": acct.address, "to": to, "value": 10 * 10 ** 18, "gas": 21000, "chainId": w3.eth.chain_id,
              "nonce": w3.eth.get_transaction_count(acct.address), "maxFeePerGas": 2 * w3.eth.gas_price + 10 ** 9,
              "maxPriorityFeePerGas": 10 ** 9}
        h = w3.eth.send_raw_transaction(acct.sign_transaction(tx).raw_transaction)
    w3.eth.wait_for_transaction_receipt(h)


def setup(w3, datadir=None):
    for label, key in DEMO_KEYS.items():
        to = Account.from_key(key).address
        fund(w3, to, datadir)
        print(f"funded {label}: {to}")
    admin = Account.from_key(DEMO_KEYS["ADMIN_LENDER_KEY"])
    tx = w3.eth.contract(abi=ABI, bytecode=BYTECODE).constructor(Account.from_key(SIGNER_KEY).address).build_transaction(
        {"from": admin.address, "nonce": w3.eth.get_transaction_count(admin.address), "chainId": w3.eth.chain_id})
    receipt = w3.eth.wait_for_transaction_receipt(w3.eth.send_raw_transaction(admin.sign_transaction(tx).raw_transaction))
    assert receipt.status == 1, "deployment failed"
    lines = [f"CONTRACT_ADDRESS={receipt.contractAddress}", f"SIGNER_PRIVATE_KEY={SIGNER_KEY}"] + \
        [f"{k}={v}" for k, v in DEMO_KEYS.items()]
    (ROOT / ".env.demo").write_text("\n".join(lines) + "\n")
    print(f"GreenLending deployed at {receipt.contractAddress} (gas {receipt.gasUsed:,}); .env.demo written")
    return receipt.contractAddress


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--rpc", default="http://127.0.0.1:8545")
    ap.add_argument("--datadir", default=None)
    a = ap.parse_args()
    w3 = Web3(Web3.HTTPProvider(a.rpc))
    print(f"connected: {w3.client_version}, chain id {w3.eth.chain_id}")
    setup(w3, a.datadir)

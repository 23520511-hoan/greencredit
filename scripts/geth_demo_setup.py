"""
Prepare a live demo of the DApp on a local node (Geth dev, as in the course labs).

  export GREENCREDIT_ACCOUNTS=is355_     # funded Ape account (omit on Ape's test chain)
  export APE_PASSPHRASE=...
  ape run geth_demo_setup --network ethereum:local:http://127.0.0.1:8545

It funds the three demo accounts of app/demo_chain.py, deploys GreenLending with the demo
scoring-service key as signer, and writes the values the DApp needs to .env.demo
(ignored by Git). These are public test keys: never use them on a real network.
"""
import os
from pathlib import Path

from ape import accounts, networks, project
from eth_account import Account

ROOT = Path(__file__).resolve().parents[1]
DEMO_KEYS = {"ADMIN_LENDER_KEY": "0x" + "a0" * 32, "BORROWER_KEY": "0x" + "b0" * 32, "LENDER2_KEY": "0x" + "c0" * 32}
SIGNER_KEY = "0x" + "d0" * 32


def main():
    name = os.environ.get("GREENCREDIT_ACCOUNTS", "").split(",")[0].strip()
    if name:
        funder = accounts.load(name)
        funder.set_autosign(True, passphrase=os.environ["APE_PASSPHRASE"])
    else:
        funder = accounts.test_accounts[0]
    for label, key in DEMO_KEYS.items():
        funder.transfer(Account.from_key(key).address, "10 ether")
        print(f"funded {label}: {Account.from_key(key).address}")
    # deploy from the demo admin key, so every role of the DApp has a usable key
    w3 = networks.provider.web3
    admin = Account.from_key(DEMO_KEYS["ADMIN_LENDER_KEY"])
    ct = project.GreenLending.contract_type
    abi = [i.model_dump(mode="json", by_alias=True) for i in ct.abi]
    tx = w3.eth.contract(abi=abi, bytecode=ct.deployment_bytecode.bytecode).constructor(
        Account.from_key(SIGNER_KEY).address).build_transaction(
        {"from": admin.address, "nonce": w3.eth.get_transaction_count(admin.address), "chainId": w3.eth.chain_id})
    receipt = w3.eth.wait_for_transaction_receipt(w3.eth.send_raw_transaction(admin.sign_transaction(tx).raw_transaction))
    address = receipt["contractAddress"]
    lines = [f"CONTRACT_ADDRESS={address}", f"SIGNER_PRIVATE_KEY={SIGNER_KEY}"] + [f"{k}={v}" for k, v in DEMO_KEYS.items()]
    (ROOT / ".env.demo").write_text("\n".join(lines) + "\n")
    print(f"GreenLending deployed at {address} by the demo admin; values written to .env.demo")

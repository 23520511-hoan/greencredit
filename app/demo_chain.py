"""In-memory demo chain (eth-tester): deploys GreenLending and funds three demo accounts.
Used for rehearsal and as a fallback when no local node is running. Keys are public test keys."""
from pathlib import Path

from eth_account import Account
from web3 import EthereumTesterProvider, Web3

from chain import ABI

BYTECODE = (Path(__file__).parent / "abi" / "GreenLending.bin").read_text().strip()
DEMO_KEYS = {"admin / lender": "0x" + "a0" * 32, "borrower": "0x" + "b0" * 32, "second lender": "0x" + "c0" * 32}
SIGNER_KEY = "0x" + "d0" * 32   # scoring service key (demo only)


def start():
    w3 = Web3(EthereumTesterProvider())
    funder = w3.eth.accounts[0]
    for k in DEMO_KEYS.values():
        w3.eth.send_transaction({"from": funder, "to": Account.from_key(k).address, "value": 100 * 10 ** 18})
    admin = Account.from_key(DEMO_KEYS["admin / lender"])
    tx = w3.eth.contract(abi=ABI, bytecode=BYTECODE).constructor(Account.from_key(SIGNER_KEY).address).build_transaction(
        {"from": admin.address, "nonce": w3.eth.get_transaction_count(admin.address), "chainId": w3.eth.chain_id})
    h = w3.eth.send_raw_transaction(admin.sign_transaction(tx).raw_transaction)
    address = w3.eth.wait_for_transaction_receipt(h).contractAddress
    return w3, address


def time_travel(w3, days: float):
    tester = w3.provider.ethereum_tester
    tester.time_travel(w3.eth.get_block("latest").timestamp + int(days * 86400))
    tester.mine_blocks(1)

"""
Deploy GreenLending and seed the pool.

    export SIGNER_ADDRESS=0x...            # public address of the scoring service
    export GREENCREDIT_ACCOUNTS=is355_     # Ape account used as admin (Geth); omit on the test chain
    export APE_PASSPHRASE=...
    ape run deploy --network ethereum:local:http://127.0.0.1:8545
"""
import os

from ape import accounts, project

ETH = 10 ** 18


def main():
    name = os.environ.get("GREENCREDIT_ACCOUNTS", "").split(",")[0].strip()
    if name:
        admin = accounts.load(name)
        admin.set_autosign(True, passphrase=os.environ["APE_PASSPHRASE"])
    else:
        admin = accounts.test_accounts[0]
    signer = os.environ.get("SIGNER_ADDRESS")
    if not signer:
        raise SystemExit("Set SIGNER_ADDRESS to the public address of the attestation signer.")
    lending = admin.deploy(project.GreenLending, signer)
    lending.deposit(sender=admin, value=int(float(os.environ.get("SEED_ETH", "1")) * ETH))
    print(f"GreenLending deployed at {lending.address}")
    print(f"admin {admin.address} | signer {lending.signer()} | pool {lending.pool_value() / ETH} ETH")

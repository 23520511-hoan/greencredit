## Latest local verification (2 December 2026)

Environment: WSL Ubuntu, Python 3.12.16, eth-ape 0.8.52,
Vyper 0.4.3 and Hypothesis 6.170.27.

- Unit tests: 62 passed in 28.82 seconds.
- Quick stateful fuzzing: 25 examples, up to 30 stateful steps each;
  passed in 263.92 seconds.
- Thorough stateful fuzzing: 200 examples, up to 50 stateful steps each;
  passed in 3512.85 seconds (58 minutes 32.85 seconds). Hypothesis
  reported 5 invalid test cases and no failures.
- Total pytest items across these runs: 63 (62 unit tests and 1
  stateful fuzz test; fuzz examples are reported separately above).

The fuzz test signs attestations with principal and duration.
Its pool-value invariant independently deducts overdue write-downs
from the accounting model at the first day boundary after the due date.
Time jumps mine a block and synchronise write-down buckets.

No violations of the accounting invariants were found in the completed
fuzz runs. These results do not establish the absence of other
vulnerabilities.

## Earlier local verification (previously recorded figures)

The date of this earlier run was not recorded. It reported 40 unit tests
passed, quick stateful fuzzing in 259.56 seconds, and thorough stateful
fuzzing in 2921.85 seconds (48 minutes 41 seconds), configured for 200
examples with up to 50 stateful steps per example. Total: 41 pytest items
(40 unit tests and 1 stateful fuzz test).

# Security analysis of GreenLending.vy

Contract: `contracts/GreenLending.vy`, Vyper 0.4.3. Analysis date: 18 November 2026.

## 1. Tools and results

| Tool | What it does | Result |
| --- | --- | --- |
| **Slither 0.11.6** | Static analysis of the source | **Could not run**: Slither officially supports Vyper 0.3.7 only; with 0.4.3 its compiler front-end (crytic-compile) fails while reading the source map. Recorded as a tooling limitation. |
| **Mythril 0.24.8**, default (gas-optimised) build | Symbolic execution of the runtime bytecode (`--bin-runtime`), 2 transactions deep; re-run on 19/11/2026 after the `cash` fix with the same result | 1 finding: SWC-127 "jump to an arbitrary instruction" at PC 23 in the dispatcher. **False positive** (Section 2). Report: `docs/security/mythril_default_build.md` |
| **Mythril 0.24.8**, unoptimised build (`vyper -O none`, same source) | Same analysis with a linear function dispatcher, so the symbolic engine reaches every function body | **No issues detected.** Report: `docs/security/mythril_unoptimised_build.md` |
Vyper 0.4 compiles the function dispatcher as a jump table. The first instructions of the runtime code are:

```
PUSH0 CALLDATALOAD PUSH1 0xE0 SHR            ; 4-byte function selector
PUSH1 0x02 PUSH1 0x1F DUP3 AND PUSH1 0x01 SHL ; bucket = selector & 0x1F
PUSH2 0x21C9 ADD PUSH1 0x1E CODECOPY          ; read the bucket's target from a table inside the code
PUSH0 MLOAD JUMP                              ; PC 23: jump to that target
```

The jump target depends on calldata, which is what Mythril flags, but it is always an entry of a fixed table compiled into the contract, and every entry is a valid `JUMPDEST` that then checks the full selector. The caller cannot choose an arbitrary destination. The unoptimised build, which dispatches with plain comparisons, shows no finding.

## 3. Manual review against common vulnerability classes

| Class | Status in GreenLending |
| --- | --- |
| Reentrancy (SWC-107) | `@nonreentrant` on every function that sends ETH; state is updated before `send` |
| Integer overflow / underflow (SWC-101) | Vyper checks arithmetic and reverts on overflow |
| Access control (SWC-105/106) | Admin functions check `msg.sender == admin`; approve, repay and cancel only by the borrower; liquidation only by a lender; all covered by tests |
| Signature replay (SWC-121) | Nonce stored on-chain; EIP-712 domain binds chain ID and contract address; expiry time; tested |
| Signature malleability (SWC-117) | A malleated signature still carries the same nonce, which can be used only once |
| Missing zero-address check on `ecrecover` | `recovered != empty(address)` is checked before comparing with the signer |
| Denial of service by a failing transfer (SWC-113) | ETH is sent only to the caller's own address; no loops over users |
| Timestamp dependence (SWC-116) | Deadlines are measured in days (grace period 3 days), far above the seconds a block producer can shift |
| Share inflation by forced ETH (known from ERC-4626 vaults) | **Vulnerable before 19/11/2026, now fixed.** The attacker deposits 0.01 ETH, withdraws all but 1 share (nothing prevented it), and forces ETH in with `SELFDESTRUCT` (still moves ETH after EIP-6780). Pool value was read from `self.balance`, so the victim's next deposit minted 0 shares and the attacker withdrew it (replayed: the attacker took the victim's 1 ETH). Fix: pool value uses an internal `cash` counter, so forced ETH is ignored, and `deposit` reverts if it would mint 0 shares. `test_forced_eth_does_not_inflate_share_price` replays the attack |
| Stale pool value before liquidation | Fixed in Week 5. From the first day boundary after the due date an ACTIVE loan is valued at its collateral (`overdue_writedown`), so an early withdrawer bears the same share of the loss (T4-06: 10 / 2 ETH before, 6 / 6 ETH after). The grace period is at least one day, so the write-down always applies before liquidation is possible |
| Principal not bound by the attestation | Fixed in Week 5: principal and duration are part of the signed struct and the service signs only the application amount (T4-02) |
| Contract-wallet borrowers and lenders (2,300-gas `send`) | Documented limitation: a wallet whose `receive()` needs more than 2,300 gas cannot borrow, repay, cancel or withdraw (T4-09). Pull payments are future work |
| Strategic default | The contract can only seize the collateral (20–80% of principal). Repayment beyond that relies on KYC by the scoring service and an off-chain loan agreement (assumption) |
| Centralisation | Admin and signer are trusted roles (see `docs/trust_model.md`); a multisig admin and a timelock are future work |

## 4. Limits of this analysis

* Mythril explores a bounded number of transactions and cannot reason about the off-chain signer, the model or the input data.
* The fuzz test checks accounting invariants, not economic attacks across many lenders over long periods.
* No external audit was performed; the contract is a course prototype and must not hold real funds.

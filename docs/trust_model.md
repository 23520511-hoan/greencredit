# Trust model and threats

## What the blockchain guarantees, and what it does not

| Guaranteed by the contract and the chain | **Not** guaranteed |
| --- | --- |
| Every loan follows the same published rules (tier table, ESG adjustment, grace period) | That the applicant's input data is true |
| Recorded events preserve transaction history; loan state changes through the contract's permitted transitions | That the AI model is accurate or unbiased |
| An attestation is used at most once (nonce), only before its expiry, only for one loan, one contract and one chain (EIP-712 domain) | That the signer assigns the tier the model actually produced |
| Repayment returns collateral under contract rules; after the due date plus the current grace period, a lender holding pool shares can trigger liquidation | That the ESG group reflects real sustainability (it is simulated) |
| Anyone can audit the history: who approved what, under which model version (model hash) | Privacy of on-chain amounts and addresses |

This is the "garbage in, garbage out" limit [7]: the chain records whatever the trusted parties submit, accurately and permanently.

## Who brings data on-chain

| Actor | Puts on-chain | Trusted for |
| --- | --- | --- |
| Borrower | Loan request, collateral, `input_hash` of the applicant record | Truthful application data (checked off-chain only) |
| Scoring service (signer) | EIP-712 attestation: tier, ESG group, model hash, input hash, nonce, expiry | Running the published model on the real record |
| Admin | Signer address, tier table, ESG adjustment, grace period, pause | Honest parameter changes |
| Lender | Deposits; triggers liquidation of overdue loans | Nothing beyond its own funds |

## Threats and mitigations

| Threat | What could happen | Mitigation in the prototype | Remaining risk / future work |
| --- | --- | --- | --- |
| Signer lies (assigns a better tier than the model) | Risky loans at cheap terms; pool losses | Model hash and input hash recorded with every approval, so a decision can be re-computed off-chain and audited | Detection is after the fact; a 2-of-3 signer threshold would need collusion |
| Signer key leaked | Attacker signs tier-A attestations for its own requests | Expiry and nonce limit replay; admin can `set_paused(True)` and `set_signer(new)`; collateral still required per tier. Measured (T4-03): an attacker drains Σ(principal − collateral) = 8 ETH of a 10 ETH pool before rotation; the old key is rejected after it | Loans approved before the rotation remain; a 2-of-3 multisig signer blocks this attack for +2.8% approve gas (T4-10) |
| Admin key leaked | Attacker sets itself as signer and approves loans to drain the pool | Admin and signer are separate keys; all parameter changes emit events | Multisig admin and a timelock on parameter changes |
| Replay of an attestation | Same approval reused for another loan or chain | Nonce stored on-chain; EIP-712 domain binds chain ID and contract address; since Week 5 the signature also binds the loan's principal and duration, so a signature for a small application cannot fund a larger request (T4-02, T4-10 A7) | — |
| Reentrancy in withdraw / repay / cancel / approve | Funds sent twice | `@nonreentrant`; state updated before `send`; `send` forwards only 2,300 gas. Tested with malicious contracts re-entering repay, cancel and withdraw (T4-05): the outer call reverts, no state changes | Static analysis compatible with Vyper 0.4.3 is not available (Slither cannot parse it) |
| First-depositor share inflation | First depositor manipulates the share price | Minimum first deposit of 0.01 ETH | Dead-shares pattern if needed |
| Share inflation by forced ETH | Attacker shrinks the pool to 1 share and forces ETH in so a victim's deposit mints 0 shares | Pool value from an internal `cash` counter (forced ETH ignored); deposits that mint 0 shares revert (T4-04) | – |
| Stale pool value before liquidation | A lender withdraws at full value while an overdue loan is about to default and leaves the loss to the others | Since Week 5, an ACTIVE loan is valued at its collateral from the first day boundary after its due date; the grace period is at least one day, so this applies before liquidation. Measured (T4-06): Week 4 contract 10 / 2 ETH to lenders A / B, Week 5 contract 6 / 6 ETH | The write-down applies up to one day after the due date; a pool idle for more than 400 days needs extra `sync()` calls |
| Strategic default | An unidentified borrower keeps principal minus collateral | Collateral ratio rises with risk. Measured (T4-07): gain 0.8 / 0.5 / 0.2 ETH per ETH in tiers A / B / C | KYC and an off-chain loan agreement are assumed, as in Goldfinch |
| Contract wallets | A wallet whose `receive()` needs more than 2,300 gas (e.g. some multisigs) cannot receive ETH through `send` | Documented limitation; tested (T4-09): it cannot borrow, and as a lender its deposit stays locked | Pull payments (withdraw pattern) |
| Pool insolvency in a downturn | Defaults exceed interest income | Tier table recalibrated by the stress test (2% margin at 1.5× default rates) | Pool still loses at 2× default rates; needs a reserve fund |
| Personal data exposure | Income or age visible to everyone | Only a salted hash goes on-chain (random 128-bit salt kept by the borrower). Measured (T2-03): 20/20 unsalted test applications recovered by enumeration, 0/20 salted | Amounts, tier, ESG group and addresses remain public |

[7] G. Caldarelli, "Understanding the Blockchain Oracle Problem: A Call for Action," Information 11(11):509, 2020, doi:10.3390/info11110509.

## Verification notes and limitations

- This document was checked against `contracts/GreenLending.vy`.
  Reading the source code does not replace executing tests or a security audit.
- Signer rotation and pause behaviour are tested in `tests/test_admin.py` and
  `tests/test_security_edge.py`; results in `results/raw/T3_T4_tests.csv` (all passed in the Week 5 run).
- The stress-test numbers above are checked in Week 5 (`results/tables/Tab_T1-03_pool.csv`):
  +2.29% at 1.5× default rates, −0.88% at 2×.
- Loan state changes during the loan lifecycle, while recorded events
  preserve the transaction history.
- Liquidation requires a transaction from a lender holding pool shares.
  It does not happen automatically when a deadline passes.
- The grace period is a global admin-controlled parameter (1–30 days since Week 5). Changing it
  also affects the repayment and liquidation checks for existing active loans.
- Hashes support comparison with available off-chain records; they do not
  prove data truthfulness or correct model execution.
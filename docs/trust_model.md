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
| Signer key leaked | Attacker signs tier-A attestations for its own requests | Expiry and nonce limit replay; admin can `set_paused(True)` and `set_signer(new)` (test case provided in tests/test_admin.py; execution results must be confirmed); collateral still required per tier | Loans approved before the rotation remain; multisig signer |
| Admin key leaked | Attacker sets itself as signer and approves loans to drain the pool | Admin and signer are separate keys; all parameter changes emit events | Multisig admin and a timelock on parameter changes |
| Replay of an attestation | Same approval reused for another loan or chain | Nonce stored on-chain; EIP-712 domain binds chain ID and contract address | — |
| Reentrancy in withdraw / repay / cancel / approve | Funds sent twice | `@nonreentrant`; state updated before `send` | Static analysis compatible with the Vyper version and adversarial testing remain necessary |
| First-depositor share inflation | First depositor manipulates the share price | Minimum first deposit of 0.01 ETH | Dead-shares pattern if needed |
| Pool insolvency in a downturn | Defaults exceed interest income | Tier table recalibrated by the stress test (2% margin at 1.5× default rates) | Pool still loses at 2× default rates; needs a reserve fund |
| Personal data exposure | Income or age visible to everyone | Only hashes go on-chain | Amounts and addresses remain public |

[7] G. Caldarelli, "Understanding the Blockchain Oracle Problem: A Call for Action," Information 11(11):509, 2020, doi:10.3390/info11110509.

## Verification notes and limitations

- This document was checked against `contracts/GreenLending.vy`.
  Reading the source code does not replace executing tests or a security audit.
- Signer rotation and pause behaviour have test cases in
  `tests/test_admin.py`. Their execution results must be confirmed.
- The numerical stress-test claims above must be verified against the
  outputs and assumptions of Notebook 02 before final submission.
- Loan state changes during the loan lifecycle, while recorded events
  preserve the transaction history.
- Liquidation requires a transaction from a lender holding pool shares.
  It does not happen automatically when a deadline passes.
- The grace period is a global admin-controlled parameter. Changing it
  also affects the repayment and liquidation checks for existing active loans.
- Hashes support comparison with available off-chain records; they do not
  prove data truthfulness or correct model execution.
# GreenCredit Architecture

## Overview

GreenCredit combines off-chain credit-risk scoring with an on-chain
ETH lending pool. The scoring service evaluates borrower risk.
The smart contract verifies signed attestations and enforces loan terms.

The contract flow below was checked against
`contracts/GreenLending.vy`. It does not represent a completed runtime test.

## Architecture and data flow

```mermaid
flowchart TD
    Lender[Lender] -->|Deposit ETH| Contract[GreenLending contract]

    Borrower[Borrower] -->|Provide credit record| Scoring[Off-chain scoring service]
    Model[Credit-risk model] --> Scoring

    Borrower -->|1. Request loan with collateral and input hash| Contract
    Contract -->|2. Assign loan ID| LoanID[Loan ID]

    Scoring -->|Risk tier and simulated ESG group| Signer[Signer]
    LoanID --> Signer
    Signer -->|3. Signed EIP-712 attestation| Borrower

    Borrower -->|4. Submit attestation to approve loan| Contract
    Contract -->|5. Verify conditions and disburse ETH| Borrower

    Borrower -->|6a. Repay principal and interest| Contract
    Contract -->|Return collateral after valid repayment| Borrower

    Lender -->|6b. Trigger liquidation after deadline and grace period| Contract
    Contract -->|On liquidation| Default[Retain collateral in pool and write off principal]

    Admin[Admin] -->|Configure signer, parameters and pause| Contract
```

## Loan lifecycle

1. Lenders deposit ETH and receive pool shares.
2. The borrower supplies a credit record to the off-chain scoring service.
3. The borrower calls `request_loan` with the requested amount, duration,
   input hash and ETH collateral. The contract assigns a loan ID.
4. The scoring service evaluates the record. The signer signs an
   attestation binding the borrower, loan ID, risk tier, ESG group,
   model hash, input hash, nonce and expiry to the contract and chain.
5. The borrower calls `approve_loan` with the signed attestation.
   The contract checks the loan status, caller, expiry, nonce, signature,
   tier, ESG group, collateral and available pool liquidity.
6. If the checks pass, the contract activates the loan and sends
   the principal to the borrower.
7. The borrower can repay while the loan is active and the current
   repayment deadline has not passed. Valid repayment returns collateral.
8. After the due date plus the current grace period, a lender holding
   pool shares can call `liquidate_loan`. The collateral becomes pool
   liquidity and the outstanding principal is written off.

Before approval, the borrower can cancel a requested loan through
`cancel_request` and recover the collateral.

## On-chain and off-chain responsibilities

| Component | Responsibility |
| --- | --- |
| Scoring service | Process off-chain records and evaluate borrower risk |
| Signer | Sign attestations for a specific borrower and loan |
| Borrower | Request a loan, submit the attestation, and repay or cancel when permitted |
| Smart contract | Verify attestations, track pool accounting and enforce loan rules |
| Lender | Supply liquidity, withdraw shares when liquidity permits, and trigger eligible liquidations |
| Admin | Configure signer, tier parameters, ESG adjustments, grace period and pause |

## Trust boundaries and limitations

- Raw credit records remain off-chain in the documented design.
  Addresses, amounts and loan information recorded on-chain remain public.
- Model and input hashes support identification and comparison.
  They do not prove truthful data or correct model execution.
- The contract trusts the registered signer to report scoring results
  honestly and the admin to manage parameters responsibly.
- Loan approval requires sufficient collateral and pool liquidity;
  a valid signature alone is insufficient.
- Liquidation requires an eligible lender's transaction.
  It does not happen automatically.
- The grace period is a global parameter. Admin changes affect
  deadline checks for existing active loans.
- Pausing blocks deposits, new loan requests and approvals.
  Repayment, withdrawal, cancellation and eligible liquidation remain
  subject to their normal checks.
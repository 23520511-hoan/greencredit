# Related work (peer-reviewed)

Every work below is peer-reviewed and has a DOI. Product websites (Aave, Goldfinch) from the proposal are replaced, following the instructor's feedback of 14/11/2026.

| # | Work | Venue | What it does | Difference in GreenCredit |
| --- | --- | --- | --- | --- |
| [1] | L. Gudgeon, S. M. Werner, D. Perez and W. J. Knottenbelt, "DeFi Protocols for Loanable Funds: Interest Rates, Liquidity and Market Efficiency" | AFT 2020, doi:10.1145/3419614.3423254 | Analyses on-chain lending protocols (Compound, Aave, dYdX): over-collateralised loans whose interest rate depends only on pool utilisation | The rate depends on the **borrower's predicted default risk** and an ESG group, and loans are only **partially** collateralised |
| [2] | M. Bartoletti, J. H. Chiang and A. Lluch-Lafuente, "SoK: Lending Pools in Decentralized Finance" | FC 2021 Workshops, LNCS 12676, doi:10.1007/978-3-662-63958-0_40 | Formal model of lending pools: deposits as pool shares, borrowing, interest accrual, liquidation | Same share-based pool mechanics; credit decisions come from an **off-chain model** delivered as a signed attestation |
| [3] | K. Qin, L. Zhou, P. Gamito, P. Jovanovic and A. Gervais, "An Empirical Study of DeFi Liquidations: Incentives, Risks, and Instabilities" | IMC 2021, doi:10.1145/3487552.3487811 | Measures liquidations of over-collateralised DeFi loans driven by collateral price moves and oracles | GreenCredit studies **default** risk of borrowers, not liquidation risk; loan and collateral are both ETH, so **no price oracle** is used |
| [4] | S. M. Werner, D. Perez, L. Gudgeon, A. Klages-Mundt, D. Harz and W. J. Knottenbelt, "SoK: Decentralized Finance (DeFi)" | AFT 2022, doi:10.1145/3558535.3559780 | Survey of DeFi protocols and their security risks (oracles, governance, economic attacks) | Used as the checklist for our threat model (docs/trust_model.md) |
| [5] | S. Lessmann, B. Baesens, H.-V. Seow and L. C. Thomas, "Benchmarking state-of-the-art classification algorithms for credit scoring: An update of research" | EJOR 247(1), 2015, doi:10.1016/j.ejor.2015.05.030 | Benchmarks 41 classifiers on 8 credit data sets; ensembles beat logistic regression, which stays the industry reference | Justifies **logistic regression as a reasonable baseline** and a tree ensemble (XGBoost) as the main model |
| [6] | T. Chen and C. Guestrin, "XGBoost: A Scalable Tree Boosting System" | KDD 2016, doi:10.1145/2939672.2939785 | Gradient-boosted trees for tabular data | Main default-risk model |
| [7] | G. Caldarelli, "Understanding the Blockchain Oracle Problem: A Call for Action" | Information 11(11):509, 2020, doi:10.3390/info11110509 | Shows that a blockchain cannot verify off-chain facts; trust moves to whoever brings data on-chain | Basis for the "garbage in, garbage out" part of our trust model: the signer and the model remain trusted parties |

## Positioning

GreenCredit combines borrower credit-risk prediction with smart-contract-based lending. The off-chain model estimates default risk, while the smart contract verifies signed scoring results and applies the configured loan terms. The blockchain makes these decisions auditable, but does not guarantee that application data is truthful or that model predictions are correct.

* **Compared with the DeFi lending systems discussed in [1]–[3]:** GreenCredit focuses on the borrower's ability to repay a partially collateralised loan. Its loan terms depend on the assigned risk tier and an ESG adjustment, rather than relying solely on collateral and pool conditions.

* **Compared with group BC's project, as described in the project materials:** group BC evaluates the liquidation risk of DeFi positions using on-chain data. GreenCredit instead evaluates individual borrowers' default risk using off-chain credit records. It communicates scoring results through EIP-712 attestations that include hashes identifying the model version and input record.

* **Compared with credit-scoring research [5], [6]:** GreenCredit connects risk predictions to loan terms enforced by a smart contract. The project also uses a pool stress test to examine how defaults affect the lending pool, extending the evaluation beyond prediction performance alone.
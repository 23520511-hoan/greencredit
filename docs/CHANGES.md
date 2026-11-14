# Changes from the proposal

Every change to data, tools or methods compared with the submitted proposal, with the reason.

| Date | Area | Change | Reason |
| --- | --- | --- | --- |
| 2026-11-10 | Team | Phạm Mạnh Hùng (23520575) joined; testing, gas measurement and security analysis moved from Phạm Tấn Bách to him | Fifth member after the proposal |
| 2026-11-10 | Tools | Data and AI notebooks run on Kaggle instead of a local Jupyter kernel | Local kernel crashed; Kaggle notebooks can be shared and re-run by every member |
| 2026-11-10 | Data | ESG copy on Kaggle to match the registration: pritish509/s-and-p-500-esg-risk-ratings | The first EDA run used a copy by another uploader (mononl) |
| 2026-11-15 | Method | ESG simulation stated explicitly as an assumption (generation method, thresholds, seed); no ESG-default conclusion | Instructor feedback, Week 3 (high priority) |
| 2026-11-15 | Related work | Product websites (Aave, Goldfinch) replaced by peer-reviewed papers | Instructor feedback, Week 3 |
| 2026-11-15 | Tools | Contract tests written for Ape (`ape test`) instead of the titanoboa smoke test | Course requires Vyper + Ape |
| 2026-11-15 | Network | Tests on Ape's local test network; demo on a local Geth dev node; final deployment on Sepolia (proposal: Sepolia with Anvil as backup) | Same toolchain as the course labs |
| 2026-11-15 | Method | Pool financial-sustainability stress test added; tier table to be recalibrated on its results | Instructor feedback, Week 3 |
| 2026-11-15 | Method | No class weights; the decision threshold is chosen on the validation set (maximum F1) | The model output is used as a probability of default for pricing; class weights would distort it |
| 2026-11-15 | Contract | Tier table recalibrated: A 20% collateral / 7%, B 50% / 20%, C 80% / 20% (proposal: 20/6, 35/9, 50/12) | Stress test (Notebook 02): the proposal's table loses 3.4% of lent capital at 1.5x defaults; rates capped at 20% per year, collateral raised where the cap binds |
| 2026-11-15 | Contract | Added a pause switch (new business only) and a minimum first deposit of 0.01 ETH | Trust model: response to a leaked signer key; first-depositor share inflation |
| 2026-11-15 | Tools | Streamlit app reads the chain with web3.py (read-only skeleton in Week 3) | Planned DApp; write actions follow in Week 4-6 |

# Data

The raw data is **not committed** to this repository. Download both datasets from Kaggle and place the CSV files in this folder.

| File | Source | Used for |
| --- | --- | --- |
| `credit_risk_dataset.csv` | [laotse / Credit Risk Dataset](https://www.kaggle.com/datasets/laotse/credit-risk-dataset) | Default-risk model (32,581 loans) |
| `SP 500 ESG Risk Ratings.csv` | [pritish509 / S&P 500 ESG Risk Ratings](https://www.kaggle.com/datasets/pritish509/s-and-p-500-esg-risk-ratings) | ESG simulation only |

On Kaggle, attach both datasets to the notebook as inputs; the notebooks find the files automatically.

## ESG simulation (assumption)

Individual borrowers have no corporate ESG score. The ESG group of each borrower is therefore **simulated**:

1. Take the `Total ESG Risk score` column (430 of 503 companies have a value).
2. Split it into three groups by terciles: Low < 17.7 <= Medium < 24.2 <= High.
3. For each borrower, sample one score from that empirical distribution with `numpy.random.default_rng(42)` and map it to a group.

The ESG group is assigned **independently of default**. No conclusion about the relationship between ESG and default risk can be drawn from this project.

## Version and checksum

| File | Version / download | Rows | SHA-256 |
| --- | --- | --- | --- |
| `credit_risk_dataset.csv` (Kaggle download) | version 1, downloaded Oct. 2026 | 32,581 | fill in with `sha256sum data/credit_risk_dataset.csv` on the machine that holds the original download |
| copy used by the cloud-VM runs of 29/11 | rebuilt from the Notebook 01 output (already cleaned, same row order) | 32,409 | `3542626b27c9abded94b1af1edf7010fddb6dad7f70a1884035ffb1e11e3f868` |

The two files give identical results: the cleaning step (drop duplicates, age <= 100, employment <= 60 or missing) is
idempotent and keeps the row order, and the deployed model's test predictions match `analysis/results/test_predictions.csv`
to 3e-8 (see `results/DEVIATIONS.md`, row 4). Every run stores the first 16 hex digits of the data hash (`data_sha256`).

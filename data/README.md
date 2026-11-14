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

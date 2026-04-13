# EventZella — ML Phase
## Predicting Reservation Confirmation · Product Manager Stakeholder

### Objective
Binary classification: predict whether a reservation will be **confirmed (1)** or **not confirmed (0)** at booking time.
Used to flag high-risk reservations for provider coaching — directly serves KPIs M04, M05, M21, M23.

---
### Models (run in order)
| Notebook | Model | Feature Selection | Tuning |
|---|---|---|---|
| `M1_LogisticRegression.ipynb` | Logistic Regression | Filter (Pearson correlation) | GridSearchCV |
| `M2_HistGradientBoosting.ipynb` | HistGradientBoosting | Wrapper (Permutation Importance) | RandomizedSearchCV |
| `M3_GradientBoosting.ipynb` | GradientBoosting | Embedded (built-in importance) | RandomizedSearchCV |

Each notebook outputs its own metrics JSON. You pick the winner and deploy it.

---
### Quick Start

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Run notebooks (in any order — they are independent)
jupyter notebook M1_LogisticRegression.ipynb
jupyter notebook M2_HistGradientBoosting.ipynb
jupyter notebook M3_GradientBoosting.ipynb

# 3. Deploy the best model
MODEL_PATH=model_lr.pkl python app.py
# or
MODEL_PATH=model_hgb.pkl python app.py
# or
MODEL_PATH=model_gbm.pkl python app.py

# 4. Visit the web app
open http://localhost:5000

# 5. API usage
curl -X POST http://localhost:5000/predict \
  -H "Content-Type: application/json" \
  -d '{"event_type":"Wedding","service_type":"Venue","city":"Nabeul","service_price":8500,"budget":85000,"month":6,"prov_confirm_hist":0.45}'
```

---
### Files Generated
After running notebooks:
- `model_lr.pkl` — saved LR model
- `model_hgb.pkl` — saved HistGBM model
- `model_gbm.pkl` — saved GBM model
- `metrics_lr.json` — LR scores
- `metrics_hgb.json` — HistGBM scores
- `metrics_gbm.json` — GBM scores
- `encoding_maps.json` — target encoding maps (required by Flask app)
- `selected_features.json` — selected feature list (required by Flask app)

---
### Metric Comparison
After running all 3 notebooks, compare scores:
```python
import json, pandas as pd
metrics = [json.load(open(f)) for f in ['metrics_lr.json','metrics_hgb.json','metrics_gbm.json']]
print(pd.DataFrame(metrics).set_index('Model')[['Accuracy','Recall','F1-Score','ROC-AUC']])
```

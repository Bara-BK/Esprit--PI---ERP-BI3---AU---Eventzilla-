# EventZella — Machine Learning Project
## Reservation Intelligence Platform · Product Manager Stakeholder

---

## Project Overview

EventZella is a Tunisian event-services marketplace connecting clients with providers
(venues, catering, photography, decoration, DJ, etc.). This ML project builds a complete
**reservation intelligence system** across four learning paradigms:

- **Supervised Learning** — predict whether a reservation will be confirmed
- **Semi-Supervised Learning** — leverage unlabeled reservations to improve prediction and clustering
- **Unsupervised / Semi-Supervised Clustering** — segment providers and reservations into meaningful groups
- **Regression** — predict service prices to detect overpricing and underpricing

The system answers three core business questions for the Product Manager:
1. *Will this reservation be confirmed?* → drives KPI M21 (high-risk flagging)
2. *What should this service cost?* → drives KPI M05 (pricing anomaly detection)
3. *Which market segment does this reservation belong to?* → drives KPI M04, M23 (provider coaching)

---

## Dataset

| Property | Value |
|---|---|
| Source | `dw_eventzella` PostgreSQL data warehouse |
| Total rows | 58,842 reservations |
| Confirmed | 20,532 (34.9%) |
| Not confirmed | 38,310 (65.1%) |
| Features used | 17 engineered features |
| Key tables | `fact_reservation`, `dim_prestataire`, `dim_evenement`, `fact_finance`, `fact_feedback` |

---

## Project Structure

```
EventZella-ML/
│
├── Supervised Classification (Section C)
│   ├── Model1_LogisticRegression.ipynb
│   ├── Model2_HistGradientBoosting.ipynb
│   ├── Model3_GradientBoosting.ipynb
│   └── Model4_Comparison.ipynb           ← Winner: HistGradientBoosting
│
├── Semi-Supervised Classification (Advanced)
│   ├── SSL1_LabelPropagation.ipynb
│   ├── SSL2_LabelSpreading.ipynb
│   └── SSL3_SelfTraining.ipynb
│
├── Semi-Supervised + Unsupervised Clustering (Section E)
│   ├── CL1_ConstrainedKMeans.ipynb
│   ├── CL2_SemiSupervisedGMM.ipynb
│   ├── CL3_DBSCAN_SSL.ipynb
│   ├── CL4_Comparison.ipynb
│   ├── CL4_HierarchicalClustering.ipynb  (HAC Ward)
│   ├── CL5_SpectralClustering.ipynb
│   ├── CL6_IsolationForest.ipynb
│   └── CL7_FullComparison.ipynb          ← Winner: CL5 Spectral
│
├── Regression (Section D)
│   ├── REG1_Ridge_Lasso.ipynb
│   ├── REG2_RandomForest.ipynb
│   ├── REG3_XGBoost.ipynb
│   └── REG4_Comparison.ipynb             ← Winner: XGBoost
│
├── Deployment
│   └── app_dashboard.py                  ← Flask web dashboard
│
└── Saved Artefacts
    ├── model_hgb.pkl                     ← Classification winner
    ├── model_xgb.pkl                     ← Regression winner
    ├── model_cl5.pkl                     ← Clustering winner
    ├── encoding_maps.json
    ├── selected_features.json
    ├── reg_scaler.pkl
    └── reg_selected_features.json
```

---

## Section C — Supervised Classification

**Objective:** Predict whether a reservation will be confirmed (`is_acceptee = 1`)
at booking time, before the event takes place.

**Target variable:** `is_acceptee` (binary: 0 = not confirmed, 1 = confirmed)

**Class imbalance:** 34.9% confirmed vs 65.1% not confirmed → handled via
`class_weight='balanced'` and `sample_weight` in all models.

### Models

| Notebook | Algorithm | Feature Selection | Tuning |
|---|---|---|---|
| Model1 | Logistic Regression | Filter — Pearson correlation | GridSearchCV |
| Model2 | HistGradientBoosting | Wrapper — Permutation Importance | RandomizedSearchCV |
| Model3 | GradientBoosting | Embedded — SelectFromModel | RandomizedSearchCV |
| **Model4** | **Comparison** | — | — |

### Results

| Model | Accuracy | Precision | Recall | F1-Score | ROC-AUC |
|---|---|---|---|---|---|
| Logistic Regression | 0.3791 | 0.3570 | **0.9722** | **0.5222** | 0.5968 |
| HistGradientBoosting | 0.3830 | 0.3576 | 0.9642 | 0.5217 | **0.6119** |
| GradientBoosting | **0.5702** | **0.4170** | 0.5817 | 0.4858 | 0.6076 |

**Winner: HistGradientBoosting** (highest ROC-AUC = 0.6129)

Primary metric is ROC-AUC because accuracy is misleading with a 34.9/65.1 imbalance —
a model that always predicts "not confirmed" would score 65.1% accuracy for free.

---

## Advanced — Semi-Supervised Classification

**Objective:** Exploit the fact that in production not every reservation has a known
confirmation outcome. Semi-supervised learning uses both labeled and unlabeled reservations
together, improving generalisation when label coverage is limited.

**Setup:** 70–80% of training labels are masked as unlabeled (y = −1).
The model learns from the geometry of the full dataset, not just labeled points.

### Models

| Notebook | Algorithm | Label Rate | Approach |
|---|---|---|---|
| SSL1 | Label Propagation | 30% labeled | RBF graph — labels flow to unlabeled neighbors |
| SSL2 | Label Spreading | 40% labeled | Soft clamping — robust to label noise |
| SSL3 | Self-Training + HistGBM | 20% labeled | Iterative pseudo-labeling on high-confidence predictions |

**SSL3 result:** ROC-AUC improved from 0.5752 (supervised baseline on 20% labels)
to 0.5933 after pseudo-labeling — a +0.0181 gain using no extra labeled data.

---

## Section E — Clustering (Semi-Supervised + Unsupervised)

**Objective:** Discover natural segments in reservations and providers without
relying on the confirmation label. These segments guide provider coaching (KPI M23),
pricing interventions, and dashboard reporting (KPI M04).

**Semi-supervised component:** 30% of known labels are used as seeds or constraints
to guide cluster formation, improving business interpretability over pure unsupervised.

### Models

| Notebook | Algorithm | Type | Silhouette | Davies-Bouldin |
|---|---|---|---|---|
| CL1 | Constrained K-Means | Semi-supervised | 0.1331 | 2.4832 |
| CL2 | Label-Seeded GMM | Semi-supervised | 0.0549 | 3.9361 |
| CL3 | DBSCAN + SSL | Semi-supervised | 0.4744 | 0.8651 |
| CL4 | Hierarchical (HAC Ward) | Semi-supervised | 0.4360 | 0.9558 |
| **CL5** | **Spectral Clustering** | **Semi-supervised** | **0.4726** | **0.8741** |
| CL6 | Isolation Forest | Anomaly Detection | — | — |

**Winner: CL5 Spectral Clustering** (highest Silhouette = 0.4726, lowest DB = 0.8741)

**CL6 Isolation Forest** is the anomaly detection model — it flags 2% of providers as
anomalous with 71.3% precision (71.3% of flagged providers were non-confirmed).
This feeds directly into KPI M23 (anomaly review queue).

### Metrics explained
- **Silhouette score** (−1 to 1, higher = better): measures how well each point fits
  its own cluster vs the nearest foreign cluster
- **Davies-Bouldin index** (lower = better): ratio of intra-cluster spread to
  inter-cluster separation; 0 is perfect

---

## Section D — Regression

**Objective:** Predict `service_price` (in TND) that a provider charges for a given
reservation, using event characteristics, provider history, and budget information.

**Business value:**
- Detect providers charging significantly above or below market rates → KPI M05
- Enable price recommendation for new providers with no history
- Explain which factors drive price: event type, city, budget, season

**Target variable:** `service_price` in TND (after 1st–99th percentile clipping)
**Transform applied:** `log(1 + service_price)` → predicted → `expm1()` to recover TND

### Models

| Notebook | Algorithm | Feature Selection | Tuning |
|---|---|---|---|
| REG1 | Ridge Regression | Filter — Pearson correlation + VIF | GridSearchCV |
| REG1 | Lasso Regression | Filter — automatic L1 zeroing | GridSearchCV |
| REG2 | Random Forest Regressor | Embedded — RF impurity importance | RandomizedSearchCV |
| **REG3** | **XGBoost Regressor** | **Wrapper — RFECV** | **RandomizedSearchCV** |
| REG4 | Comparison | — | — |

### Results

| Model | RMSE (TND) | MAE (TND) | R² | MAPE |
|---|---|---|---|---|
| Ridge | 19,403 | 2,641 | −11.42 | 66.70% |
| Lasso | 19,173 | 2,638 | −11.13 | 66.70% |
| Random Forest | 1,388 | 361 | 0.9364 | 5.58% |
| **XGBoost** | **601** | **201** | **0.9881** | **3.65%** |

**Winner: XGBoost** — R² of 0.9881 means 98.81% of price variance is explained.
Average error is only 201 TND (MAPE 3.65%).

Ridge and Lasso performed poorly (negative R²) because service prices are driven by
non-linear interactions — for example, a Gala in Tunis commands a premium that neither
feature alone explains linearly. XGBoost captures these interactions natively.

---

## Deployed Web Application

```bash
# Install dependencies
pip install flask joblib numpy

# Place all model pkl files in the same directory as app_dashboard.py
# Then run:
python app_dashboard.py

# Visit http://localhost:5000
```

### Three prediction pages

| Tab | Model | What it predicts | Key metric |
|---|---|---|---|
| Confirmation Risk | HistGradientBoosting | P(reservation confirmed) | ROC-AUC 0.6129 |
| Price Prediction | XGBoost | Service price in TND | R² = 0.9881, RMSE = 601 TND |
| Segment Analysis | CL5 Spectral | Market segment (0–N) | Silhouette = 0.4726 |

### REST API endpoints

| Method | Endpoint | Description |
|---|---|---|
| POST | `/predict/classification` | Confirmation risk score + KPI M21 flag |
| POST | `/predict/regression` | Predicted service price in TND |
| POST | `/predict/cluster` | Market segment assignment |
| GET | `/health` | Model load status for all three models |

---

## Requirements Coverage

| Section | Requirement | Status |
|---|---|---|
| A | Data Cleaning, Feature Engineering, Encoding, Scaling | ✓ All models |
| B | Model explanation, parameters, assumptions, limitations | ✓ All models |
| C | ≥ 2 classification models, pipeline, tuning, comparison | ✓ 3 models |
| D | ≥ 2 regression models, K-Fold, metrics, visualisations | ✓ 4 models |
| E | ≥ 2 clustering models, Silhouette, Elbow, DB index | ✓ 6 models |
| Bonus | Web deployment | ✓ Flask dashboard |
| Advanced | Anomaly detection (IsolationForest + DBSCAN noise) | ✓ CL6 |
| Advanced | SHAP explainability (Model2, Model3, REG2, REG3) | ✓ 4 models |

---

## Quick Reference — Winners

```python
# Classification
import joblib, json, numpy as np
model    = joblib.load('model_hgb.pkl')
enc_maps = json.load(open('encoding_maps.json'))
features = json.load(open('selected_features.json'))
# → binary: 0 = not confirmed, 1 = confirmed
# → risk_score = model.predict_proba(X)[0,1]

# Regression
model = joblib.load('model_xgb.pkl')
# features stored in model.feature_names_in_
# → price_tnd = np.expm1(model.predict(X)[0])

# Clustering
model  = joblib.load('model_cl5.pkl')
scaler = joblib.load('model_cl5_scaler.pkl')
pca    = joblib.load('model_cl5_pca.pkl')
# → cluster = model.predict(pca.transform(scaler.transform(X)))[0]
```

---

## Key Business KPIs Served

| KPI | Description | Model |
|---|---|---|
| M04 | Confirmation rate monitoring | Classification (HGB) |
| M05 | Pricing anomaly detection | Regression (XGBoost) |
| M21 | High-risk reservation flagging (P < 0.35) | Classification (HGB) |
| M23 | Anomalous provider review queue | Clustering (CL6 IsolationForest) |

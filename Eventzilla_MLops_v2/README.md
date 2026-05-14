# Eventzilla — End-to-End Data Intelligence Platform

> A full-stack business intelligence and machine-learning platform for event management analytics, covering ETL pipelines, a star-schema data warehouse, multi-model ML serving, real-time monitoring, automated orchestration, and interactive role-based dashboards.

---

## Table of Contents

1. [Project Overview](#1-project-overview)
2. [Architecture](#2-architecture)
3. [Repository Structure](#3-repository-structure)
4. [Module 1 — ETL Pipeline (Talend)](#4-module-1--etl-pipeline-talend)
5. [Module 2 — ETL Orchestration (Apache Airflow)](#5-module-2--etl-orchestration-apache-airflow)
6. [Module 3 — MLOps Pipeline](#6-module-3--mlops-pipeline)
7. [Module 4 — MLOps Automation (n8n)](#7-module-4--mlops-automation-n8n)
8. [Module 5 — Web Application (PI WEB App)](#8-module-5--web-application-pi-web-app)
9. [Module 6 — Business Intelligence (Power BI)](#9-module-6--business-intelligence-power-bi)
10. [Data Model](#10-data-model)
11. [Prerequisites](#11-prerequisites)
12. [Getting Started](#12-getting-started)
13. [Environment Variables](#13-environment-variables)
14. [API Reference](#14-api-reference)
15. [Monitoring Stack](#15-monitoring-stack)
16. [Testing](#16-testing)

---

## 1. Project Overview

**Eventzilla** is a data platform built around an event-ticketing and service-provider marketplace. It ingests raw operational data from internal Excel files and external sources, transforms them through a multi-stage ETL process, stores the results in a PostgreSQL Data Warehouse, and exposes three layers of intelligence:

| Layer | Tool | Purpose |
|---|---|---|
| ETL | Talend Open Studio 8.0 | Extract, clean, and load data into a star-schema DW |
| ETL Orchestration | Apache Airflow | Schedule and monitor SA and DW Talend job pipelines |
| MLOps | Python / FastAPI / MLflow | Train 10 ML models across 3 objectives; serve predictions via REST |
| MLOps Automation | n8n | Automate model retraining triggers, health checks, and alert routing |
| Web App | Angular 18 + Flask | Role-based dashboards with embedded Power BI reports and ML widgets |
| BI | Microsoft Power BI | 10-page report covering Finance, Product, Marketing, Quality, and SDG |

---

## 2. Architecture

```
┌──────────────────────────────────────────────────────────────────┐
│                        Data Sources                              │
│  Internal Excel (Event, Reservation, Provider, Category, ...)    │
│  External Excel (Competitors, Reviews, Suggestions, Calendar...) │
└───────────────────────────┬──────────────────────────────────────┘
                            │
                ┌───────────▼──────────────┐
                │   Apache Airflow         │  ← Schedules & monitors
                │   (ETL Orchestration)    │    Talend job execution
                └───────────┬──────────────┘
                            │  triggers
                    ┌───────▼────────┐
                    │  Talend ETL    │
                    │  SA  →  DW     │
                    └───────┬────────┘
                            │  PostgreSQL
              ┌─────────────▼──────────────┐
              │     Star-Schema DW          │
              │  dim_* tables + fact_*      │
              └────────────┬───────────────┘
           ┌───────────────┼────────────────┐
           │               │                │
   ┌───────▼──────┐ ┌──────▼──────┐ ┌──────▼──────┐
   │  MLOps API   │ │  Flask API  │ │  Power BI   │
   │  (FastAPI    │ │  (Port 5000)│ │  Semantic   │
   │   Port 8000) │ │             │ │  Model      │
   └───────┬──────┘ └──────┬──────┘ └──────┬──────┘
           │               │                │
           └───────────────▼────────────────┘
                    ┌──────────────┐
                    │ Angular 18   │
                    │ Frontend     │
                    │ Port 4200    │
                    └──────────────┘

   ┌─────────────────────────────────────────────────┐
   │  n8n Automation                                  │
   │  • Scheduled retraining workflows                │
   │  • API health-check polling → alert on failure   │
   │  • Prometheus alert → notification routing       │
   └─────────────────────────────────────────────────┘

   Monitoring: Prometheus (9090) → Grafana (3000) → Alertmanager (9093)
   MLflow UI: Port 5001
```

---

## 3. Repository Structure

```
.
├── bi/                          # Power BI project files
│   └── bi/
│       ├── Eventzilla_PBI.Report/       # Report definition (pages, visuals)
│       └── Eventzilla_PBI.SemanticModel/ # Data model (tables, relationships)
│
├── Eventzilla_MLops_v2/         # MLOps pipeline (FastAPI)
│   ├── main.py                  # ML training + inference engine
│   ├── api.py                   # FastAPI REST API
│   ├── Dockerfile
│   ├── docker-compose.yml
│   ├── monitoring/              # Prometheus + Grafana + Alertmanager configs
│   ├── tests/                   # pytest test suite
│   ├── webapp/                  # Standalone HTML demo webapp
│   ├── requirements.txt
│   └── .env.example
│
├── Eventzilla_Talend/           # Talend ETL project
│   └── EVENTZILLA/
│       ├── process/
│       │   ├── SA_eventzilla/   # Staging Area jobs (source → SA)
│       │   ├── DW_eventzilla/   # Data Warehouse jobs (SA → DW)
│       │   └── Orchestration/   # Master pipeline jobs
│       ├── metadata/            # Connection metadata + file schemas
│       └── context/             # Context variables (paths, credentials)
│
└── PI WEB app/                  # Full-stack web application
    ├── eventzilla-frontend/     # Angular 18 SPA
    │   └── src/app/
    │       ├── pages/           # Dashboard views (Finance, Product, Marketing, MLOps, Quality)
    │       └── services/        # Auth, ML, Chatbot, WebRTC, Notifications
    └── eventzilla_backend/      # Flask API + ML models
        ├── app.py               # Main Flask application
        ├── train_pipeline.py    # Model training script
        ├── simulate_scenarios.py
        ├── flask_ml/            # Containerised Flask ML service
        ├── grafana/             # Grafana dashboard provisioning
        └── docker-compose.yml   # Full monitoring stack
```

---

## 4. Module 1 — ETL Pipeline (Talend)

### Overview

The ETL pipeline is built with **Talend Open Studio for Data Integration 8.0**. It implements a two-stage loading strategy:

- **Stage 1 — Staging Area (SA):** Raw source data is cleaned, validated, and loaded into an intermediate schema.
- **Stage 2 — Data Warehouse (DW):** Cleaned data is transformed into a star schema (dimensions + fact tables).

### SA Jobs (`process/SA_eventzilla/`)

| Job | Source | Description |
|---|---|---|
| `BENEFICIARY` | Internal Excel | Loads beneficiary records |
| `CATEGORY` / `SUBCATEGORY` | Internal Excel | Loads event category hierarchy |
| `EVENT` | Internal/External Excel | Loads event master data |
| `PROVIDER` | Internal Excel | Loads service provider records |
| `RESERVATION` | Internal Excel | Loads reservation transactions |
| `Reservation_acceptance` | Computed | Derives acceptance/rejection flags |
| `SERVICE` | Internal Excel | Loads service catalogue |
| `COMPLAINT` / `EVALUATION` | Internal Excel | Loads feedback data |
| `MARKETING_SPEND` | Internal Excel | Loads marketing budget data |
| `VISITORS` | External Excel | Loads visitor and traffic data |
| `Retention` / `Transaction` | External Excel | Loads retention and financial data |
| `SA_reviews` / `SA_suggestions` | External Excel | Loads review and suggestion data |
| `SA_provider_calendar` | External Excel | Loads provider availability calendar |
| `concurrent` | External Excel | Loads competitor/benchmark data |

### DW Jobs (`process/DW_eventzilla/`)

| Job | Target Table | Description |
|---|---|---|
| `dim_beneficiaire` | `dim_beneficiaire` | Beneficiary dimension |
| `dim_category` / `dim_subcategory` | `dim_categorie` / `dim_subcategorie` | Category dimensions |
| `dim_event` | `dim_evenement` | Event dimension |
| `dim_prestataire` | `dim_prestataire` | Provider dimension |
| `dim_date` | `dim_date` | Date dimension (calendar attributes) |
| `dim_concurrent` | `dim_concurrent` | Competitor dimension |
| `fact_reservation` | `fact_reservation` | Core reservation fact table |
| `fact_finance` | `fact_finance` | Financial transactions fact table |
| `fact_feedback` | `fact_feedback` | Ratings and feedback fact table |
| `fact_benchmark` | `fact_benchmark` | Competitor benchmark fact table |

### Orchestration

Three master jobs coordinate the full pipeline:

- `MasterJob_SA` — Runs all SA jobs in dependency order.
- `MasterJob_DW` — Runs all DW jobs in dependency order.
- `Master_Pipeline` — Runs SA then DW end-to-end.

### Database Connections

Defined in `metadata/connections/`:

- `eventzilla_sa` — Staging Area PostgreSQL connection
- `eventzilla_dw` — Data Warehouse PostgreSQL connection

---

## 5. Module 2 — ETL Orchestration (Apache Airflow)

### Overview

**Apache Airflow** orchestrates the execution of all Talend ETL jobs, providing scheduling, dependency management, retry logic, and execution monitoring for both the Staging Area and Data Warehouse pipelines.

### How It Works

Airflow triggers Talend jobs via the `BashOperator` (or `SSHOperator` for remote deployments), calling the compiled Talend job JARs or shell scripts generated by the Talend build system.

Each Talend job maps to an Airflow task, and the two master pipelines (`MasterJob_SA` → `MasterJob_DW`) are modelled as two DAGs with a dependency between them.

### DAGs

**DAG 1 — `eventzilla_staging_area`**

Runs all SA jobs in the correct dependency order, mirroring `MasterJob_SA`.

```
start
  └─► beneficiary ──┐
  └─► category ─────┤
  └─► subcategory ──┤
  └─► event ────────┤
  └─► provider ─────┤──► end_staging
  └─► service ──────┤
  └─► reservation ──┤
  └─► complaint ────┤
  └─► evaluation ───┤
  └─► marketing_spend ►┘
  └─► visitors ─────┘
  └─► retention ────┘
  └─► transaction ──┘
  └─► reviews ──────┘
  └─► suggestions ──┘
  └─► concurrent ───┘
  └─► provider_calendar ┘
```

**DAG 2 — `eventzilla_data_warehouse`**

Triggered automatically on success of `eventzilla_staging_area`. Loads all dimension tables first (no inter-dimension dependencies), then loads fact tables which depend on the dimensions.

```
[triggered by staging DAG success]
  └─► dim_date ────────────────────┐
  └─► dim_beneficiaire ────────────┤
  └─► dim_category ────────────────┤
  └─► dim_subcategory ─────────────┤──► fact_reservation ──┐
  └─► dim_event ───────────────────┤──► fact_finance ───────┤──► end_dw
  └─► dim_prestataire ─────────────┤──► fact_feedback ──────┤
  └─► dim_concurrent ──────────────┘──► fact_benchmark ─────┘
```

### Schedule

| DAG | Schedule | Description |
|---|---|---|
| `eventzilla_staging_area` | `0 2 * * *` | Daily at 02:00 — full SA reload |
| `eventzilla_data_warehouse` | Triggered | Runs immediately after SA DAG succeeds |

### Airflow Task Configuration

Each Talend job task is configured with:

```python
task = BashOperator(
    task_id="dim_event",
    bash_command="/opt/talend/jobs/DW_eventzilla/dim_event/dim_event_run.sh",
    retries=2,
    retry_delay=timedelta(minutes=5),
    execution_timeout=timedelta(minutes=30),
    on_failure_callback=send_alert,
)
```

### Monitoring

- Task execution status and duration are visible in the **Airflow UI** (default port `8080`).
- Failed tasks automatically retry up to 2 times before sending a failure alert.
- Logs per task are stored in the Airflow log directory and accessible directly from the UI.

### Starting Airflow

```bash
# With Docker Compose (recommended)
docker-compose up airflow-webserver airflow-scheduler -d

# Or standalone
pip install apache-airflow
airflow db init
airflow webserver --port 8080 &
airflow scheduler &
```

Place the DAG files in your `$AIRFLOW_HOME/dags/` directory and point the Talend job paths to the compiled job scripts exported from Talend Open Studio.

---

## 6. Module 3 — MLOps Pipeline

### Overview

A production-grade MLOps system that trains **10 models** across **3 objectives** and serves them via a **FastAPI** REST API backed by **MLflow** experiment tracking.

### Models

**Classification** — target: `is_acceptee` (reservation confirmation)
- CLF1: Logistic Regression
- CLF2: HistGradientBoosting Classifier
- CLF3: Gradient Boosting Classifier

**Regression** — target: `service_price`
- REG1: Ridge & Lasso
- REG2: Random Forest Regressor
- REG3: XGBoost Regressor

**Clustering** — reservation segmentation & anomaly detection
- CL1: Constrained K-Means (semi-supervised, label-seeded init)
- CL2: Semi-Supervised Gaussian Mixture Model
- CL6: Isolation Forest (anomaly detection)

### Feature Engineering

Input features (`NUMERIC_FEATURES`):
```
bookedcount, capacity, ticket_price, month, quarter, year,
budget, avg_provider_rating, avg_resolution_days,
service_type_enc, city_enc, event_type_enc, subcategory_enc
```

Classification uses an extended 17-feature set that includes log-transforms, fill rate, season, and target-encoded categorical rates.

### Key Files

| File | Purpose |
|---|---|
| `main.py` | Full ML pipeline: preprocessing, training, evaluation, model persistence |
| `api.py` | FastAPI application with all REST endpoints |
| `conftest.py` | Pytest fixtures |
| `tests/test_api.py` | API integration tests |
| `tests/test_pipeline.py` | Pipeline unit tests |
| `monitoring/prometheus.yml` | Prometheus scrape configuration |
| `monitoring/alerting_rules.yml` | Alert rules (high error rate, model drift, latency) |
| `monitoring/eventzilla-dashboard.json` | Pre-built Grafana dashboard |

### Running with Docker

```bash
cd Eventzilla_MLops_v2
cp .env.example .env
# Fill in DB_PASSWORD in .env
docker-compose up -d
```

Services started:
- FastAPI: `http://localhost:8000`
- MLflow UI: `http://localhost:5001`
- Prometheus: `http://localhost:9090`
- Grafana: `http://localhost:3000` (admin / eventzilla123)

### Running Locally

```bash
pip install -r requirements.txt
cp .env.example .env   # fill in DB_URI
python main.py retrain --objective all
uvicorn api:app --reload --port 8000
```

---

## 7. Module 4 — MLOps Automation (n8n)

### Overview

**n8n** is a self-hosted workflow automation platform used to automate the operational side of the MLOps lifecycle — scheduling model retraining, polling API health, routing Prometheus alerts, and sending notifications — without writing custom scripts.

### Workflows

#### Workflow 1 — Scheduled Model Retraining

Triggers a full model retrain on a defined schedule by calling the MLOps API's `/retrain/all` endpoint, then polls `/retrain/status/{job_id}` until the job completes.

```
[Cron Trigger: every Sunday 03:00]
      │
      ▼
HTTP POST /retrain/all
      │
      ▼
Extract job_id from response
      │
      ▼
[Wait 60s loop]
      │
      ▼
HTTP GET /retrain/status/{job_id}
      │
   ┌──┴──────────────────────────┐
success                        failed
   │                              │
Log metrics                  Send alert
to Slack/Email               + retry once
```

**Schedule:** Weekly full retrain every Sunday at 03:00, plus an on-demand trigger node for manual reruns.

#### Workflow 2 — API Health Check & Auto-Recovery

Continuously polls the `/health` endpoint across both the FastAPI MLOps API and the Flask API. On failure, sends an alert and optionally triggers a container restart via the Docker socket.

```
[Cron Trigger: every 5 minutes]
      │
      ▼
HTTP GET :8000/health  ──── HTTP GET :5000/health
      │                              │
   healthy                       unhealthy
      │                              │
  log OK                    Send notification
                                    │
                             [Wait 2 min]
                                    │
                             Retry health check
                                    │
                              still down?
                                    │
                           Trigger container restart
                           (Docker API or SSH)
```

**Monitored endpoints:**

| Service | URL | Expected status |
|---|---|---|
| MLOps API | `http://localhost:8000/health` | `{"status": "ok"}` |
| Flask API | `http://localhost:5000/health` | `200 OK` |
| MLflow UI | `http://localhost:5001` | `200 OK` |

#### Workflow 3 — Prometheus Alert Routing

Receives webhook payloads from **Alertmanager** (via the `/alert-webhook` endpoint on the FastAPI) and routes them to the appropriate notification channel based on severity and alert type.

```
[Alertmanager Webhook]
        │
        ▼
n8n Webhook Trigger
        │
        ▼
Parse alert payload
(alertname, severity, labels)
        │
   ┌────┴──────────────────────────────────┐
   │                                       │
critical / high                        warning / info
   │                                       │
Send Slack #alerts-critical            Send Slack #alerts-info
+ Email to team                        (no email)
+ Log to file
```

**Alert types handled:**

| Alert | Trigger | Channel |
|---|---|---|
| `HighErrorRate` | Error rate > 5% | Slack critical + email |
| `HighLatency` | p95 latency > 2s | Slack critical |
| `ModelDrift` | Drift score > 2.0 on any feature | Slack warning |
| `APIDown` | Health check fails | Slack critical + email |
| `LowConfidence` | Avg CLF confidence drops > 30% | Slack warning |

### Setting Up n8n

```bash
# Docker (recommended)
docker run -it --rm \
  --name n8n \
  -p 5678:5678 \
  -v ~/.n8n:/home/node/.n8n \
  n8nio/n8n

# n8n UI available at http://localhost:5678
```

Import the workflow JSON files from the `n8n/` directory (if provided) or recreate the workflows using the node descriptions above.

### n8n Credentials Required

| Credential | Used by |
|---|---|
| HTTP Basic Auth (or Bearer) | MLOps API calls |
| Slack OAuth | Alert notifications |
| SMTP | Email alerts |
| Docker API (optional) | Auto-restart on failure |

---

## 8. Module 5 — Web Application (PI WEB App)

### Overview

A full-stack application combining an **Angular 18** SPA frontend with a **Flask** Python backend. The frontend embeds Power BI reports and exposes role-based dashboards. The backend serves ML model predictions and real-time monitoring data.

### Frontend (`eventzilla-frontend/`)

**Tech stack:** Angular 18, Bootstrap 5, Power BI Client SDK, Socket.IO, RxJS

**Routes and roles:**

| Route | Component | Required Role |
|---|---|---|
| `/login` | `LoginComponent` | — |
| `/dashboard` | `DashboardComponent` | `qualite` |
| `/dashboard-finance` | `DashboardFinanceComponent` | `finance` |
| `/dashboard-produit` | `DashboardProduitComponent` | `produit` |
| `/dashboard-marketing` | `DashboardMarketingComponent` | `marketing` |
| `/dashboard-mlops` | `DashboardMlopsComponent` | authenticated |

**Services:**

| Service | Purpose |
|---|---|
| `AuthService` | JWT-based authentication and role management |
| `MlService` | Calls Flask ML API for predictions |
| `ChatbotService` | AI chatbot integration |
| `NotificationService` | Real-time push notifications |
| `UserChatService` | User-to-user messaging via Socket.IO |
| `WebRTCCallService` | Video/audio call capability |
| `I18nService` | Internationalization support |

**Start the frontend:**
```bash
cd eventzilla-frontend
npm install
ng serve
# App available at http://localhost:4200
```

### Backend (`eventzilla_backend/`)

**Tech stack:** Flask, scikit-learn, pandas, Prometheus Client, SQLAlchemy

The Flask backend exposes ML inference endpoints and Prometheus metrics at port **5000**.

**Key files:**

| File | Purpose |
|---|---|
| `app.py` | Flask application, all REST endpoints, Prometheus instrumentation |
| `train_pipeline.py` | Offline training script for quality/finance/product models |
| `simulate_scenarios.py` | Load and drift simulation for monitoring demos |

**Start the backend stack:**
```bash
cd eventzilla_backend
docker-compose up -d
```

This starts Flask API (5000), MLflow UI (5001), Prometheus (9090), Grafana (3000), and Alertmanager (9093).

---

## 9. Module 6 — Business Intelligence (Power BI)

### Overview

A Power BI report (`Eventzilla_PBI.pbip`) with **10 pages** connected to the PostgreSQL DW via a star-schema semantic model.

### Report Pages

| Page | Focus Area |
|---|---|
| Dashboard | Executive overview KPIs |
| Product — Engagement | Ticket sales, booking rates, fill rates |
| Product — Performance | Provider performance, service metrics |
| Finance1 | Revenue, budget vs actuals |
| Finance Avancé | Advanced financial analysis and forecasts |
| Marketing | Campaign spend and reach |
| Marketing — Benchmark | Competitor comparison analysis |
| Quality MG | Quality management KPIs (complaints, resolution times) |
| Quality MG — Détail | Granular quality drill-through |
| Our SDG | Sustainable Development Goals tracking |

### Semantic Model Tables

**Dimension tables:** `dim_beneficiaire`, `dim_categorie`, `dim_subcategorie`, `dim_concurrent`, `dim_date`, `dim_evenement`, `dim_prestataire`

**Fact tables:** `fact_reservation`, `fact_finance`, `fact_feedback`, `fact_benchmark`

### Opening the Report

1. Open `bi/bi/Eventzilla_PBI.pbip` in Power BI Desktop.
2. Update the PostgreSQL connection string in the Semantic Model settings.
3. Refresh the data model.

---

## 10. Data Model

```
                    ┌─────────────┐
                    │  dim_date   │
                    └──────┬──────┘
                           │
┌──────────────┐    ┌──────▼──────────┐    ┌──────────────────┐
│dim_evenement │────│ fact_reservation │────│ dim_prestataire  │
└──────────────┘    └──────┬──────────┘    └────────┬─────────┘
                           │                         │
              ┌────────────┼──────────────┐          │
              │            │              │          │
       ┌──────▼─────┐ ┌────▼──────┐ ┌────▼──────┐   │
       │fact_finance│ │fact_feed  │ │fact_bench │   │
       └────────────┘ │  back     │ │  mark     │   │
                      └───────────┘ └───────────┘   │
                                                     │
                                        ┌────────────▼──────┐
                                        │  dim_subcategorie │
                                        └───────────────────┘
                                        
dim_beneficiaire and dim_concurrent are standalone dimension tables.
```

---

## 11. Prerequisites

| Component | Version |
|---|---|
| Python | ≥ 3.11 |
| Node.js | ≥ 18 |
| Angular CLI | ≥ 18 |
| Docker & Docker Compose | Latest |
| PostgreSQL | ≥ 14 |
| Talend Open Studio | 8.0.1 |
| Apache Airflow | ≥ 2.7 |
| n8n | ≥ 1.0 |
| Power BI Desktop | Latest |
| Java | ≥ 11 (for Talend) |

---

## 12. Getting Started

### 1. Set Up the Database

```sql
CREATE DATABASE eventzilla_sa;
CREATE DATABASE eventzilla_dw;
```

### 2. Run the ETL Pipeline (Talend + Airflow)

Open the `Eventzilla_Talend` project in Talend Open Studio.

1. Configure the `eventzilla_sa` and `eventzilla_dw` connections in `metadata/connections/`.
2. Update the `projet_path` context variable to point to your data files.
3. Export/build the Talend jobs to generate runnable JARs or shell scripts.
4. Copy the generated job scripts to `$AIRFLOW_HOME/talend_jobs/`.
5. Copy the Airflow DAG files to `$AIRFLOW_HOME/dags/`.
6. Start Airflow and trigger the `eventzilla_staging_area` DAG manually for the first run:

```bash
airflow dags trigger eventzilla_staging_area
```

The `eventzilla_data_warehouse` DAG will trigger automatically once staging completes.

### 3. Start the MLOps API

```bash
cd Eventzilla_MLops_v2
cp .env.example .env
# Set DB_URI=postgresql://user:password@host:5432/eventzilla_dw
docker-compose up -d
# Trigger initial training
curl -X POST http://localhost:8000/retrain -H "Content-Type: application/json" \
     -d '{"objective": "all"}'
```

### 4. Set Up n8n Automation

```bash
docker run -d --name n8n -p 5678:5678 -v ~/.n8n:/home/node/.n8n n8nio/n8n
```

Open `http://localhost:5678`, import the workflow files, and configure the credentials (MLOps API URL, Slack webhook, SMTP).

### 5. Start the Web Application

```bash
# Backend
cd "PI WEB app/eventzilla_backend"
docker-compose up -d

# Frontend
cd "PI WEB app/eventzilla-frontend"
npm install
ng serve
```

### 6. Open Power BI

Open `bi/bi/Eventzilla_PBI.pbip` in Power BI Desktop and connect to your `eventzilla_dw` database.

---

## 13. Environment Variables

### MLOps (`Eventzilla_MLops_v2/.env`)

| Variable | Default | Description |
|---|---|---|
| `DB_URI` | *(required)* | PostgreSQL connection URI for the DW |
| `MLFLOW_TRACKING_URI` | local file | MLflow tracking server URI |
| `TEST_SIZE` | `0.2` | Train/test split ratio |
| `MODEL_DIR` | `models` | Directory to persist trained models |
| `RIDGE_ALPHA` | `1.0` | Ridge regression alpha |
| `LASSO_ALPHA` | `0.01` | Lasso regression alpha |
| `RF_N_ESTIMATORS` | `100` | Random Forest estimator count |
| `XGB_N_ESTIMATORS` | `100` | XGBoost estimator count |
| `KMEANS_K` | `3` | KMeans cluster count |
| `GMM_K` | `3` | GMM component count |
| `IF_CONTAMINATION` | `0.05` | Isolation Forest contamination rate |
| `CLUSTERING_MAX_SAMPLES` | `5000` | OOM guard for clustering |

---

## 14. API Reference

### MLOps API (`http://localhost:8000`)

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/health` | Liveness and model-readiness check |
| `GET` | `/model/info` | List all models and feature names |
| `GET` | `/metrics` | Prometheus scrape endpoint |
| `POST` | `/predict/classification` | Predict reservation confirmation probability |
| `POST` | `/predict/regression` | Predict service price |
| `POST` | `/predict/clustering` | Cluster assignment + anomaly score |
| `POST` | `/predict` | Alias for `/predict/regression` |
| `POST` | `/predict/regression/batch` | Batch regression predictions |
| `POST` | `/retrain` | Enqueue a retrain job (async) |
| `GET` | `/retrain/status/{job_id}` | Poll retrain job status |
| `POST` | `/retrain/all` | Retrain all objectives |
| `POST` | `/simulate` | Trigger monitoring simulation scenarios |
| `POST` | `/alert-webhook` | Alertmanager webhook receiver |

**Example — Regression prediction:**

```bash
curl -X POST http://localhost:8000/predict/regression \
  -H "Content-Type: application/json" \
  -d '{
    "bookedcount": 15, "capacity": 200, "ticket_price": 80,
    "month": 6, "quarter": 2, "year": 2024,
    "budget": 8000, "avg_provider_rating": 4.2,
    "avg_resolution_days": 3,
    "service_type_enc": 1, "city_enc": 0,
    "event_type_enc": 2, "subcategory_enc": 0
  }'
```

### Flask API (`http://localhost:5000`)

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/health` | Health check |
| `GET` | `/metrics` | Prometheus metrics |
| `POST` | `/predict/quality` | Quality model predictions |
| `POST` | `/predict/finance` | Finance model predictions |
| `POST` | `/predict/produit` | Product model predictions |

---

## 15. Monitoring Stack

| Service | URL | Credentials |
|---|---|---|
| Grafana | `http://localhost:3000` | admin / eventzilla123 |
| Prometheus | `http://localhost:9090` | — |
| Alertmanager | `http://localhost:9093` | — |
| MLflow UI | `http://localhost:5001` | — |
| n8n | `http://localhost:5678` | set on first login |
| Airflow UI | `http://localhost:8080` | admin / admin (default) |

### Key Metrics

| Metric | Type | Description |
|---|---|---|
| `eventzilla_api_requests_total` | Counter | Total requests by method/endpoint/status |
| `eventzilla_api_request_duration_seconds` | Histogram | Request latency by endpoint |
| `eventzilla_regression_predictions_total` | Counter | Regression prediction count |
| `eventzilla_classification_predictions_total` | Counter | Classification prediction count |
| `eventzilla_anomaly_detections_total` | Counter | Anomaly detections by label |
| `eventzilla_predicted_service_price` | Histogram | Distribution of predicted prices |
| `eventzilla_clf_confidence_score` | Histogram | Classification confidence distribution |
| `eventzilla_drift_score` | Gauge | Feature drift vs baseline per feature |
| `eventzilla_high_risk_predictions_total` | Counter | KPI M21 high-risk reservation count |
| `eventzilla_cpu_percent` | Gauge | Host CPU usage |
| `eventzilla_memory_bytes` | Gauge | Host memory usage |

### Alert Rules

Alerts are defined in `alerting_rules.yml` and route to Alertmanager. Notifications are logged via the `/alert-webhook` endpoint.

---

## 16. Testing

### MLOps Tests

```bash
cd Eventzilla_MLops_v2
pip install -r requirements.txt
pytest tests/ -v --cov=. --cov-report=term-missing
```

### Code Quality

```bash
flake8 .
black --check .
isort --check .
```

### Makefile Shortcuts

```bash
make lint     # Run flake8 + black + isort checks
make test     # Run pytest
make run      # Start the API with uvicorn
make docker   # Build and start Docker services
```

---

## Contributing

1. Fork the repository.
2. Create a feature branch: `git checkout -b feature/my-feature`.
3. Commit your changes following conventional commits.
4. Open a pull request targeting `main`.

---

## License

This project was developed as an academic/workshop deliverable. All rights reserved by the project authors.

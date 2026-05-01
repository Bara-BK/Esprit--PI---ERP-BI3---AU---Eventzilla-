"""
MLOps Workshop - api.py (EventZilla Edition)
FastAPI REST API serving all 9 EventZilla models across 2 objectives.

Endpoints:
  GET  /health
  GET  /model/info
  GET  /metrics              ← Prometheus scrape endpoint
  POST /predict/regression   ← service_price prediction (best of REG1–REG3)
  POST /predict/clustering   ← cluster assignment (CL1–CL5) + anomaly (CL6)
  POST /retrain              ← trigger full retrain for an objective
  POST /retrain/all          ← retrain all objectives

Input features order (NUMERIC_FEATURES):
  bookedcount, capacity, ticket_price, month, quarter, year,
  budget, avg_provider_rating, avg_resolution_days,
  service_type_enc, city_enc, event_type_enc, subcategory_enc
"""

import logging
import os
import time
from contextlib import asynccontextmanager
from typing import Dict, List, Optional

import joblib
import psutil
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    REGISTRY,
    Counter,
    Gauge,
    Histogram,
    Info,
    generate_latest,
)
from pydantic import BaseModel, Field

from main import (
    BEST_CLF_PATH,
    BEST_REG_PATH,
    CLF_SCALER_PATH,
    CL_SCALER_PATH,
    EXPERIMENT_CLF,
    EXPERIMENT_CL,
    EXPERIMENT_REG,
    KMEANS_PATH,
    NUMERIC_FEATURES,
    REG_SCALER_PATH,
    predict_classification,
    predict_clustering,
    predict_regression,
    retrain,
    retrain_all,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger(__name__)

# ── Prometheus metrics ─────────────────────────────────────────────────────────

REQUEST_COUNT = Counter(
    "eventzilla_api_requests_total",
    "Total HTTP requests",
    ["method", "endpoint", "http_status"],
)
REQUEST_LATENCY = Histogram(
    "eventzilla_api_request_duration_seconds",
    "HTTP request latency",
    ["endpoint"],
    buckets=[0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5],
)
REGRESSION_PREDICTION_COUNT = Counter(
    "eventzilla_regression_predictions_total",
    "Total regression predictions served",
)
CLUSTERING_PREDICTION_COUNT = Counter(
    "eventzilla_clustering_predictions_total",
    "Total clustering predictions served",
)
ANOMALY_COUNT = Counter(
    "eventzilla_anomaly_detections_total",
    "Isolation Forest anomaly detections",
    ["label"],  # "normal" or "anomaly"
)
PREDICTED_PRICE = Histogram(
    "eventzilla_predicted_service_price",
    "Distribution of predicted service prices",
    buckets=[500, 1000, 2000, 5000, 10000, 20000, 50000],
)
RETRAIN_COUNT = Counter(
    "eventzilla_retrains_total",
    "Total retrain cycles",
    ["objective", "status"],
)
CLASSIFICATION_PREDICTION_COUNT = Counter(
    "eventzilla_classification_predictions_total",
    "Total classification predictions served",
)
CONFIRMATION_RISK_COUNT = Counter(
    "eventzilla_high_risk_predictions_total",
    "Reservations flagged as high-risk (KPI M21)",
)
MODEL_INFO_GAUGE = Info("eventzilla_model", "Active model information")

# System metrics
CPU_USAGE        = Gauge("eventzilla_cpu_percent",            "CPU usage %")
MEMORY_USAGE     = Gauge("eventzilla_memory_bytes",           "Memory used bytes")
MEMORY_PERCENT   = Gauge("eventzilla_memory_percent",         "Memory used %")
DISK_USAGE       = Gauge("eventzilla_disk_bytes",             "Disk used bytes")
API_UPTIME       = Gauge("eventzilla_api_uptime_seconds",     "API uptime seconds")


def update_system_metrics():
    try:
        CPU_USAGE.set(psutil.cpu_percent(interval=0.1))
        mem = psutil.virtual_memory()
        MEMORY_USAGE.set(mem.used)
        MEMORY_PERCENT.set(mem.percent)
        DISK_USAGE.set(psutil.disk_usage("/").used)
    except Exception as exc:
        log.warning("System metrics error: %s", exc)


# ── Pydantic schemas ───────────────────────────────────────────────────────────

class FeatureInput(BaseModel):
    """
    Feature vector matching NUMERIC_FEATURES order.
    Categorical fields (service_type, city, event_type, subcategory) must be
    label-encoded externally or passed as integer codes.
    """
    bookedcount:          float = Field(..., description="Number of booked tickets", example=15)
    capacity:             float = Field(..., description="Total event capacity",      example=200)
    ticket_price:         float = Field(..., description="Ticket price (TND)",        example=80.0)
    month:                float = Field(..., description="Month (1–12)",               example=6)
    quarter:              float = Field(..., description="Quarter (1–4)",              example=2)
    year:                 float = Field(..., description="Year",                       example=2024)
    budget:               float = Field(..., description="Event budget (TND)",         example=8000.0)
    avg_provider_rating:  float = Field(..., description="Provider avg rating (1–5)", example=4.2)
    avg_resolution_days:  float = Field(..., description="Avg complaint resolution",  example=3.0)
    service_type_enc:     float = Field(..., description="service_type label code",   example=1)
    city_enc:             float = Field(..., description="city label code",            example=0)
    event_type_enc:       float = Field(..., description="event_type label code",      example=2)
    subcategory_enc:      float = Field(..., description="subcategory label code",     example=0)

    def to_list(self) -> list:
        return [
            self.bookedcount, self.capacity, self.ticket_price,
            self.month, self.quarter, self.year,
            self.budget, self.avg_provider_rating, self.avg_resolution_days,
            self.service_type_enc, self.city_enc, self.event_type_enc, self.subcategory_enc,
        ]


class RegressionResponse(BaseModel):
    predicted_service_price: float
    model: str
    features: Dict[str, float]


class ClusteringResponse(BaseModel):
    kmeans_cluster:   int
    gmm_cluster:      int
    gmm_probability:  float
    anomaly_label:    int   # 1 = normal, -1 = anomaly
    anomaly_score:    float
    features:         Dict[str, float]


class ClassificationResponse(BaseModel):
    confirmation_probability: float
    prediction:   int      # 1 = Confirmed, 0 = Not Confirmed
    label:        str
    high_risk:    bool     # True when prob < 0.35 — triggers KPI M21
    kpi_m21:      str      # "FLAGGED" or "OK"
    model:        str
    features:     Dict[str, float]


class BatchRegressionRequest(BaseModel):
    samples: List[FeatureInput]


class BatchRegressionResponse(BaseModel):
    predictions: List[RegressionResponse]


class RetrainRequest(BaseModel):
    objective: str = Field(
        "all",
        description="'classification', 'regression', 'clustering', or 'all'",
        example="all",
    )


class RetrainResponse(BaseModel):
    status:    str
    objective: str
    metrics:   dict
    message:   str


class HealthResponse(BaseModel):
    status:                str
    classification_ready:  bool
    regression_ready:      bool
    clustering_ready:      bool


class ModelInfoResponse(BaseModel):
    classification_models: List[str]
    regression_models:     List[str]
    clustering_models:     List[str]
    feature_names:         List[str]
    experiments:           Dict[str, str]


# ── Lifespan ───────────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    log.info("Starting EventZilla Multi-Model API ...")
    clf_ready = os.path.exists(BEST_CLF_PATH) and os.path.exists(CLF_SCALER_PATH)
    reg_ready = os.path.exists(BEST_REG_PATH) and os.path.exists(REG_SCALER_PATH)
    cl_ready  = os.path.exists(KMEANS_PATH) and os.path.exists(CL_SCALER_PATH)
    MODEL_INFO_GAUGE.info({
        "classification_ready": str(clf_ready),
        "regression_ready":     str(reg_ready),
        "clustering_ready":     str(cl_ready),
        "classification_experiment": EXPERIMENT_CLF,
        "regression_experiment":     EXPERIMENT_REG,
        "clustering_experiment":     EXPERIMENT_CL,
    })
    if not clf_ready:
        log.warning("No classification models found. Call POST /retrain first.")
    if not reg_ready:
        log.warning("No regression models found. Call POST /retrain first.")
    if not cl_ready:
        log.warning("No clustering models found. Call POST /retrain first.")
    app.state.start_time = time.time()
    yield
    log.info("Shutting down API.")


app = FastAPI(
    title="EventZilla MLOps API",
    description=(
        "Multi-model REST API for EventZilla DW.\n\n"
        "**Classification (CLF1–CLF3):** predict reservation confirmation (`is_acceptee`).\n"
        "**Regression (REG1–REG3):** predict `service_price`.\n"
        "**Clustering (CL1, CL2, CL6):** segment reservations + anomaly detection.\n\n"
        "Metrics available at `/metrics` for Prometheus."
    ),
    version="2.0.0",
    lifespan=lifespan,
)

# ── CORS (allow webapp on :8501 to call the API on :8000) ─────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:8501", "http://127.0.0.1:8501"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Middleware ─────────────────────────────────────────────────────────────────

@app.middleware("http")
async def prometheus_middleware(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    duration = time.perf_counter() - start
    path = request.url.path
    REQUEST_LATENCY.labels(endpoint=path).observe(duration)
    REQUEST_COUNT.labels(
        method=request.method,
        endpoint=path,
        http_status=str(response.status_code),
    ).inc()
    return response


# ── Routes ─────────────────────────────────────────────────────────────────────

@app.get("/metrics", tags=["Monitoring"])
def metrics():
    """Prometheus scrape endpoint."""
    update_system_metrics()
    if hasattr(app.state, "start_time"):
        API_UPTIME.set(time.time() - app.state.start_time)
    return Response(generate_latest(REGISTRY), media_type=CONTENT_TYPE_LATEST)


@app.get("/health", response_model=HealthResponse, tags=["System"])
def health():
    """Liveness + readiness check for all three model groups."""
    clf_ready = os.path.exists(BEST_CLF_PATH) and os.path.exists(CLF_SCALER_PATH)
    reg_ready = os.path.exists(BEST_REG_PATH) and os.path.exists(REG_SCALER_PATH)
    cl_ready  = os.path.exists(KMEANS_PATH) and os.path.exists(CL_SCALER_PATH)
    return {
        "status": "ok",
        "classification_ready": clf_ready,
        "regression_ready":     reg_ready,
        "clustering_ready":     cl_ready,
    }


@app.get("/model/info", response_model=ModelInfoResponse, tags=["System"])
def model_info():
    """Return information about all available models and features."""
    return {
        "classification_models": [
            "LogisticRegression (CLF1)",
            "HistGradientBoosting (CLF2)",
            "GradientBoosting (CLF3)",
        ],
        "regression_models": ["Ridge (REG1)", "Lasso (REG1)", "RandomForest (REG2)", "XGBoost (REG3)"],
        "clustering_models": [
            "KMeans-Constrained (CL1)",
            "GMM-SemiSupervised (CL2)",
            "IsolationForest (CL6)",
        ],
        "feature_names": NUMERIC_FEATURES,
        "experiments": {
            "classification": EXPERIMENT_CLF,
            "regression":     EXPERIMENT_REG,
            "clustering":     EXPERIMENT_CL,
        },
    }


@app.post("/predict/classification", response_model=ClassificationResponse, tags=["Prediction"])
def predict_clf(req: FeatureInput):
    """
    Predict reservation confirmation probability (is_acceptee).
    Returns risk score, label (Confirmed / Not Confirmed), and KPI M21 flag.
    Best model is auto-selected from LogisticRegression / HistGBM / GradientBoosting.
    """
    try:
        result = predict_classification(req.to_list())
        CLASSIFICATION_PREDICTION_COUNT.inc()
        if result["high_risk"]:
            CONFIRMATION_RISK_COUNT.inc()
        return result
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Classification error: {exc}")


@app.post("/predict/regression", response_model=RegressionResponse, tags=["Prediction"])
def predict_reg(req: FeatureInput):
    """
    Predict `service_price` using the best-performing regression model.

    The best model (Ridge / Lasso / RandomForest / XGBoost) is automatically
    selected during training based on R² score.
    """
    try:
        result = predict_regression(req.to_list())
        REGRESSION_PREDICTION_COUNT.inc()
        PREDICTED_PRICE.observe(result["predicted_service_price"])
        return result
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Regression error: {exc}")


@app.post("/predict/clustering", response_model=ClusteringResponse, tags=["Prediction"])
def predict_cl(req: FeatureInput):
    """
    Return cluster assignment from KMeans (CL1), GMM (CL2), and anomaly
    score from Isolation Forest (CL6).
    """
    try:
        result = predict_clustering(req.to_list())
        CLUSTERING_PREDICTION_COUNT.inc()
        label = "anomaly" if result["anomaly_label"] == -1 else "normal"
        ANOMALY_COUNT.labels(label=label).inc()
        return result
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Clustering error: {exc}")


@app.post("/predict", response_model=RegressionResponse, tags=["Prediction"])
def predict_default(req: FeatureInput):
    """
    Alias for /predict/regression — satisfies the workshop requirement for
    a working `/predict` endpoint.
    """
    return predict_reg(req)


@app.post("/predict/regression/batch", response_model=BatchRegressionResponse, tags=["Prediction"])
def predict_reg_batch(req: BatchRegressionRequest):
    """Batch regression predictions."""
    predictions = []
    for sample in req.samples:
        try:
            predictions.append(predict_regression(sample.to_list()))
            REGRESSION_PREDICTION_COUNT.inc()
        except FileNotFoundError as exc:
            raise HTTPException(status_code=503, detail=str(exc))
    return {"predictions": predictions}


@app.post("/retrain", response_model=RetrainResponse, tags=["Training"])
def trigger_retrain(req: RetrainRequest):
    """
    Trigger end-to-end retrain for one or all objectives.
    objective: 'regression' | 'clustering' | 'all'
    """
    objective = req.objective
    if objective not in ("classification", "regression", "clustering", "all"):
        raise HTTPException(
            status_code=422,
            detail="objective must be 'classification', 'regression', 'clustering', or 'all'",
        )
    try:
        log.info("Retrain triggered: objective=%s", objective)
        metrics = retrain(objective)
        RETRAIN_COUNT.labels(objective=objective, status="success").inc()
        MODEL_INFO_GAUGE.info({
            "classification_ready": str(os.path.exists(BEST_CLF_PATH)),
            "regression_ready":     str(os.path.exists(BEST_REG_PATH)),
            "clustering_ready":     str(os.path.exists(KMEANS_PATH)),
        })
        return {
            "status":    "success",
            "objective": objective,
            "metrics":   metrics,
            "message":   f"Retrain complete for objective='{objective}'.",
        }
    except Exception as exc:
        RETRAIN_COUNT.labels(objective=objective, status="failure").inc()
        log.error("Retrain failed: %s", exc)
        raise HTTPException(status_code=500, detail=f"Retrain failed: {exc}")


@app.post("/retrain/all", response_model=RetrainResponse, tags=["Training"])
def trigger_retrain_all():
    """Convenience endpoint to retrain all objectives at once."""
    return trigger_retrain(RetrainRequest(objective="all"))

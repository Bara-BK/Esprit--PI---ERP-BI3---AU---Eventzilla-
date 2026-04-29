"""
MLOps Workshop - main.py (EventZilla Edition)
Multi-model pipeline: 3 Regression + 6 Clustering models on EventZilla DW data.

Objectives:
  REGRESSION  (target: service_price)
    REG1 — Ridge & Lasso
    REG2 — Random Forest Regressor
    REG3 — XGBoost Regressor

  CLUSTERING  (target: reservation segmentation / anomaly detection)
    CL1 — Constrained K-Means (Semi-Supervised)
    CL2 — Semi-Supervised GMM
    CL3 — DBSCAN + Label Propagation
    CL4 — Hierarchical Agglomerative Clustering
    CL5 — Spectral Clustering
    CL6 — Isolation Forest (Anomaly Detection)

Public surface:
  preprocess()            -> data splits + scaler
  train(objective)        -> train one objective group ("regression" | "clustering")
  evaluate(objective)     -> evaluate saved models for that group
  predict_regression(f)   -> regression inference (uses best saved reg model)
  predict_clustering(f)   -> cluster assignment (uses best saved cl model)
  retrain(objective)      -> full cycle for one objective
  retrain_all()           -> full cycle for every objective
"""

import argparse
import json
import logging
import os
import socket
import warnings
from pathlib import Path
from urllib.parse import urlparse

import joblib
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import mlflow
import mlflow.sklearn
import numpy as np
import pandas as pd
from sklearn.cluster import (
    AgglomerativeClustering,
    DBSCAN,
    KMeans,
    SpectralClustering,
)
from sklearn.ensemble import IsolationForest, RandomForestRegressor
from sklearn.linear_model import Lasso, Ridge
from sklearn.metrics import (
    davies_bouldin_score,
    mean_absolute_error,
    mean_squared_error,
    r2_score,
    silhouette_score,
)
from sklearn.mixture import GaussianMixture
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import LabelEncoder, StandardScaler
from sklearn.semi_supervised import LabelPropagation

warnings.filterwarnings("ignore")

try:
    import xgboost as xgb
    _HAS_XGB = True
except ImportError:
    _HAS_XGB = False

# ── Logging ────────────────────────────────────────────────────────────────────
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger(__name__)

# ── Config from env ────────────────────────────────────────────────────────────
TEST_SIZE    = float(os.getenv("TEST_SIZE", 0.2))
RANDOM_STATE = 42
MODEL_DIR    = os.getenv("MODEL_DIR", "models")
ARTIFACT_DIR = os.getenv("ARTIFACT_DIR", "artifacts")
DB_URI       = os.getenv(
    "DB_URI",
    "postgresql://postgres:Bara2003@host.docker.internal:5432/dw_eventzilla"
    "?client_encoding=utf8",
)

# Ridge / Lasso
RIDGE_ALPHA = float(os.getenv("RIDGE_ALPHA", 1.0))
LASSO_ALPHA = float(os.getenv("LASSO_ALPHA", 0.01))

# Random Forest
RF_N_ESTIMATORS  = int(os.getenv("RF_N_ESTIMATORS", 100))
RF_MAX_DEPTH     = int(os.getenv("RF_MAX_DEPTH", 10))

# XGBoost
XGB_N_ESTIMATORS = int(os.getenv("XGB_N_ESTIMATORS", 100))
XGB_MAX_DEPTH    = int(os.getenv("XGB_MAX_DEPTH", 6))
XGB_LR           = float(os.getenv("XGB_LR", 0.1))

# Clustering
KMEANS_K      = int(os.getenv("KMEANS_K", 3))
GMM_K         = int(os.getenv("GMM_K", 3))
DBSCAN_EPS    = float(os.getenv("DBSCAN_EPS", 1.5))
DBSCAN_MIN    = int(os.getenv("DBSCAN_MIN_SAMPLES", 10))
HAC_K         = int(os.getenv("HAC_K", 3))
# Max rows for memory-heavy clustering (Spectral builds an N×N matrix)
CLUSTERING_MAX_SAMPLES = int(os.getenv("CLUSTERING_MAX_SAMPLES", 5000))
SPECTRAL_K    = int(os.getenv("SPECTRAL_K", 3))
IF_CONTAM     = float(os.getenv("IF_CONTAMINATION", 0.05))

# ── Experiment names ───────────────────────────────────────────────────────────
EXPERIMENT_REG = "eventzilla-regression"
EXPERIMENT_CL  = "eventzilla-clustering"

# ── Model paths ────────────────────────────────────────────────────────────────
os.makedirs(MODEL_DIR, exist_ok=True)
os.makedirs(ARTIFACT_DIR, exist_ok=True)
os.makedirs("mlruns-local", exist_ok=True)

# Regression
RIDGE_PATH  = os.path.join(MODEL_DIR, "ridge.pkl")
LASSO_PATH  = os.path.join(MODEL_DIR, "lasso.pkl")
RF_REG_PATH = os.path.join(MODEL_DIR, "rf_regressor.pkl")
XGB_PATH    = os.path.join(MODEL_DIR, "xgb_regressor.pkl")
REG_SCALER_PATH = os.path.join(MODEL_DIR, "reg_scaler.pkl")
# We track the "best" regression model path for the /predict endpoint
BEST_REG_PATH   = os.path.join(MODEL_DIR, "best_reg_model.pkl")

# Clustering
KMEANS_PATH    = os.path.join(MODEL_DIR, "kmeans.pkl")
GMM_PATH       = os.path.join(MODEL_DIR, "gmm.pkl")
DBSCAN_PATH    = os.path.join(MODEL_DIR, "dbscan.pkl")
HAC_PATH       = os.path.join(MODEL_DIR, "hac.pkl")
SPECTRAL_PATH  = os.path.join(MODEL_DIR, "spectral.pkl")
IF_PATH        = os.path.join(MODEL_DIR, "isolation_forest.pkl")
CL_SCALER_PATH = os.path.join(MODEL_DIR, "cl_scaler.pkl")

# ── MLflow helpers ─────────────────────────────────────────────────────────────

def _artifact_path(filename: str) -> str:
    return str(Path(ARTIFACT_DIR).joinpath(filename).resolve())


def _local_mlflow_uri() -> str:
    return f"file:{Path('mlruns-local').resolve().as_posix()}"


def _is_tracking_server_reachable(uri: str, timeout: float = 1.5) -> bool:
    parsed = urlparse(uri)
    host = parsed.hostname
    if not host:
        return False
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _resolve_mlflow_tracking_uri() -> str:
    configured = os.getenv("MLFLOW_TRACKING_URI")
    local = _local_mlflow_uri()
    if not configured:
        log.info("MLflow: no MLFLOW_TRACKING_URI set, using local backend at %s", local)
        return local
    parsed = urlparse(configured)
    if parsed.scheme in {"http", "https"} and not _is_tracking_server_reachable(configured):
        log.warning("MLflow server unreachable at %s, falling back to %s", configured, local)
        return local
    return configured

# ── SQL query (shared by both objectives) ─────────────────────────────────────

_SQL = """
SELECT
    fr.prestataire_id, fr.evenement_id,
    fr.bookedcount, fr.count AS capacity,
    fr.ticket_price, fr.is_acceptee, fr.is_annulee, fr.isavailable,
    dd.month, dd.quarter, dd.year,
    dp.service_type, dp.city,
    de.type AS event_type,
    ds.nom_subcategory,
    COALESCE(ff.service_price, 0) AS service_price,
    COALESCE(ff.budget, 0)        AS budget,
    COALESCE(fb.avg_rating, 0)    AS avg_provider_rating,
    COALESCE(fb.avg_resolution, 0) AS avg_resolution_days
FROM public.fact_reservation fr
JOIN public.dim_date dd        ON fr.date_id        = dd.date_id
JOIN public.dim_prestataire dp ON fr.prestataire_id = dp.prestataire_id
JOIN public.dim_evenement de   ON fr.evenement_id   = de.evenement_id
JOIN public.dim_subcategorie ds ON dp.subcategory_id = ds.subcategory_id
LEFT JOIN public.fact_finance ff
    ON fr.evenement_id=ff.evenement_id AND fr.prestataire_id=ff.prestataire_id
LEFT JOIN (
    SELECT prestataire_id,
           AVG(rating)           AS avg_rating,
           AVG(delai_resolution) AS avg_resolution
    FROM public.fact_feedback GROUP BY prestataire_id
) fb ON fr.prestataire_id = fb.prestataire_id
WHERE ff.service_price IS NOT NULL AND ff.service_price > 0
LIMIT 20000
"""

# Feature columns (numeric after encoding)
NUMERIC_FEATURES = [
    "bookedcount", "capacity", "ticket_price", "month", "quarter", "year",
    "budget", "avg_provider_rating", "avg_resolution_days",
    "service_type_enc", "city_enc", "event_type_enc", "subcategory_enc",
]

REG_TARGET = "service_price"

# ── Data loading & feature engineering ────────────────────────────────────────

def _load_raw() -> pd.DataFrame:
    """Load raw data from PostgreSQL DW."""
    try:
        from sqlalchemy import create_engine, text
        engine = create_engine(DB_URI, echo=False)
        with engine.connect() as conn:
            df = pd.read_sql(text(_SQL), conn)
        log.info("Loaded %d rows from DW", len(df))
    except Exception as exc:
        log.warning("DB unavailable (%s), generating synthetic data for demo.", exc)
        df = _synthetic_data()
    return df


def _synthetic_data(n: int = 2000) -> pd.DataFrame:
    """Synthetic EventZilla-like data for offline testing."""
    rng = np.random.default_rng(RANDOM_STATE)
    service_types = ["Catering", "Photography", "Music", "Decoration", "Security"]
    cities        = ["Tunis", "Sfax", "Sousse", "Bizerte", "Nabeul"]
    event_types   = ["Wedding", "Corporate", "Birthday", "Gala", "Conference"]
    subcats       = ["Premium", "Standard", "Budget"]

    return pd.DataFrame({
        "bookedcount":        rng.integers(1, 200, n),
        "capacity":           rng.integers(50, 500, n),
        "ticket_price":       rng.uniform(10, 300, n),
        "month":              rng.integers(1, 13, n),
        "quarter":            rng.integers(1, 5, n),
        "year":               rng.integers(2020, 2025, n),
        "service_price":      rng.uniform(500, 15000, n),
        "budget":             rng.uniform(1000, 50000, n),
        "avg_provider_rating":rng.uniform(1, 5, n),
        "avg_resolution_days":rng.uniform(0, 30, n),
        "service_type":       rng.choice(service_types, n),
        "city":               rng.choice(cities, n),
        "event_type":         rng.choice(event_types, n),
        "nom_subcategory":    rng.choice(subcats, n),
        "is_acceptee":        rng.integers(0, 2, n),
    })


def _encode(df: pd.DataFrame) -> pd.DataFrame:
    """Label-encode categorical columns in-place and return df."""
    for col, enc_col in [
        ("service_type",   "service_type_enc"),
        ("city",           "city_enc"),
        ("event_type",     "event_type_enc"),
        ("nom_subcategory","subcategory_enc"),
    ]:
        if col in df.columns:
            le = LabelEncoder()
            df[enc_col] = le.fit_transform(df[col].astype(str))
        else:
            df[enc_col] = 0
    return df

# ── Preprocess ─────────────────────────────────────────────────────────────────

def preprocess():
    """
    Load, encode, scale data.

    Returns:
        X_train_reg, X_test_reg, y_train_reg, y_test_reg,
        X_cl_scaled,                   (full dataset for clustering)
        labels_partial,                (partial labels for SSL, -1 = unknown)
        reg_scaler, cl_scaler,
        df_raw
    """
    df = _load_raw()
    df = _encode(df)
    df.dropna(subset=NUMERIC_FEATURES + [REG_TARGET], inplace=True)

    X_reg = df[NUMERIC_FEATURES].values.astype(float)
    y_reg = df[REG_TARGET].values.astype(float)

    # Regression split
    X_tr, X_te, y_tr, y_te = train_test_split(
        X_reg, y_reg, test_size=TEST_SIZE, random_state=RANDOM_STATE
    )
    reg_scaler = StandardScaler()
    X_tr = reg_scaler.fit_transform(X_tr)
    X_te = reg_scaler.transform(X_te)

    # Clustering (full dataset scaled, then capped to avoid OOM on Spectral)
    cl_scaler  = StandardScaler()
    X_cl       = cl_scaler.fit_transform(X_reg)

    # Partial labels for SSL (use is_acceptee when present, else -1)
    if "is_acceptee" in df.columns:
        labels_partial = df["is_acceptee"].fillna(-1).astype(int).values
        # Mask ~65% as unknown to simulate semi-supervised setting
        rng = np.random.default_rng(RANDOM_STATE)
        mask = rng.random(len(labels_partial)) < 0.65
        labels_partial[mask] = -1
    else:
        labels_partial = np.full(len(X_reg), -1, dtype=int)

    log.info(
        "Preprocess done: reg train=%d test=%d | clustering n=%d",
        len(X_tr), len(X_te), len(X_cl),
    )

    # ── Cap clustering set to avoid OOM (SpectralClustering builds N×N matrix) ──
    if len(X_cl) > CLUSTERING_MAX_SAMPLES:
        rng_sub = np.random.default_rng(RANDOM_STATE + 1)
        idx_sub = rng_sub.choice(len(X_cl), CLUSTERING_MAX_SAMPLES, replace=False)
        X_cl = X_cl[idx_sub]
        labels_partial = labels_partial[idx_sub]
        log.info("Clustering dataset capped to %d rows (OOM guard)", CLUSTERING_MAX_SAMPLES)

    return X_tr, X_te, y_tr, y_te, X_cl, labels_partial, reg_scaler, cl_scaler, df

# ── Regression training ────────────────────────────────────────────────────────

def _train_regression(X_tr, y_tr, log_mlflow: bool = True) -> dict:
    """Train Ridge, Lasso, RandomForest (and XGBoost if available)."""
    models = {}

    # --- Ridge ---
    ridge = Ridge(alpha=RIDGE_ALPHA)
    ridge.fit(X_tr, y_tr)
    models["ridge"] = ridge
    if log_mlflow:
        mlflow.log_param("ridge_alpha", RIDGE_ALPHA)

    # --- Lasso ---
    lasso = Lasso(alpha=LASSO_ALPHA, max_iter=5000)
    lasso.fit(X_tr, y_tr)
    models["lasso"] = lasso
    if log_mlflow:
        mlflow.log_param("lasso_alpha", LASSO_ALPHA)

    # --- Random Forest ---
    rf = RandomForestRegressor(
        n_estimators=RF_N_ESTIMATORS,
        max_depth=RF_MAX_DEPTH,
        random_state=RANDOM_STATE,
        n_jobs=-1,
    )
    rf.fit(X_tr, y_tr)
    models["rf"] = rf
    if log_mlflow:
        mlflow.log_param("rf_n_estimators", RF_N_ESTIMATORS)
        mlflow.log_param("rf_max_depth", RF_MAX_DEPTH)

    # --- XGBoost (optional) ---
    if _HAS_XGB:
        xgb_model = xgb.XGBRegressor(
            n_estimators=XGB_N_ESTIMATORS,
            max_depth=XGB_MAX_DEPTH,
            learning_rate=XGB_LR,
            random_state=RANDOM_STATE,
            verbosity=0,
        )
        xgb_model.fit(X_tr, y_tr)
        models["xgb"] = xgb_model
        if log_mlflow:
            mlflow.log_param("xgb_n_estimators", XGB_N_ESTIMATORS)
            mlflow.log_param("xgb_max_depth", XGB_MAX_DEPTH)
            mlflow.log_param("xgb_lr", XGB_LR)

    log.info("Regression models trained: %s", list(models.keys()))
    return models


def _eval_regression(models: dict, X_te, y_te, log_mlflow: bool = True) -> dict:
    """Evaluate all regression models, return metrics dict."""
    results = {}
    best_r2 = -np.inf
    best_name = None

    for name, model in models.items():
        y_pred = model.predict(X_te)
        rmse   = np.sqrt(mean_squared_error(y_te, y_pred))
        mae    = mean_absolute_error(y_te, y_pred)
        r2     = r2_score(y_te, y_pred)
        results[name] = {"rmse": rmse, "mae": mae, "r2": r2}
        log.info("[%s] RMSE=%.2f  MAE=%.2f  R²=%.4f", name, rmse, mae, r2)

        if log_mlflow:
            mlflow.log_metric(f"{name}_rmse", rmse)
            mlflow.log_metric(f"{name}_mae",  mae)
            mlflow.log_metric(f"{name}_r2",   r2)

        if r2 > best_r2:
            best_r2   = r2
            best_name = name

    results["_best"] = best_name
    log.info("Best regression model: %s (R²=%.4f)", best_name, best_r2)
    return results

# ── Clustering training ────────────────────────────────────────────────────────

def _train_clustering(X_cl, labels_partial, log_mlflow: bool = True) -> dict:
    """Train all 6 clustering models."""
    models = {}
    labeled_mask = labels_partial != -1

    # ── CL1: Constrained K-Means (label-seeded init) ──
    labeled_0 = X_cl[(labels_partial == 0)]
    labeled_1 = X_cl[(labels_partial == 1)]
    seeds = []
    if len(labeled_0) > 0:
        seeds.append(labeled_0.mean(axis=0))
    if len(labeled_1) > 0:
        seeds.append(labeled_1.mean(axis=0))
    # Fill remaining centroids randomly
    n_extra = max(0, KMEANS_K - len(seeds))
    rng = np.random.default_rng(RANDOM_STATE)
    extra = X_cl[rng.choice(len(X_cl), n_extra, replace=False)]
    init = np.vstack(seeds + [extra]) if seeds else "k-means++"
    kmeans = KMeans(n_clusters=KMEANS_K, init=init, n_init=1, random_state=RANDOM_STATE)
    kmeans.fit(X_cl)
    models["kmeans"] = kmeans
    if log_mlflow:
        mlflow.log_param("kmeans_k", KMEANS_K)

    # ── CL2: Semi-Supervised GMM (label-seeded means_init) ──
    means_init = None
    if len(seeds) >= 2:
        n_extra_g = max(0, GMM_K - len(seeds))
        extra_g   = X_cl[rng.choice(len(X_cl), n_extra_g, replace=False)] if n_extra_g > 0 else np.empty((0, X_cl.shape[1]))
        means_init = np.vstack(seeds[:GMM_K] + ([extra_g] if n_extra_g > 0 else []))[:GMM_K]
    gmm_kwargs = dict(n_components=GMM_K, covariance_type="full",
                      random_state=RANDOM_STATE, max_iter=200, n_init=3)
    if means_init is not None and len(means_init) == GMM_K:
        gmm_kwargs["means_init"] = means_init
    gmm = GaussianMixture(**gmm_kwargs)
    gmm.fit(X_cl)
    models["gmm"] = gmm
    if log_mlflow:
        mlflow.log_param("gmm_k", GMM_K)

    # ── CL3: DBSCAN + Label Propagation ──
    dbscan = DBSCAN(eps=DBSCAN_EPS, min_samples=DBSCAN_MIN)
    dbscan.fit(X_cl)
    # Store label propagation model if enough labeled data
    lp_model = None
    if labeled_mask.sum() > 10:
        lp = LabelPropagation(kernel="rbf", max_iter=500)
        try:
            lp.fit(X_cl, labels_partial)
            lp_model = lp
        except Exception as exc:
            log.warning("LabelPropagation failed: %s", exc)
    models["dbscan"] = (dbscan, lp_model)
    if log_mlflow:
        mlflow.log_param("dbscan_eps", DBSCAN_EPS)
        mlflow.log_param("dbscan_min_samples", DBSCAN_MIN)

    # ── CL4: Hierarchical Agglomerative Clustering ──
    hac = AgglomerativeClustering(n_clusters=HAC_K, linkage="ward")
    hac.fit(X_cl)
    models["hac"] = hac
    if log_mlflow:
        mlflow.log_param("hac_k", HAC_K)

    # ── CL5: Spectral Clustering ──
    spectral = SpectralClustering(
        n_clusters=SPECTRAL_K, affinity="rbf",
        random_state=RANDOM_STATE, n_init=5,
    )
    spectral.fit(X_cl)
    models["spectral"] = spectral
    if log_mlflow:
        mlflow.log_param("spectral_k", SPECTRAL_K)

    # ── CL6: Isolation Forest ──
    iso = IsolationForest(contamination=IF_CONTAM, random_state=RANDOM_STATE, n_jobs=-1)
    iso.fit(X_cl)
    models["isolation_forest"] = iso
    if log_mlflow:
        mlflow.log_param("if_contamination", IF_CONTAM)

    log.info("Clustering models trained: %s", [k for k in models if k != "dbscan" or True])
    return models


def _eval_clustering(models: dict, X_cl, log_mlflow: bool = True) -> dict:
    """Evaluate clustering models with Silhouette + Davies-Bouldin."""
    results = {}
    sample_n = min(5000, len(X_cl))
    idx = np.random.default_rng(RANDOM_STATE).choice(len(X_cl), sample_n, replace=False)
    X_s = X_cl[idx]

    def _safe_metrics(labels, name):
        unique = np.unique(labels[labels != -1])
        if len(unique) < 2:
            log.warning("[%s] Less than 2 clusters, skipping metrics.", name)
            return {}
        sil = silhouette_score(X_s, labels[idx], metric="euclidean")
        db  = davies_bouldin_score(X_s, labels[idx])
        log.info("[%s] Silhouette=%.4f  Davies-Bouldin=%.4f", name, sil, db)
        if log_mlflow:
            mlflow.log_metric(f"{name}_silhouette", sil)
            mlflow.log_metric(f"{name}_davies_bouldin", db)
        return {"silhouette": sil, "davies_bouldin": db}

    # KMeans
    results["kmeans"] = _safe_metrics(models["kmeans"].labels_, "kmeans")
    # GMM
    gmm_labels = models["gmm"].predict(X_cl)
    results["gmm"] = _safe_metrics(gmm_labels, "gmm")
    # DBSCAN
    dbscan_obj, _ = models["dbscan"]
    results["dbscan"] = _safe_metrics(dbscan_obj.labels_, "dbscan")
    # HAC
    results["hac"] = _safe_metrics(models["hac"].labels_, "hac")
    # Spectral
    results["spectral"] = _safe_metrics(models["spectral"].labels_, "spectral")
    # Isolation Forest: use predicted labels (1 = normal, -1 = anomaly)
    if_labels = models["isolation_forest"].predict(X_cl)
    results["isolation_forest"] = _safe_metrics(if_labels, "isolation_forest")

    return results

# ── Save helpers ───────────────────────────────────────────────────────────────

def _save_regression_models(models: dict, reg_scaler, best_name: str):
    mapping = {"ridge": RIDGE_PATH, "lasso": LASSO_PATH,
               "rf": RF_REG_PATH, "xgb": XGB_PATH}
    for name, model in models.items():
        if name in mapping:
            joblib.dump(model, mapping[name])
            log.info("Saved %s -> %s", name, mapping[name])
    joblib.dump(reg_scaler, REG_SCALER_PATH)
    if best_name and best_name in models:
        joblib.dump(models[best_name], BEST_REG_PATH)
        log.info("Best regression model (%s) saved -> %s", best_name, BEST_REG_PATH)


def _save_clustering_models(models: dict, cl_scaler):
    mapping = {
        "kmeans":           KMEANS_PATH,
        "gmm":              GMM_PATH,
        "hac":              HAC_PATH,
        "spectral":         SPECTRAL_PATH,
        "isolation_forest": IF_PATH,
    }
    for name, path in mapping.items():
        if name in models:
            joblib.dump(models[name], path)
            log.info("Saved %s -> %s", name, path)
    if "dbscan" in models:
        joblib.dump(models["dbscan"], DBSCAN_PATH)
        log.info("Saved dbscan -> %s", DBSCAN_PATH)
    joblib.dump(cl_scaler, CL_SCALER_PATH)

# ── Public API: retrain ────────────────────────────────────────────────────────

def retrain(objective: str = "all"):
    """
    Full retrain cycle for 'regression', 'clustering', or 'all'.
    Returns dict with metrics for the objective(s) trained.
    """
    assert objective in ("regression", "clustering", "all"), \
        f"objective must be 'regression', 'clustering', or 'all', got '{objective}'"

    mlflow.set_tracking_uri(_resolve_mlflow_tracking_uri())
    results = {}

    X_tr, X_te, y_tr, y_te, X_cl, labels_partial, reg_scaler, cl_scaler, _ = preprocess()

    # ── Regression ──
    if objective in ("regression", "all"):
        mlflow.set_experiment(EXPERIMENT_REG)
        with mlflow.start_run(run_name=f"regression-retrain"):
            mlflow.log_param("objective", "regression")
            mlflow.log_param("test_size", TEST_SIZE)
            reg_models = _train_regression(X_tr, y_tr, log_mlflow=True)
            reg_metrics = _eval_regression(reg_models, X_te, y_te, log_mlflow=True)

            # Artifact: residual plot for best model
            best = reg_metrics["_best"]
            y_pred = reg_models[best].predict(X_te)
            plt.figure(figsize=(7, 4))
            plt.scatter(y_te, y_pred - y_te, alpha=0.3, s=10)
            plt.axhline(0, color="red", linewidth=1)
            plt.xlabel("Actual service_price")
            plt.ylabel("Residual")
            plt.title(f"Residuals — {best}")
            rp = _artifact_path("residuals.png")
            plt.savefig(rp, dpi=80, bbox_inches="tight")
            plt.close()
            mlflow.log_artifact(rp, artifact_path="plots")

            _save_regression_models(reg_models, reg_scaler, best)
            for name, path in [("ridge", RIDGE_PATH), ("lasso", LASSO_PATH),
                                ("rf", RF_REG_PATH), ("xgb", XGB_PATH),
                                ("scaler", REG_SCALER_PATH)]:
                if os.path.exists(path):
                    mlflow.log_artifact(path, artifact_path="models")

            mlflow.sklearn.log_model(reg_models[best], f"best_reg_{best}")
            run_id = mlflow.active_run().info.run_id
            log.info("Regression MLflow run_id: %s", run_id)
            # ── Model versioning via MLflow Model Registry ──────────────────
            try:
                model_uri = f"runs:/{run_id}/best_reg_{best}"
                mv = mlflow.register_model(model_uri, "eventzilla-regression")
                log.info("Registered model version %s (run %s)", mv.version, run_id)
            except Exception as exc:
                log.warning("Model registration skipped: %s", exc)
        results["regression"] = reg_metrics

    # ── Clustering ──
    if objective in ("clustering", "all"):
        mlflow.set_experiment(EXPERIMENT_CL)
        with mlflow.start_run(run_name=f"clustering-retrain"):
            mlflow.log_param("objective", "clustering")
            mlflow.log_param("n_samples", len(X_cl))
            cl_models  = _train_clustering(X_cl, labels_partial, log_mlflow=True)
            cl_metrics = _eval_clustering(cl_models, X_cl, log_mlflow=True)

            # Artifact: cluster label distribution plot
            fig, axes = plt.subplots(1, 3, figsize=(14, 4))
            for ax, (name, labels) in zip(
                axes,
                [("KMeans", cl_models["kmeans"].labels_),
                 ("GMM", cl_models["gmm"].predict(X_cl)),
                 ("IsolationForest", cl_models["isolation_forest"].predict(X_cl))],
            ):
                unique, counts = np.unique(labels, return_counts=True)
                ax.bar([str(u) for u in unique], counts)
                ax.set_title(name)
                ax.set_xlabel("Cluster")
                ax.set_ylabel("Count")
            plt.tight_layout()
            cp = _artifact_path("cluster_distributions.png")
            plt.savefig(cp, dpi=80, bbox_inches="tight")
            plt.close()
            mlflow.log_artifact(cp, artifact_path="plots")

            _save_clustering_models(cl_models, cl_scaler)
            # Log KMeans as the representative clustering model
            mlflow.sklearn.log_model(cl_models["kmeans"], "best_cl_kmeans")
            run_id = mlflow.active_run().info.run_id
            log.info("Clustering MLflow run_id: %s", run_id)
            # ── Model versioning via MLflow Model Registry ──────────────────
            try:
                model_uri = f"runs:/{run_id}/best_cl_kmeans"
                mv = mlflow.register_model(model_uri, "eventzilla-clustering")
                log.info("Registered clustering model version %s (run %s)", mv.version, run_id)
            except Exception as exc:
                log.warning("Clustering model registration skipped: %s", exc)
        results["clustering"] = cl_metrics

    log.info("=== Retrain complete for objective='%s' ===", objective)
    return results


def retrain_all():
    return retrain("all")

# ── Public API: predict ────────────────────────────────────────────────────────

def predict_regression(features: list) -> dict:
    """
    Inference with the best saved regression model.
    features: list of floats matching NUMERIC_FEATURES order.
    """
    if not os.path.exists(BEST_REG_PATH):
        raise FileNotFoundError(
            f"No regression model at {BEST_REG_PATH}. Run retrain first."
        )
    model  = joblib.load(BEST_REG_PATH)
    scaler = joblib.load(REG_SCALER_PATH)
    X = np.array(features, dtype=float).reshape(1, -1)
    X_scaled = scaler.transform(X)
    prediction = float(model.predict(X_scaled)[0])
    return {
        "predicted_service_price": round(prediction, 2),
        "model": type(model).__name__,
        "features": dict(zip(NUMERIC_FEATURES, features)),
    }


def predict_clustering(features: list) -> dict:
    """
    Cluster assignment from all saved clustering models.
    features: list of floats matching NUMERIC_FEATURES order.
    """
    if not os.path.exists(KMEANS_PATH):
        raise FileNotFoundError(
            f"No clustering models at {MODEL_DIR}. Run retrain first."
        )
    scaler = joblib.load(CL_SCALER_PATH)
    X = np.array(features, dtype=float).reshape(1, -1)
    X_s = scaler.transform(X)

    result: dict = {"features": dict(zip(NUMERIC_FEATURES, features))}

    # KMeans
    result["kmeans_cluster"]  = int(joblib.load(KMEANS_PATH).predict(X_s)[0])
    # GMM
    result["gmm_cluster"]     = int(joblib.load(GMM_PATH).predict(X_s)[0])
    result["gmm_probability"] = float(joblib.load(GMM_PATH).predict_proba(X_s).max())
    # Isolation Forest
    iso = joblib.load(IF_PATH)
    result["anomaly_label"]   = int(iso.predict(X_s)[0])   # 1=normal, -1=anomaly
    result["anomaly_score"]   = round(float(iso.score_samples(X_s)[0]), 4)

    return result

# ── CLI ────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="EventZilla MLOps Pipeline")
    parser.add_argument(
        "command",
        choices=["preprocess", "retrain", "retrain-all",
                 "predict-regression", "predict-clustering"],
    )
    parser.add_argument("--objective", default="all",
                        choices=["regression", "clustering", "all"])
    parser.add_argument(
        "--features",
        type=str,
        default="10,100,50,6,2,2023,5000,4.2,3.0,1,0,2,0",
        help="Comma-separated feature values in NUMERIC_FEATURES order",
    )
    args = parser.parse_args()

    if args.command == "preprocess":
        preprocess()
    elif args.command == "retrain":
        retrain(args.objective)
    elif args.command == "retrain-all":
        retrain_all()
    elif args.command == "predict-regression":
        feats = [float(v) for v in args.features.split(",")]
        print(json.dumps(predict_regression(feats), indent=2))
    elif args.command == "predict-clustering":
        feats = [float(v) for v in args.features.split(",")]
        print(json.dumps(predict_clustering(feats), indent=2))

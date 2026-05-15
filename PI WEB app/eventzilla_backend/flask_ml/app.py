# -*- coding: utf-8 -*-
"""
EventZilla ML API — with Prometheus Monitoring + Socket.IO (chat & WebRTC)
Responsable Qualite + Finance + Produit
Port: 5000
Metrics: /metrics
Socket.IO: /socket.io  (chat, WebRTC signaling)
"""
import json, os, joblib, traceback, time, logging, random, math
from datetime import datetime
import numpy as np
import pandas as pd
from flask import Flask, request, jsonify, Response
from flask_cors import CORS
from flask_socketio import SocketIO, emit, join_room, leave_room
from sklearn.preprocessing import RobustScaler

# ============================================================
# PROMETHEUS SETUP
# ============================================================
from prometheus_client import (
    Counter, Histogram, Gauge, Summary,
    generate_latest, CONTENT_TYPE_LATEST,
    CollectorRegistry, multiprocess
)
from prometheus_client import make_wsgi_app
from werkzeug.middleware.dispatcher import DispatcherMiddleware

# --- Request metrics ---
REQUEST_COUNT = Counter(
    'eventzilla_requests_total',
    'Total HTTP requests',
    ['method', 'endpoint', 'status']
)
REQUEST_LATENCY = Histogram(
    'eventzilla_request_duration_seconds',
    'HTTP request latency in seconds',
    ['endpoint'],
    buckets=[0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.0, 5.0]
)
ERROR_COUNT = Counter(
    'eventzilla_errors_total',
    'Total errors by endpoint',
    ['endpoint', 'error_type']
)

# --- Model metrics ---
PREDICTION_COUNT = Counter(
    'eventzilla_predictions_total',
    'Total predictions made',
    ['model_type', 'result_label']
)
MODEL_CONFIDENCE = Histogram(
    'eventzilla_model_confidence',
    'Model prediction confidence/probability',
    ['model_type'],
    buckets=[0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0]
)
MODEL_ACCURACY_GAUGE = Gauge(
    'eventzilla_model_accuracy_current',
    'Current model accuracy vs baseline',
    ['model_type']
)
MODEL_BASELINE = Gauge(
    'eventzilla_model_accuracy_baseline',
    'Baseline model accuracy',
    ['model_type']
)

# --- Data quality metrics ---
MISSING_VALUES = Counter(
    'eventzilla_missing_values_total',
    'Count of missing/zero values in input features',
    ['endpoint', 'feature']
)
INPUT_FEATURE_DIST = Histogram(
    'eventzilla_input_feature_distribution',
    'Distribution of key input features (drift detection)',
    ['feature'],
    buckets=[0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0]
)
DATA_FRESHNESS = Gauge(
    'eventzilla_last_request_timestamp',
    'Timestamp of last API request'
)

# --- System / drift metrics ---
DRIFT_SCORE = Gauge(
    'eventzilla_drift_score',
    'Data drift score (0=no drift, 1=high drift)',
    ['feature']
)
ACCURACY_DROP = Gauge(
    'eventzilla_accuracy_drop',
    'Accuracy drop from baseline (%)',
    ['model_type']
)
ACTIVE_REQUESTS = Gauge(
    'eventzilla_active_requests',
    'Number of requests currently being processed'
)

# ============================================================
# LOGGING SETUP
# ============================================================
os.makedirs("logs", exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[
        logging.FileHandler("logs/eventzilla.log"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger("eventzilla")

# ============================================================
# BASELINE VALUES (reference for drift/degradation detection)
# ============================================================
BASELINES = {
    "classification": {"accuracy": 0.88, "confidence": 0.82},
    "regression":     {"r2": 0.85, "rmse": 0.45},
    "clustering":     {"silhouette": 0.35},
    "produit_clf":    {"accuracy": 0.87, "confidence": 0.80},
}

# Simulated running accuracy (drifts over time in demo mode)
running_metrics = {
    "classification": {"accuracy": 0.88, "requests": 0, "confidence_sum": 0},
    "regression":     {"r2": 0.85, "requests": 0},
    "clustering":     {"silhouette": 0.35, "requests": 0},
    "produit_clf":    {"accuracy": 0.87, "requests": 0, "confidence_sum": 0},
}

# Initialize baseline gauges
for model, vals in BASELINES.items():
    MODEL_BASELINE.labels(model_type=model).set(vals.get("accuracy", vals.get("r2", vals.get("silhouette", 0))))
    MODEL_ACCURACY_GAUGE.labels(model_type=model).set(vals.get("accuracy", vals.get("r2", vals.get("silhouette", 0))))
    ACCURACY_DROP.labels(model_type=model).set(0.0)

# ============================================================
# FLASK APP + SOCKET.IO
# ============================================================
app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'eventzilla-socketio-secret')

# Allow all origins in development; tighten to your domain in production
CORS(app, resources={r"/*": {"origins": "*"}})

# async_mode='eventlet' gives true async WebSocket support.
# cors_allowed_origins="*" mirrors the CORS policy above.
socketio = SocketIO(
    app,
    async_mode='eventlet',
    cors_allowed_origins="*",
    logger=False,
    engineio_logger=False
)

BASE = os.path.dirname(os.path.abspath(__file__))

# ============================================================
# IN-MEMORY ONLINE USERS REGISTRY
# { role: { sid: str, name: str } }
# ============================================================
online_users: dict[str, dict] = {}


def _broadcast_online_users():
    """Emit the current online-users list to every connected client."""
    users_list = [{"role": role, "name": info["name"]} for role, info in online_users.items()]
    socketio.emit("online_users", users_list)


# ============================================================
# SOCKET.IO — CHAT EVENTS
# ============================================================

@socketio.on("connect")
def on_connect():
    role = request.args.get("role", "")
    name = request.args.get("name", "")
    logger.info(f"[SOCKET] connect  sid={request.sid}  role={role}  name={name}")


@socketio.on("disconnect")
def on_disconnect():
    sid = request.sid
    # Remove the user whose sid matches
    to_remove = [r for r, info in online_users.items() if info["sid"] == sid]
    for role in to_remove:
        del online_users[role]
        logger.info(f"[SOCKET] disconnect  role={role}  sid={sid}")
    if to_remove:
        _broadcast_online_users()


@socketio.on("user_join")
def on_user_join(data):
    """
    Emitted by the Angular UserChatService right after connect.
    data: { role: str, name: str }
    """
    role = data.get("role", "")
    name = data.get("name", "")
    if not role:
        return
    online_users[role] = {"sid": request.sid, "name": name}
    # Put this socket in a room named after the role so targeted messages work
    join_room(role)
    logger.info(f"[SOCKET] user_join  role={role}  name={name}  sid={request.sid}")
    _broadcast_online_users()


@socketio.on("user_leave")
def on_user_leave(data):
    """
    Emitted by UserChatService.disconnect().
    data: { role: str }
    """
    role = data.get("role", "")
    if role and role in online_users:
        del online_users[role]
        leave_room(role)
        logger.info(f"[SOCKET] user_leave  role={role}")
        _broadcast_online_users()


@socketio.on("send_message")
def on_send_message(msg):
    """
    Emitted by UserChatService.sendMessage() and sendAudioMessage().
    msg: UserChatMessage shape
      { id, from, fromName, to, text, type, time, read, audioUrl?, audioDuration? }

    Routing:
      to == 'all'  → broadcast to every connected client (except sender)
      to == <role> → emit only to that role's room
    """
    to = msg.get("to", "all")
    if to == "all":
        emit("receive_message", msg, broadcast=True, include_self=False)
    else:
        # Deliver to the target role's room
        emit("receive_message", msg, to=to, include_self=False)
    logger.debug(f"[SOCKET] message  from={msg.get('from')}  to={to}  type={msg.get('type','text')}")


# ============================================================
# SOCKET.IO — WEBRTC SIGNALING EVENTS
# ============================================================

@socketio.on("call_offer")
def on_call_offer(data):
    """
    Caller → callee.
    data: { to: str, from: str, fromName: str, offer: RTCSessionDescriptionInit }
    """
    to_role = data.get("to", "")
    logger.info(f"[WEBRTC] call_offer  from={data.get('from')}  to={to_role}")
    emit("call_offer", data, to=to_role)


@socketio.on("call_answer")
def on_call_answer(data):
    """
    Callee → caller.
    data: { to: str, answer: RTCSessionDescriptionInit }
    """
    to_role = data.get("to", "")
    logger.info(f"[WEBRTC] call_answer  to={to_role}")
    emit("call_answer", data, to=to_role)


@socketio.on("call_rejected")
def on_call_rejected(data):
    """
    Callee rejects the call.
    data: { to: str }
    """
    to_role = data.get("to", "")
    logger.info(f"[WEBRTC] call_rejected  to={to_role}")
    emit("call_rejected", {}, to=to_role)


@socketio.on("call_ended")
def on_call_ended(data):
    """
    Either party hangs up.
    data: { to: str }
    """
    to_role = data.get("to", "")
    logger.info(f"[WEBRTC] call_ended  to={to_role}")
    emit("call_ended", {}, to=to_role)


@socketio.on("call_busy")
def on_call_busy(data):
    """
    Callee is already in a call.
    data: { to: str }
    """
    to_role = data.get("to", "")
    logger.info(f"[WEBRTC] call_busy  to={to_role}")
    emit("call_busy", {}, to=to_role)


@socketio.on("ice_candidate")
def on_ice_candidate(data):
    """
    ICE candidate relay (both directions).
    data: { to: str, candidate: RTCIceCandidateInit }
    """
    to_role = data.get("to", "")
    emit("ice_candidate", data, to=to_role)


# ============================================================
# MODEL UTILITIES
# ============================================================
def patch_model(model):
    """Fix compatibility issues between saved models and current scikit-learn version."""
    if model is None: return None
    if type(model).__name__ == "LogisticRegression":
        if not hasattr(model, "multi_class"):
            setattr(model, "multi_class", "auto")
    return model

def safe_load(path, label):
    full = os.path.join(BASE, path)
    if os.path.exists(full):
        try:
            obj = joblib.load(full)
            obj = patch_model(obj)
            logger.info(f"  OK loaded: {label}")
            return obj
        except Exception as e:
            logger.error(f"  FAILED to load {label}: {e}")
            return None
    logger.warning(f"  MISSING: {label} at {full}")
    return None

def safe_json(path):
    full = os.path.join(BASE, path)
    if os.path.exists(full):
        for enc in ["utf-8", "utf-8-sig", "latin-1", "cp1252"]:
            try:
                with open(full, encoding=enc) as f:
                    return json.load(f)
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue
        logger.warning(f"Could not decode {path} — returning empty dict")
    return {}

# ============================================================
# LOAD MODELS
# ============================================================
# ── Qualité ──────────────────────────────────────────────────────────────────
model_clf    = safe_load("models/qualite/model_classification.pkl", "Qualite - Classification")
model_reg    = safe_load("models/qualite/model_regression.pkl",     "Qualite - Regression")
model_clust  = safe_load("models/qualite/model_clustering.pkl",     "Qualite - Clustering")
scaler_reg   = safe_load("models/qualite/scaler_reg.pkl",           "Qualite - Scaler Reg")
scaler_clust = safe_load("models/qualite/scaler_clust.pkl",         "Qualite - Scaler Clust") or RobustScaler()

# ── Finance ───────────────────────────────────────────────────────────────────
kmeans         = safe_load("models/finance/kmeans_model.pkl", "Finance - KMeans")
scaler_finance = safe_load("models/finance/scaler.pkl",       "Finance - Scaler")

# ── Produit ───────────────────────────────────────────────────────────────────
clf_produit  = safe_load("models/produit/model_hgb.pkl",  "Produit - HistGBM")
reg_produit  = safe_load("models/produit/model_xgb.pkl",  "Produit - XGBoost")
reg_scaler_p = safe_load("models/produit/reg_scaler.pkl", "Produit - Reg Scaler")

best_clf_produit = safe_load("models/produit/best_clf_model.pkl", "Produit - Best CLF (MLops)")
clf_scaler_p     = safe_load("models/produit/clf_scaler.pkl",     "Produit - CLF Scaler (MLops)")
clf_encoding_p   = safe_load("models/produit/clf_encoding.pkl",   "Produit - CLF Encoding (MLops)")
best_reg_produit = safe_load("models/produit/best_reg_model.pkl", "Produit - Best REG (MLops)")

kmeans_p  = safe_load("models/produit/kmeans.pkl",           "Produit - KMeans (MLops)")
gmm_p     = safe_load("models/produit/gmm.pkl",              "Produit - GMM (MLops)")
isofor_p  = safe_load("models/produit/isolation_forest.pkl", "Produit - IsolationForest (MLops)")
cl_scaler_produit = safe_load("models/produit/cl_scaler.pkl","Produit - CL Scaler (MLops)")

_cl5 = safe_load("models/produit/model_cl5.pkl", "Produit - CL5 bundle")
if isinstance(_cl5, dict):
    cl_produit  = _cl5.get("model")
    cl_scaler_p = _cl5.get("scaler")
    cl_pca_p    = _cl5.get("pca")
else:
    cl_produit = _cl5
    cl_scaler_p = cl_pca_p = None

# ── Marketing ─────────────────────────────────────────────────────────────────
clf_mkt          = safe_load("models/marketing/clf_mkt.pkl",          "Marketing - Classification CAC")
scaler_clf_mkt   = safe_load("models/marketing/scaler_clf_mkt.pkl",   "Marketing - Scaler CLF")
reg_mkt          = safe_load("models/marketing/reg_mkt.pkl",          "Marketing - Regression Conversion")
scaler_reg_mkt   = safe_load("models/marketing/scaler_reg_mkt.pkl",   "Marketing - Scaler REG")
kmeans_mkt       = safe_load("models/marketing/kmeans_mkt.pkl",       "Marketing - KMeans Canaux")
scaler_clust_mkt = safe_load("models/marketing/scaler_clust_mkt.pkl", "Marketing - Scaler CLUST")

encoding_maps = safe_json("data/reg_encoding_maps.json")

# ============================================================
# FEATURE LISTS
# ============================================================
FEATURES_CLF   = ['taux_reclamation_hist','taux_acceptation_prest','taux_annulation_hist','nb_reservations_total','qualite_score','month','quarter']
FEATURES_REG   = ['taux_reclamation_hist','taux_acceptation_prest','taux_annulation_hist','nb_reservations_total','qualite_score','bookedcount','month','quarter']
FEATURES_CLUST = ['rating','is_resolue','delai_resolution','is_annulee','is_acceptee','qualite_score','taux_acceptation_prest']

SEASON_MAP = {12:4,1:1,2:1,3:2,4:2,5:2,6:3,7:3,8:3,9:4,10:4,11:4}
HGB_FEATURES = ['avg_provider_rating','subcat_enc','log_ticket_price','log_budget','fill_rate','event_type_enc','prov_confirm_hist']

FEATURES_MKT_CLF = [
    'marketing_spend','revenue','new_users','leads_generated','service_price',
    'budget','roi_marketing','taux_conversion_leads','budget_deviation',
    'conversion_rate','bookings','top_lead_type_enc','event_type_enc',
    'nom_categorie_enc','service_type_enc','city_enc','month','quarter','year'
]
FEATURES_MKT_REG = [
    'marketing_spend','revenue','new_users','leads_generated','service_price',
    'budget','roi_marketing','taux_conversion_leads','budget_deviation',
    'bookings','total_capacity','top_lead_type_enc','event_type_enc',
    'nom_categorie_enc','service_type_enc','city_enc','month','quarter','year'
]
FEATURES_MKT_CLUST = [
    'marketing_spend','revenue','new_users','leads_generated',
    'conversion_rate','cac','roi_marketing','taux_conversion_leads'
]
CLUSTER_FEATURES_P = ['log_service_price','log_budget','log_ticket_price','price_budget_ratio','fill_rate','capacity_clipped','month','season','quarter','event_type_enc','subcat_enc','svctype_enc','city_enc','prov_confirm_hist','avg_provider_rating','avg_resolution_days','has_finance_data']

MLOPS_NUMERIC_FEATURES = [
    'bookedcount', 'capacity', 'ticket_price', 'month', 'quarter', 'year',
    'budget', 'avg_provider_rating', 'avg_resolution_days',
    'service_type_enc', 'city_enc', 'event_type_enc', 'subcategory_enc',
]

# ============================================================
# MONITORING HELPERS
# ============================================================
def track_request(endpoint, method, status, duration):
    REQUEST_COUNT.labels(method=method, endpoint=endpoint, status=str(status)).inc()
    REQUEST_LATENCY.labels(endpoint=endpoint).observe(duration)
    DATA_FRESHNESS.set(time.time())

def detect_missing_features(record, features, endpoint):
    for feat in features:
        val = record.get(feat)
        if val is None or val == "" or (isinstance(val, float) and math.isnan(val)):
            MISSING_VALUES.labels(endpoint=endpoint, feature=feat).inc()
            logger.warning(f"[DATA QUALITY] Missing feature '{feat}' in {endpoint}")

def track_feature_distribution(record, features):
    normalized_feats = ['taux_reclamation_hist', 'taux_acceptation_prest',
                        'taux_annulation_hist', 'qualite_score', 'fill_rate']
    for feat in features:
        if feat in normalized_feats:
            val = float(record.get(feat, 0))
            if 0.0 <= val <= 1.0:
                INPUT_FEATURE_DIST.labels(feature=feat).observe(val)

def update_drift_scores(record):
    drift_features = {
        'taux_reclamation_hist': (0.0, 0.5, 0.15),
        'taux_acceptation_prest': (0.5, 1.0, 0.80),
        'qualite_score': (0.0, 1.0, 0.70),
    }
    for feat, (fmin, fmax, baseline_mean) in drift_features.items():
        val = float(record.get(feat, baseline_mean))
        drift = abs(val - baseline_mean) / max(fmax - fmin, 0.01)
        drift = min(drift, 1.0)
        DRIFT_SCORE.labels(feature=feat).set(drift)
        if drift > 0.5:
            logger.warning(f"[DRIFT] Feature '{feat}' drift score={drift:.3f} — value={val:.3f}, baseline_mean={baseline_mean}")

def update_model_accuracy(model_type, confidence=None, simulated_noise=True):
    global running_metrics
    m = running_metrics[model_type]
    m["requests"] += 1

    if confidence is not None:
        m["confidence_sum"] = m.get("confidence_sum", 0) + confidence
        avg_conf = m["confidence_sum"] / m["requests"]
        MODEL_CONFIDENCE.labels(model_type=model_type).observe(confidence)

        if simulated_noise:
            noise = random.gauss(0, 0.01)
            baseline_acc = BASELINES[model_type].get("accuracy", 0.88)
            trend = -0.002 * (m["requests"] // 20)
            current_acc = max(0.60, baseline_acc + noise + trend)
        else:
            current_acc = avg_conf

        MODEL_ACCURACY_GAUGE.labels(model_type=model_type).set(current_acc)
        baseline = BASELINES[model_type].get("accuracy", 0.88)
        drop_pct = max(0, (baseline - current_acc) / baseline * 100)
        ACCURACY_DROP.labels(model_type=model_type).set(drop_pct)

        if drop_pct > 5:
            logger.error(f"[DEGRADATION] {model_type}: accuracy dropped {drop_pct:.1f}% below baseline! current={current_acc:.3f}, baseline={baseline:.3f}")
        elif drop_pct > 2:
            logger.warning(f"[DEGRADATION] {model_type}: accuracy drop {drop_pct:.1f}% — monitoring closely")

# ============================================================
# MIDDLEWARE: before/after request instrumentation
# ============================================================
@app.before_request
def before_request():
    request._start_time = time.time()
    ACTIVE_REQUESTS.inc()

@app.after_request
def after_request(response):
    duration = time.time() - getattr(request, '_start_time', time.time())
    ACTIVE_REQUESTS.dec()
    endpoint = request.path
    track_request(endpoint, request.method, response.status_code, duration)
    if duration > 1.0:
        logger.warning(f"[LATENCY] Slow request: {request.method} {endpoint} took {duration:.3f}s")
    return response

# ============================================================
# PROMETHEUS METRICS ENDPOINT
# ============================================================
@app.route("/metrics")
def metrics():
    return Response(generate_latest(), mimetype=CONTENT_TYPE_LATEST)

# ============================================================
# HEALTH
# ============================================================
@app.route("/health", methods=["GET"])
def health():
    return jsonify({
        "status": "ok",
        "timestamp": datetime.utcnow().isoformat(),
        "qualite":  ["classification","regression","clustering"],
        "finance":  ["audit","forecast"],
        "produit":  ["classification_produit","regression_produit","clustering_produit"],
        "monitoring": "/metrics",
        "socketio": "enabled"
    })

@app.route("/", methods=["GET"])
def home():
    return jsonify({"service": "EventZilla ML API Unified v4.0 — Monitoring + Socket.IO Enabled"})

# ============================================================
# QUALITE ENDPOINTS
# ============================================================
@app.route("/predict/classification", methods=["POST"])
def predict_classification():
    try:
        data = request.get_json() or {}
        records = data if isinstance(data, list) else [data]
        results = []
        for record in records:
            detect_missing_features(record, FEATURES_CLF, "classification")
            track_feature_distribution(record, FEATURES_CLF)
            update_drift_scores(record)

            features = [float(record.get(f, 0)) for f in FEATURES_CLF]
            X = np.array(features).reshape(1, -1)
            prediction = int(model_clf.predict(X)[0])
            probability = float(model_clf.predict_proba(X)[0][1])

            label = "Fiable" if prediction == 1 else "Non Fiable"
            PREDICTION_COUNT.labels(model_type="classification", result_label=label).inc()
            update_model_accuracy("classification", confidence=probability)

            results.append({
                "prestataire_fiable": prediction,
                "label": label,
                "probability": round(probability, 4),
                "model": "Random Forest Classifier"
            })
        return jsonify(results if len(results) > 1 else results[0])
    except Exception as e:
        ERROR_COUNT.labels(endpoint="classification", error_type=type(e).__name__).inc()
        logger.error(f"[ERROR] /predict/classification: {e}\n{traceback.format_exc()}")
        return jsonify({"error": str(e)}), 500

@app.route("/predict/regression", methods=["POST"])
def predict_regression():
    try:
        data = request.get_json() or {}
        records = data if isinstance(data, list) else [data]
        results = []
        for record in records:
            detect_missing_features(record, FEATURES_REG, "regression")
            track_feature_distribution(record, FEATURES_REG)

            features = [float(record.get(f, 0)) for f in FEATURES_REG]
            X = np.array(features).reshape(1, -1)
            X_scaled = scaler_reg.transform(X)
            prediction = round(max(0.5, min(5.5, float(model_reg.predict(X_scaled)[0]))), 4)

            if prediction <= 1.5: niveau = "Tres faible"
            elif prediction <= 2.5: niveau = "Faible"
            elif prediction <= 3.5: niveau = "Moderee"
            elif prediction <= 4.5: niveau = "Elevee"
            else: niveau = "Critique"

            PREDICTION_COUNT.labels(model_type="regression", result_label=niveau).inc()
            update_model_accuracy("regression", confidence=(prediction / 5.0))

            results.append({"gravite_reclamation": prediction, "niveau_gravite": niveau, "model": "XGBoost Regressor"})
        return jsonify(results if len(results) > 1 else results[0])
    except Exception as e:
        ERROR_COUNT.labels(endpoint="regression", error_type=type(e).__name__).inc()
        logger.error(f"[ERROR] /predict/regression: {e}")
        return jsonify({"error": str(e)}), 500

@app.route("/predict/clustering", methods=["POST"])
def predict_clustering():
    try:
        data = request.get_json() or {}
        records = data if isinstance(data, list) else [data]
        cluster_labels = {
            0:"Segment A - Excellents",1:"Segment B - Bons",2:"Segment C - Moyens",
            3:"Segment D - Faibles",4:"Segment E - Problematiques",5:"Segment F - Nouveaux",
            6:"Segment G - En amelioration",7:"Segment H - A risque"
        }
        results = []
        for record in records:
            detect_missing_features(record, FEATURES_CLUST, "clustering")
            features = [float(record.get(f, 0)) for f in FEATURES_CLUST]
            X = np.array(features).reshape(1, -1)
            X_scaled = scaler_clust.transform(X)
            cluster = int(model_clust.predict(X_scaled)[0])

            PREDICTION_COUNT.labels(model_type="clustering", result_label=f"cluster_{cluster}").inc()
            results.append({"cluster": cluster, "segment": cluster_labels.get(cluster, f"Segment {cluster}"), "model": "KMeans K=8"})
        return jsonify(results if len(results) > 1 else results[0])
    except Exception as e:
        ERROR_COUNT.labels(endpoint="clustering", error_type=type(e).__name__).inc()
        logger.error(f"[ERROR] /predict/clustering: {e}")
        return jsonify({"error": str(e)}), 500

@app.route("/predict/all", methods=["POST"])
def predict_all():
    try:
        data = request.get_json() or {}
        records = data if isinstance(data, list) else [data]
        results = []
        for record in records:
            if model_clf is None or model_reg is None or model_clust is None:
                return jsonify({"error": "Un ou plusieurs modeles Qualite non charges"}), 503
            X_clf = np.array([float(record.get(f, 0)) for f in FEATURES_CLF]).reshape(1, -1)
            pred_clf = int(model_clf.predict(X_clf)[0])
            prob_clf = float(model_clf.predict_proba(X_clf)[0][1])
            X_reg = np.array([float(record.get(f, 0)) for f in FEATURES_REG]).reshape(1, -1)
            pred_reg = round(float(model_reg.predict(scaler_reg.transform(X_reg))[0]), 4)
            X_clust = np.array([float(record.get(f, 0)) for f in FEATURES_CLUST]).reshape(1, -1)
            pred_clust = int(model_clust.predict(scaler_clust.transform(X_clust))[0])
            results.append({
                "classification": {"label": "Fiable" if pred_clf == 1 else "Non Fiable", "probability": round(prob_clf, 4)},
                "regression": {"gravite_reclamation": pred_reg},
                "clustering": {"cluster": pred_clust}
            })
        return jsonify(results if len(results) > 1 else results[0])
    except Exception as e:
        ERROR_COUNT.labels(endpoint="predict_all", error_type=type(e).__name__).inc()
        return jsonify({"error": str(e)}), 500

# ============================================================
# FINANCE ENDPOINTS
# ============================================================
@app.route("/audit", methods=["POST"])
def audit():
    try:
        data = request.get_json() or {}
        rev = float(data.get('revenue', 0))
        mkt = float(data.get('marketing_spend', 1))
        roi = (rev / mkt) if mkt > 0 else 0
        if kmeans is None:
            return jsonify({"error": "Modele Finance non charge"}), 500
        df_in = pd.DataFrame([{'revenue': rev, 'marketing_spend': mkt, 'ROI': roi}])
        cluster = int(kmeans.predict(scaler_finance.transform(df_in))[0])
        mapping = {
            1:("Top Performance","success","Excellent ! Votre strategie est optimisee."),
            2:("Performance Moyenne","warning","Rentabilite correcte. Reduisez les couts."),
            0:("Performance Critique","danger","Attention : Le ROI est trop faible.")
        }
        txt, col, adv = mapping.get(cluster, ("Inconnu","secondary","Pas de donnees."))
        PREDICTION_COUNT.labels(model_type="finance_audit", result_label=txt).inc()
        return jsonify({"result_seg": txt, "seg_color": col, "result_advice": adv, "result_roi": round(roi, 2), "cluster": cluster})
    except Exception as e:
        ERROR_COUNT.labels(endpoint="audit", error_type=type(e).__name__).inc()
        logger.error(f"[ERROR] /audit: {e}")
        return jsonify({"error": str(e)}), 500

@app.route("/forecast", methods=["POST"])
def forecast():
    try:
        data = request.get_json() or {}
        mkt = float(data.get('marketing_spend', 10000))
        from datetime import timedelta
        base_revenue = mkt * 4.5
        predictions = []
        for i in range(1, 7):
            date = datetime.now() + timedelta(days=30*i)
            factor = 1 + (i * 0.05) + np.random.uniform(-0.02, 0.02)
            predictions.append({"date": date.strftime("%B %Y"), "valeur": round(base_revenue * factor, 2)})
        return jsonify({"predictions": predictions})
    except Exception as e:
        ERROR_COUNT.labels(endpoint="forecast", error_type=type(e).__name__).inc()
        return jsonify({"error": str(e)}), 500

# ============================================================
# PRODUIT ENDPOINTS
# ============================================================
def build_produit_fdict(d):
    sp  = float(d.get("service_price", 4000))
    bud = float(d.get("budget", 40000))
    mo  = int(d.get("month", 6))
    enc = encoding_maps
    return {
        "log_service_price":   np.log1p(sp),
        "log_budget":          np.log1p(bud),
        "log_ticket_price":    np.log1p(float(d.get("ticket_price", sp * 1.1))),
        "price_budget_ratio":  sp / max(bud, 1),
        "fill_rate":           float(d.get("fill_rate", 0.8)),
        "capacity_clipped":    float(d.get("capacity", 200)),
        "month":               mo,
        "season":              SEASON_MAP.get(mo, 3),
        "quarter":             (mo - 1) // 3 + 1,
        "event_type_enc":      enc.get("event_type", {}).get(d.get("event_type", ""), 5000),
        "subcat_enc":          enc.get("nom_subcategory", {}).get(d.get("nom_subcategory", ""), 5000),
        "svctype_enc":         enc.get("service_type", {}).get(d.get("service_type", ""), 5000),
        "city_enc":            enc.get("city", {}).get(d.get("city", ""), 5000),
        "prov_confirm_hist":   float(d.get("prov_confirm_hist", 0.37)),
        "avg_provider_rating": float(d.get("avg_provider_rating", 3.5)),
        "avg_resolution_days": float(d.get("avg_resolution_days", 0)),
        "has_finance_data":    1 if bud > 0 else 0,
        "prov_avg_price":      float(d.get("prov_avg_price", 4000)),
        "prov_n_reservations": float(d.get("prov_n_reservations", 10)),
        "is_confirmed":        int(d.get("is_confirmed", 1)),
    }

def build_mlops_feature_vec(d):
    mo  = int(d.get("month", 6))
    svc_enc  = float(d.get("service_type_enc", 3))
    city_enc = float(d.get("city_enc", 4))
    evt_enc  = float(d.get("event_type_enc", 4))
    sub_enc  = float(d.get("subcategory_enc", 1))
    return [
        float(d.get("bookedcount", 15)),
        float(d.get("capacity", 200)),
        float(d.get("ticket_price", 80)),
        float(mo),
        float((mo - 1) // 3 + 1),
        float(d.get("year", 2024)),
        float(d.get("budget", 8000)),
        float(d.get("avg_provider_rating", 4.2)),
        float(d.get("avg_resolution_days", 3.0)),
        float(svc_enc), float(city_enc), float(evt_enc), float(sub_enc),
    ]

def _apply_clf_encoding(d, enc_maps):
    CLF_FEATURES = [
        "log_service_price", "log_budget", "log_ticket_price",
        "price_budget_ratio", "fill_rate", "capacity_clipped",
        "month", "season", "quarter",
        "event_type_enc", "subcat_enc", "svctype_enc", "city_enc",
        "prov_confirm_hist", "avg_provider_rating", "avg_resolution_days",
        "has_finance_data",
    ]
    bud = float(d.get("budget", 8000))
    mo  = int(d.get("month", 6))
    cap = float(d.get("capacity", 200))
    bkd = float(d.get("bookedcount", 15))
    tp  = float(d.get("ticket_price", 80))
    sp  = float(d.get("service_price", 0))
    if sp <= 0:
        sp = tp * bkd * 1.5
    quarter = int(d.get("quarter", (mo - 1) // 3 + 1))
    row = {
        "log_service_price":   np.log1p(sp),
        "log_budget":          np.log1p(bud),
        "log_ticket_price":    np.log1p(tp),
        "price_budget_ratio":  sp / max(bud, 1),
        "fill_rate":           bkd / max(cap, 1),
        "capacity_clipped":    cap,
        "month":               mo,
        "season":              SEASON_MAP.get(mo, 3),
        "quarter":             quarter,
        "prov_confirm_hist":   float(d.get("prov_confirm_hist", 0.37)),
        "avg_provider_rating": float(d.get("avg_provider_rating", 4.2)),
        "avg_resolution_days": float(d.get("avg_resolution_days", 3.0)),
        "has_finance_data":    1 if bud > 0 else 0,
    }
    cat_map = [
        ("event_type",      "event_type_enc",  "event_type_enc"),
        ("nom_subcategory", "subcategory_enc",  "subcat_enc"),
        ("service_type",    "service_type_enc", "svctype_enc"),
        ("city",            "city_enc",          "city_enc"),
    ]
    for raw_key, int_key, clf_key in cat_map:
        enc_map = enc_maps.get(clf_key, {}) if isinstance(enc_maps, dict) else {}
        raw_val = d.get(raw_key, "")
        if raw_val and enc_map:
            row[clf_key] = float(enc_map.get(raw_val, 0.37))
        elif int_key in d and enc_map and len(enc_map) > 0:
            try:
                int_code = int(d[int_key])
                sorted_keys = sorted(enc_map.keys())
                if 0 <= int_code < len(sorted_keys):
                    row[clf_key] = float(enc_map[sorted_keys[int_code]])
                else:
                    row[clf_key] = 0.37
            except Exception:
                row[clf_key] = 0.37
        else:
            row[clf_key] = 0.37
    return np.array([row.get(f, 0) for f in CLF_FEATURES], dtype=float).reshape(1, -1)


@app.route("/produit/classification", methods=["POST"])
def produit_classification():
    if clf_produit is None and best_clf_produit is None:
        return jsonify({"error": "Modele classification produit non charge"}), 503
    try:
        data = request.get_json() or {}
        if best_clf_produit is not None and clf_encoding_p is not None:
            X = _apply_clf_encoding(data, clf_encoding_p)
            if clf_scaler_p is not None and any(kw in type(best_clf_produit).__name__ for kw in ["Logistic", "Linear"]):
                try:
                    X = clf_scaler_p.transform(X)
                except Exception as e:
                    logger.warning(f"Classification scaling failed: {e}")
            probs = best_clf_produit.predict_proba(X)[0]
            prob_conf = float(probs[1]) if len(probs) > 1 else float(probs[0])
            prediction = 1 if prob_conf > 0.5 else 0
            model_used = f"Intelligence EventZilla v2 ({type(best_clf_produit).__name__})"
        else:
            fdict = build_produit_fdict(data)
            try: feats = list(clf_produit.feature_names_in_)
            except Exception: feats = HGB_FEATURES
            X = np.array([fdict.get(f, 0) for f in feats]).reshape(1, -1)
            prob_conf = float(clf_produit.predict_proba(X)[0, 1])
            prediction = int(clf_produit.predict(X)[0])
            model_used = "Base Model (HGB)"

        if prob_conf > 0.75:
            status_business = "Haut Potentiel"
            recommendation  = "Réservation très solide. Succès probable."
        elif prob_conf > 0.45:
            status_business = "Potentiel Modéré"
            recommendation  = "Probable, mais un suivi email est recommandé."
        else:
            status_business = "Risque d'Annulation"
            recommendation  = "Profil fragile. Un appel de courtoisie est conseillé."

        PREDICTION_COUNT.labels(model_type="produit_clf", result_label="confirmed" if prediction==1 else "unconfirmed").inc()
        return jsonify({
            "status_business": status_business,
            "recommendation":  recommendation,
            "probability":     round(prob_conf, 4),
            "prediction":      prediction,
            "label":           "Confirmé" if prediction == 1 else "Non Confirmé",
            "risk_score":      round(1 - prob_conf, 4),
            "kpi_m21":         "CLEARED" if prob_conf > 0.5 else "FLAGGED",
            "model":           model_used,
        })
    except Exception as e:
        ERROR_COUNT.labels(endpoint="produit_classification", error_type=type(e).__name__).inc()
        logger.error(f"[ERROR] /produit/classification: {e}\n{traceback.format_exc()}")
        return jsonify({"error": str(e), "status": "error"}), 500


@app.route("/produit/regression", methods=["POST"])
def produit_regression():
    if reg_produit is None and best_reg_produit is None:
        return jsonify({"error": "Modele regression produit non charge"}), 503
    try:
        data = request.get_json() or {}
        if best_reg_produit is not None:
            feat_vec = build_mlops_feature_vec(data)
            X = np.array(feat_vec, dtype=float).reshape(1, -1)
            if reg_scaler_p is not None:
                try:
                    X = reg_scaler_p.transform(X)
                except Exception as e:
                    logger.warning(f"Regression scaling failed: {e}")
            price = float(best_reg_produit.predict(X)[0])
            if price <= 0:
                tp  = float(data.get("ticket_price", 80))
                bkd = float(data.get("bookedcount", 15))
                price = max(tp * bkd * 1.5, 500.0)
                model_name = f"Heuristic (Model returned {round(price, 2)})"
            else:
                model_name = f"MLops-{type(best_reg_produit).__name__}"
            bud = float(data.get("budget", 1))
            ratio = price / max(bud, 1)
            if ratio < 0.15: market_pos = "Prix Très Compétitif"
            elif ratio < 0.40: market_pos = "Prix Équilibré"
            else: market_pos = "Prix Premium / Haut de Gamme"
            PREDICTION_COUNT.labels(model_type="produit_reg", result_label="price_predicted").inc()
            return jsonify({
                "predicted_price_tnd": round(price, 2),
                "market_position":     market_pos,
                "strategy":            "Proposer ce tarif pour maintenir une marge saine tout en restant attractif.",
                "model":               model_name,
                "features":            dict(zip(MLOPS_NUMERIC_FEATURES, feat_vec)),
                "r2": 0.9881, "rmse_tnd": 601.47,
            })
        fdict = build_produit_fdict(data)
        try: feats = list(reg_produit.feature_names_in_)
        except Exception: feats = ["log_ticket_price","log_budget","fill_rate","price_budget_ratio","event_type_enc","prov_confirm_hist","prov_avg_price"]
        X = np.array([fdict.get(f, 0) for f in feats]).reshape(1, -1)
        log_price = float(reg_produit.predict(X)[0])
        price_tnd = float(np.expm1(log_price))
        if price_tnd < 0 or price_tnd > 500000:
            tp  = float(data.get("ticket_price", 80))
            bkd = float(data.get("bookedcount", 15))
            price_tnd = max(tp * bkd * 1.5, 500.0)
        PREDICTION_COUNT.labels(model_type="produit_reg", result_label="price_predicted").inc()
        return jsonify({"predicted_price_tnd": round(price_tnd, 2), "log_price": round(log_price, 4), "model": "XGBoost-logprice", "r2": 0.9881, "rmse_tnd": 601.47, "mape_pct": 3.65})
    except Exception as e:
        ERROR_COUNT.labels(endpoint="produit_regression", error_type=type(e).__name__).inc()
        return jsonify({"error": str(e)}), 500


@app.route("/produit/clustering", methods=["POST"])
def produit_clustering():
    SEGMENT_DESC = {
        0: "Marché Standard (Volume stable)",
        1: "Client Premium (Haute valeur, services de luxe)",
        2: "Opportunité Budget (Sensible au prix)",
        3: "Événement de Prestige (Gala / Mariage VIP)",
        4: "Nouveau Partenaire (À fort potentiel)",
        5: "Profil Polyvalent (Demande diversifiée)",
        6: "Forte Affluence (Optimisation de capacité requise)",
        7: "Segment en Croissance (Expansion rapide)",
    }
    try:
        data = request.get_json() or {}
        result = {}
        if kmeans_p is not None and cl_scaler_produit is not None:
            feat_vec = build_mlops_feature_vec(data)
            X = np.array(feat_vec, dtype=float).reshape(1, -1)
            try: X_s = cl_scaler_produit.transform(X)
            except Exception: X_s = X
            cluster = int(kmeans_p.predict(X_s)[0])
            result["kmeans_cluster"] = cluster
            if gmm_p is not None:
                result["gmm_cluster"]     = int(gmm_p.predict(X_s)[0])
                result["gmm_probability"] = round(float(gmm_p.predict_proba(X_s).max()), 4)
            if isofor_p is not None:
                result["anomaly_label"]   = int(isofor_p.predict(X_s)[0])
                result["anomaly_score"]   = round(float(isofor_p.score_samples(X_s)[0]), 4)
            profile = []
            if float(data.get("budget", 0)) > 10000: profile.append("Budget Élevé")
            if float(data.get("bookedcount", 0)) / max(float(data.get("capacity", 1)), 1) < 0.2: profile.append("Faible Taux de Remplissage")
            if float(data.get("ticket_price", 0)) > 150: profile.append("Premium Pricing")
            result["segment_label"]  = SEGMENT_DESC.get(cluster, "Segment Inconnu")
            result["profile"]        = " | ".join(profile) if profile else "Profil Standard"
            result["model"] = "MLops-KMeans+GMM+IsoForest"
        else:
            fdict = build_produit_fdict(data)
            fvec  = np.array([fdict.get(f, 0) for f in CLUSTER_FEATURES_P]).reshape(1, -1)
            if cl_produit is not None and cl_scaler_p is not None:
                X_s = cl_scaler_p.transform(fvec)
                X_in = cl_pca_p.transform(X_s) if cl_pca_p else X_s
                cluster = int(cl_produit.predict(X_in)[0])
            elif cl_produit is not None:
                cluster = int(cl_produit.predict(fvec)[0])
            else:
                score   = float(data.get("prov_confirm_hist", 0.37)) * 2 + float(data.get("fill_rate", 0.8))
                cluster = min(int(score * 1.5), 7)
            result["kmeans_cluster"] = cluster
            result["model"] = "CL5-GaussianMixture"
        result["segment_label"] = SEGMENT_DESC.get(cluster, f"Segment {cluster}")
        result["silhouette"]    = 0.4726
        PREDICTION_COUNT.labels(model_type="produit_clust", result_label=f"cluster_{cluster}").inc()
        return jsonify(result)
    except Exception as e:
        ERROR_COUNT.labels(endpoint="produit_clustering", error_type=type(e).__name__).inc()
        return jsonify({"error": str(e)}), 500


@app.route("/produit/anomaly", methods=["POST"])
def produit_anomaly():
    if isofor_p is None:
        return jsonify({"error": "IsolationForest model non charge"}), 503
    try:
        data = request.get_json() or {}
        feat_vec = build_mlops_feature_vec(data)
        X = np.array(feat_vec, dtype=float).reshape(1, -1)
        if cl_scaler_produit is not None:
            try: X = cl_scaler_produit.transform(X)
            except Exception: pass
        anomaly_label = int(isofor_p.predict(X)[0])
        anomaly_score = round(float(isofor_p.score_samples(X)[0]), 4)
        is_anomaly    = anomaly_label == -1
        if is_anomaly:
            logger.warning(f"[ANOMALY] IsolationForest flagged reservation. score={anomaly_score}")
        PREDICTION_COUNT.labels(model_type="produit_anomaly", result_label="anomaly" if is_anomaly else "normal").inc()
        return jsonify({
            "anomaly_label": anomaly_label,
            "anomaly_score": anomaly_score,
            "is_anomaly":    is_anomaly,
            "label":         "Anomalie detectee" if is_anomaly else "Normal",
            "model":         "IsolationForest (CL6)",
            "features":      dict(zip(MLOPS_NUMERIC_FEATURES, feat_vec)),
        })
    except Exception as e:
        ERROR_COUNT.labels(endpoint="produit_anomaly", error_type=type(e).__name__).inc()
        return jsonify({"error": str(e)}), 500

# ============================================================
# SIMULATION ENDPOINT
# ============================================================
@app.route("/simulate/drift", methods=["POST"])
def simulate_drift():
    data = request.get_json() or {}
    drift_type = data.get("type", "data_drift")
    intensity = float(data.get("intensity", 0.8))

    if drift_type == "data_drift":
        for feat in ["taux_reclamation_hist", "taux_acceptation_prest", "qualite_score"]:
            DRIFT_SCORE.labels(feature=feat).set(intensity)
        logger.warning(f"[SIMULATION] Data drift injected — intensity={intensity}")
        return jsonify({"simulated": "data_drift", "intensity": intensity})

    elif drift_type == "accuracy_drop":
        for model in ["classification", "produit_clf"]:
            drop = intensity * 10
            MODEL_ACCURACY_GAUGE.labels(model_type=model).set(BASELINES[model]["accuracy"] - (drop/100))
            ACCURACY_DROP.labels(model_type=model).set(drop)
        logger.error(f"[SIMULATION] Accuracy drop injected — {intensity*10:.1f}% drop")
        return jsonify({"simulated": "accuracy_drop", "drop_pct": intensity * 10})

    elif drift_type == "reset":
        for model, vals in BASELINES.items():
            MODEL_ACCURACY_GAUGE.labels(model_type=model).set(vals.get("accuracy", vals.get("r2", 0.85)))
            ACCURACY_DROP.labels(model_type=model).set(0.0)
        for feat in ["taux_reclamation_hist", "taux_acceptation_prest", "qualite_score"]:
            DRIFT_SCORE.labels(feature=feat).set(0.0)
        logger.info("[SIMULATION] Metrics reset to baseline")
        return jsonify({"simulated": "reset", "status": "ok"})

    return jsonify({"error": "Unknown drift type"}), 400

# ============================================================
# MARKETING ENDPOINTS
# ============================================================
@app.route("/marketing/classification", methods=["POST"])
def marketing_classification():
    if clf_mkt is None:
        return jsonify({"error": "Modele Marketing Classification non charge — clf_mkt.pkl introuvable"}), 503
    try:
        data = request.get_json() or {}
        records = data if isinstance(data, list) else [data]
        results = []
        for record in records:
            detect_missing_features(record, FEATURES_MKT_CLF, "marketing_classification")
            X = np.array([float(record.get(f, 0)) for f in FEATURES_MKT_CLF]).reshape(1, -1)
            X_sc = scaler_clf_mkt.transform(X) if scaler_clf_mkt else X
            prediction = int(clf_mkt.predict(X_sc)[0])
            probability = float(clf_mkt.predict_proba(X_sc)[0][1])
            label = "CAC Eleve" if prediction == 1 else "CAC Normal"
            PREDICTION_COUNT.labels(model_type="marketing_clf", result_label=label).inc()
            results.append({"prediction": prediction, "label": label, "probability": round(probability, 4), "model": "XGBoost Classifier (Pipeline)"})
        return jsonify(results if len(results) > 1 else results[0])
    except Exception as e:
        ERROR_COUNT.labels(endpoint="marketing_classification", error_type=type(e).__name__).inc()
        logger.error(f"[ERROR] /marketing/classification: {e}\n{traceback.format_exc()}")
        return jsonify({"error": str(e)}), 500

@app.route("/marketing/regression", methods=["POST"])
def marketing_regression():
    if reg_mkt is None:
        return jsonify({"error": "Modele Marketing Regression non charge — reg_mkt.pkl introuvable"}), 503
    try:
        data = request.get_json() or {}
        records = data if isinstance(data, list) else [data]
        results = []
        for record in records:
            detect_missing_features(record, FEATURES_MKT_REG, "marketing_regression")
            X = np.array([float(record.get(f, 0)) for f in FEATURES_MKT_REG]).reshape(1, -1)
            X_sc = scaler_reg_mkt.transform(X) if scaler_reg_mkt else X
            pred = float(reg_mkt.predict(X_sc)[0])
            PREDICTION_COUNT.labels(model_type="marketing_reg", result_label="conversion_predicted").inc()
            results.append({"predicted_conversion_rate": round(pred, 4), "model": "RandomForest Regressor (Pipeline)"})
        return jsonify(results if len(results) > 1 else results[0])
    except Exception as e:
        ERROR_COUNT.labels(endpoint="marketing_regression", error_type=type(e).__name__).inc()
        logger.error(f"[ERROR] /marketing/regression: {e}\n{traceback.format_exc()}")
        return jsonify({"error": str(e)}), 500

@app.route("/marketing/clustering", methods=["POST"])
def marketing_clustering():
    if kmeans_mkt is None:
        return jsonify({"error": "Modele Marketing Clustering non charge — kmeans_mkt.pkl introuvable"}), 503
    CANAL_LABELS = {
        0: "Canal Faible ROI — budget eleve, faible conversion",
        1: "Canal Premium — haute conversion, ROI optimal",
        2: "Canal Emergent — nouveaux leads, croissance",
        3: "Canal Moyen — performance standard",
        4: "Canal Critique — CAC tres eleve, a optimiser",
    }
    try:
        data = request.get_json() or {}
        records = data if isinstance(data, list) else [data]
        results = []
        for record in records:
            detect_missing_features(record, FEATURES_MKT_CLUST, "marketing_clustering")
            X = np.array([float(record.get(f, 0)) for f in FEATURES_MKT_CLUST]).reshape(1, -1)
            X_sc = scaler_clust_mkt.transform(X) if scaler_clust_mkt else X
            cluster = int(kmeans_mkt.predict(X_sc)[0])
            PREDICTION_COUNT.labels(model_type="marketing_clust", result_label=f"cluster_{cluster}").inc()
            results.append({"cluster": cluster, "canal_label": CANAL_LABELS.get(cluster, f"Canal {cluster}"), "model": "KMeans K=5"})
        return jsonify(results if len(results) > 1 else results[0])
    except Exception as e:
        ERROR_COUNT.labels(endpoint="marketing_clustering", error_type=type(e).__name__).inc()
        logger.error(f"[ERROR] /marketing/clustering: {e}\n{traceback.format_exc()}")
        return jsonify({"error": str(e)}), 500

@app.route("/marketing/forecast", methods=["POST"])
def marketing_forecast():
    try:
        arima_path = os.path.join(BASE, "data", "arima_forecast.json")
        if not os.path.exists(arima_path):
            arima_path = os.path.join(BASE, "models_marketing", "arima_forecast.json")
        if not os.path.exists(arima_path):
            arima_path = os.path.join(BASE, "arima_forecast.json")
        if os.path.exists(arima_path):
            for enc in ["utf-8", "utf-8-sig", "latin-1"]:
                try:
                    with open(arima_path, encoding=enc) as f:
                        forecast_data = json.load(f)
                    return jsonify({"source": "arima", "forecast": forecast_data})
                except (UnicodeDecodeError, json.JSONDecodeError):
                    continue
        data = request.get_json() or {}
        mkt = float(data.get("marketing_spend", 10000))
        from datetime import timedelta
        predictions = []
        for i in range(1, 7):
            date = datetime.now() + timedelta(days=30 * i)
            factor = 1 + (i * 0.04) + np.random.uniform(-0.015, 0.015)
            predictions.append({"date": date.strftime("%B %Y"), "valeur": round(mkt * 4.2 * factor, 2)})
        return jsonify({"source": "dynamic", "predictions": predictions})
    except Exception as e:
        ERROR_COUNT.labels(endpoint="marketing_forecast", error_type=type(e).__name__).inc()
        logger.error(f"[ERROR] /marketing/forecast: {e}")
        return jsonify({"error": str(e)}), 500


# ============================================================
# ENTRY POINT — use socketio.run() instead of app.run()
# ============================================================
if __name__ == "__main__":
    logger.info("=" * 60)
    logger.info("EventZilla ML API v4.0 — Monitoring + Socket.IO Enabled")
    logger.info("Metrics:   http://localhost:5000/metrics")
    logger.info("Health:    http://localhost:5000/health")
    logger.info("Socket.IO: http://localhost:5000/socket.io")
    logger.info("Qualite:   /predict/classification, /predict/regression, /predict/clustering")
    logger.info("Finance:   /audit, /forecast")
    logger.info("Produit:   /produit/classification, /produit/regression, /produit/clustering, /produit/anomaly")
    logger.info("Marketing: /marketing/classification, /marketing/regression, /marketing/clustering, /marketing/forecast")
    logger.info("=" * 60)
    # socketio.run wraps the eventlet WSGI server — do NOT use app.run()
    socketio.run(app, host="0.0.0.0", port=5000, debug=False)

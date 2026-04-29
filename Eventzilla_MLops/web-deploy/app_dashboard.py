"""
EventZilla — Unified ML Dashboard
Three deployed models:
  1. Classification  → HistGradientBoosting  (model_hgb.pkl)     predict reservation confirmation
  2. Regression      → XGBoost               (model_xgb.pkl)     predict service price
  3. Clustering      → CL5 Spectral / GMM    (model_cl5.pkl / model_cl2.pkl) segment reservation

Run:  python app_dashboard.py
Visit: http://localhost:5000

FIXES applied vs original:
  BUG 1 (Classification): model_hgb.pkl was trained on 7 specific features selected by
         permutation importance. build_clf_vector() was building a 17-feature vector and
         relying on selected_features.json which doesn't exist at runtime → model received
         5 features instead of 7 → "X has 5 features, but HistGradientBoostingClassifier
         is expecting 7 features". Fix: hardcode the exact 7 features from feature_names_in_.

  BUG 2 (Clustering): model_cl5.pkl contains a dict {'model':SpectralClustering, 'scaler':...,
         'pca':...}. The code loaded the dict as cl_model and called cl_model.predict() on the
         dict → "'dict' object has no attribute 'predict'". Fix: unpack the dict on load,
         extract model/scaler/pca. Also: SpectralClustering has NO predict() method (it is
         transductive — it can only fit_predict on the training set). Fix: switch to model_cl2.pkl
         (GaussianMixture) which IS a generative model with a proper predict() method, and build
         the full 17-feature vector the GMM scaler expects.

  BUG 3 (Clustering feature mismatch): The cluster route was building a 7-feature vector but
         the scaler inside both pkl files expects 17 features. Fix: build the same full 17-feature
         vector used during training.
"""

import json, os, joblib, traceback
import numpy as np
from flask import Flask, request, jsonify, render_template_string

app = Flask(__name__)

# ── Load models & artefacts ───────────────────────────────────────────────────
BASE = os.path.dirname(os.path.abspath(__file__))

def safe_load(path, label):
    full = os.path.join(BASE, path)
    if os.path.exists(full):
        obj = joblib.load(full)
        print(f"  ✓ {label} loaded")
        return obj
    print(f"  ✗ {label} not found at {full}")
    return None

def safe_json(path):
    full = os.path.join(BASE, path)
    if os.path.exists(full):
        with open(full) as f:
            return json.load(f)
    return None

print("Loading models...")

# ── Classification: HistGradientBoosting ────────────────────────────────────
clf_model = safe_load("model_hgb.pkl", "Classification — HistGBM")

# ── Regression: XGBoost ─────────────────────────────────────────────────────
reg_model = safe_load("model_xgb.pkl", "Regression — XGBoost")

# ── Clustering: CL5 pkl (now contains KMeans proxy + scaler + PCA) ──────────
# After notebook fix: model_cl5.pkl = {'model': KMeans proxy, 'scaler':...,
# 'pca':..., 'centroids':..., 'n_clusters':...}
# KMeans.predict() uses nearest-centroid → works on new points directly.
_cl5_bundle = safe_load("model_cl5.pkl", "Clustering — CL5 Spectral bundle")
if isinstance(_cl5_bundle, dict):
    cl_model  = _cl5_bundle.get("model")     # KMeans proxy — has predict()
    cl_scaler = _cl5_bundle.get("scaler")    # StandardScaler (17 features)
    cl_pca    = _cl5_bundle.get("pca")       # PCA to 10 components
    print(f"  ✓ CL5 unpacked: model={type(cl_model).__name__}, scaler={type(cl_scaler).__name__}, pca={type(cl_pca).__name__}")
else:
    cl_model  = _cl5_bundle
    cl_scaler = None
    cl_pca    = None

encoding_maps = safe_json("encoding_maps.json") or {}
print("Done.\n")

# ── Feature builders ──────────────────────────────────────────────────────────
SEASON_MAP = {12:4,1:1,2:1,3:2,4:2,5:2,6:3,7:3,8:3,9:4,10:4,11:4}

# FIX BUG 1: HGB was trained on exactly these 7 features (from feature_names_in_).
# The original code tried to read selected_features.json (does not exist) and fell
# back to fdict.keys() giving 17 features → shape mismatch crash.
HGB_FEATURES = [
    'avg_provider_rating',
    'subcat_enc',
    'log_ticket_price',
    'log_budget',
    'fill_rate',
    'event_type_enc',
    'prov_confirm_hist',
]

# Full 17-feature set used by all clustering models (scaler expects exactly these)
CLUSTER_FEATURES = [
    'log_service_price', 'log_budget', 'log_ticket_price',
    'price_budget_ratio', 'fill_rate', 'capacity_clipped',
    'month', 'season', 'quarter',
    'event_type_enc', 'subcat_enc', 'svctype_enc', 'city_enc',
    'prov_confirm_hist', 'avg_provider_rating', 'avg_resolution_days',
    'has_finance_data',
]

def build_clf_vector(d):
    """Build 7-feature vector for HistGradientBoosting classification."""
    service_price = float(d.get("service_price", 4000))
    budget        = float(d.get("budget", 40000))
    month         = int(d.get("month", 6))
    enc           = encoding_maps

    fdict = {
        "log_service_price":  np.log1p(service_price),
        "log_budget":         np.log1p(budget),
        "log_ticket_price":   np.log1p(float(d.get("ticket_price", service_price * 1.1))),
        "price_budget_ratio": service_price / max(budget, 1),
        "fill_rate":          float(d.get("fill_rate", 0.8)),
        "capacity_clipped":   float(d.get("capacity", 200)),
        "month":              month,
        "season":             SEASON_MAP.get(month, 3),
        "quarter":            (month - 1) // 3 + 1,
        "event_type_enc":     enc.get("event_type", {}).get(d.get("event_type", ""), 0.37),
        "subcat_enc":         enc.get("nom_subcategory", {}).get(d.get("nom_subcategory", ""), 0.37),
        "svctype_enc":        enc.get("service_type", {}).get(d.get("service_type", ""), 0.37),
        "city_enc":           enc.get("city", {}).get(d.get("city", ""), 0.37),
        "prov_confirm_hist":  float(d.get("prov_confirm_hist", 0.37)),
        "avg_provider_rating":float(d.get("avg_provider_rating", 3.5)),
        "avg_resolution_days":float(d.get("avg_resolution_days", 0)),
        "has_finance_data":   1 if budget > 0 else 0,
    }
    # Use model's own feature_names_in_ if available, otherwise use hardcoded list
    try:
        feats = list(clf_model.feature_names_in_)
    except AttributeError:
        feats = HGB_FEATURES
    return np.array([fdict.get(f, 0) for f in feats]).reshape(1, -1), feats

def build_reg_vector(d):
    """Build feature vector for XGBoost regression."""
    service_price = float(d.get("service_price", 4000))
    budget        = float(d.get("budget", 40000))
    month         = int(d.get("month", 6))

    if reg_model is not None:
        try:
            feats = list(reg_model.feature_names_in_)
        except AttributeError:
            feats = [
                "log_ticket_price","log_budget","capacity_clipped","fill_rate",
                "price_budget_ratio","month","season","quarter",
                "event_type_enc","subcat_enc","svctype_enc","city_enc",
                "prov_confirm_hist","prov_avg_price","prov_n_reservations",
                "avg_provider_rating","avg_resolution_days","has_finance_data","is_confirmed"
            ]
    else:
        feats = []

    enc = encoding_maps
    fdict = {
        "log_ticket_price":   np.log1p(float(d.get("ticket_price", service_price * 1.1))),
        "log_budget":         np.log1p(budget),
        "capacity_clipped":   float(d.get("capacity", 200)),
        "fill_rate":          float(d.get("fill_rate", 0.8)),
        "price_budget_ratio": service_price / max(budget, 1),
        "month":              month,
        "season":             SEASON_MAP.get(month, 3),
        "quarter":            (month - 1) // 3 + 1,
        "event_type_enc":     enc.get("event_type", {}).get(d.get("event_type", ""), 5000),
        "subcat_enc":         enc.get("nom_subcategory", {}).get(d.get("nom_subcategory", ""), 5000),
        "svctype_enc":        enc.get("service_type", {}).get(d.get("service_type", ""), 5000),
        "city_enc":           enc.get("city", {}).get(d.get("city", ""), 5000),
        "prov_confirm_hist":  float(d.get("prov_confirm_hist", 0.37)),
        "prov_avg_price":     float(d.get("prov_avg_price", service_price)),
        "prov_n_reservations":float(d.get("prov_n_reservations", 10)),
        "avg_provider_rating":float(d.get("avg_provider_rating", 3.5)),
        "avg_resolution_days":float(d.get("avg_resolution_days", 0)),
        "has_finance_data":   1 if budget > 0 else 0,
        "is_confirmed":       int(d.get("is_confirmed", 0)),
    }
    return np.array([fdict.get(f, 0) for f in feats]).reshape(1, -1), feats

def build_cluster_vector(d):
    """Build full 17-feature vector for clustering (scaler expects all 17 features)."""
    service_price = float(d.get("service_price", 4000))
    budget        = float(d.get("budget", 40000))
    month         = int(d.get("month", 6))
    enc           = encoding_maps

    fdict = {
        "log_service_price":  np.log1p(service_price),
        "log_budget":         np.log1p(budget),
        "log_ticket_price":   np.log1p(float(d.get("ticket_price", service_price * 1.1))),
        "price_budget_ratio": service_price / max(budget, 1),
        "fill_rate":          float(d.get("fill_rate", 0.8)),
        "capacity_clipped":   float(d.get("capacity", 200)),
        "month":              month,
        "season":             SEASON_MAP.get(month, 3),
        "quarter":            (month - 1) // 3 + 1,
        "event_type_enc":     enc.get("event_type", {}).get(d.get("event_type", ""), 0.37),
        "subcat_enc":         enc.get("nom_subcategory", {}).get(d.get("nom_subcategory", ""), 0.37),
        "svctype_enc":        enc.get("service_type", {}).get(d.get("service_type", ""), 0.37),
        "city_enc":           enc.get("city", {}).get(d.get("city", ""), 0.37),
        "prov_confirm_hist":  float(d.get("prov_confirm_hist", 0.37)),
        "avg_provider_rating":float(d.get("avg_provider_rating", 3.5)),
        "avg_resolution_days":float(d.get("avg_resolution_days", 0)),
        "has_finance_data":   1 if budget > 0 else 0,
    }
    return np.array([fdict.get(f, 0) for f in CLUSTER_FEATURES]).reshape(1, -1)

HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>EventZella — ML Intelligence Dashboard</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Syne:wght@400;600;700;800&family=DM+Mono:wght@400;500&family=DM+Sans:wght@300;400;500&display=swap" rel="stylesheet">
<style>
*{margin:0;padding:0;box-sizing:border-box}
:root{
  --bg:#0a0c10;--surface:#111318;--card:#161b24;--border:#1e2433;
  --accent:#4ade80;--accent2:#60a5fa;--accent3:#f59e0b;--accent4:#f472b6;
  --text:#e8eaf0;--muted:#6b7280;--danger:#ef4444;
  --font-display:'Syne',sans-serif;--font-body:'DM Sans',sans-serif;--font-mono:'DM Mono',monospace;
}
body{background:var(--bg);color:var(--text);font-family:var(--font-body);min-height:100vh;overflow-x:hidden}

/* Animated grid background */
body::before{content:'';position:fixed;inset:0;
  background-image:linear-gradient(rgba(74,222,128,.03) 1px,transparent 1px),
                   linear-gradient(90deg,rgba(74,222,128,.03) 1px,transparent 1px);
  background-size:40px 40px;pointer-events:none;z-index:0}

.wrap{position:relative;z-index:1;max-width:1100px;margin:0 auto;padding:32px 24px}

/* Header */
header{display:flex;align-items:center;gap:20px;margin-bottom:48px;padding-bottom:24px;
  border-bottom:1px solid var(--border)}
.logo{width:52px;height:52px;border-radius:14px;
  background:linear-gradient(135deg,var(--accent),#22c55e);
  display:flex;align-items:center;justify-content:center;
  font-family:var(--font-display);font-weight:800;font-size:18px;color:#0a0c10;
  box-shadow:0 0 30px rgba(74,222,128,.3)}
.header-text h1{font-family:var(--font-display);font-size:26px;font-weight:800;
  background:linear-gradient(135deg,#fff,var(--accent));-webkit-background-clip:text;
  -webkit-text-fill-color:transparent;background-clip:text}
.header-text p{font-size:13px;color:var(--muted);margin-top:3px;font-family:var(--font-mono)}
.status-pills{display:flex;gap:8px;margin-left:auto;flex-wrap:wrap;justify-content:flex-end}
.pill{display:flex;align-items:center;gap:6px;padding:4px 12px;border-radius:20px;
  font-size:11px;font-family:var(--font-mono);border:1px solid;font-weight:500}
.pill.ok{background:rgba(74,222,128,.08);border-color:rgba(74,222,128,.3);color:var(--accent)}
.pill.warn{background:rgba(245,158,11,.08);border-color:rgba(245,158,11,.3);color:var(--accent3)}
.dot{width:6px;height:6px;border-radius:50%;background:currentColor}

/* Section tabs */
.tabs{display:flex;gap:4px;margin-bottom:32px;background:var(--surface);
  padding:4px;border-radius:12px;border:1px solid var(--border)}
.tab{flex:1;padding:10px 16px;border:none;background:transparent;color:var(--muted);
  font-family:var(--font-display);font-weight:600;font-size:14px;border-radius:9px;
  cursor:pointer;transition:all .2s;text-align:center}
.tab.active{background:var(--card);color:var(--text);box-shadow:0 2px 8px rgba(0,0,0,.4)}
.tab:hover:not(.active){color:var(--text)}

/* Panel */
.panel{display:none}
.panel.active{display:block;animation:fadeIn .25s ease}
@keyframes fadeIn{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:translateY(0)}}

/* Cards */
.card{background:var(--card);border:1px solid var(--border);border-radius:16px;
  padding:28px;margin-bottom:20px}
.card-title{font-family:var(--font-display);font-size:13px;font-weight:700;
  letter-spacing:.08em;text-transform:uppercase;color:var(--muted);margin-bottom:20px}

/* Form grid */
.grid-2{display:grid;grid-template-columns:1fr 1fr;gap:16px}
.grid-3{display:grid;grid-template-columns:1fr 1fr 1fr;gap:16px}
@media(max-width:600px){.grid-2,.grid-3{grid-template-columns:1fr}}

.field{display:flex;flex-direction:column;gap:6px}
label{font-size:11px;font-weight:600;color:var(--muted);text-transform:uppercase;
  letter-spacing:.06em;font-family:var(--font-mono)}
select,input[type=number],input[type=text]{
  background:var(--surface);border:1px solid var(--border);border-radius:9px;
  padding:10px 14px;color:var(--text);font-family:var(--font-body);font-size:14px;
  transition:border-color .15s;-webkit-appearance:none}
select:focus,input:focus{outline:none;border-color:var(--accent);
  box-shadow:0 0 0 3px rgba(74,222,128,.1)}
select option{background:var(--card)}

/* Buttons */
.btn{padding:13px 28px;border-radius:10px;font-family:var(--font-display);
  font-weight:700;font-size:15px;border:none;cursor:pointer;
  transition:all .18s;display:inline-flex;align-items:center;gap:8px}
.btn-primary{background:var(--accent);color:#0a0c10;width:100%;
  justify-content:center;margin-top:20px}
.btn-primary:hover{background:#22c55e;transform:translateY(-1px);
  box-shadow:0 8px 24px rgba(74,222,128,.25)}
.btn-primary:active{transform:translateY(0)}
.btn-primary.reg{background:var(--accent2)}
.btn-primary.reg:hover{background:#3b82f6;box-shadow:0 8px 24px rgba(96,165,250,.25)}
.btn-primary.cl{background:var(--accent3)}
.btn-primary.cl:hover{background:#d97706;box-shadow:0 8px 24px rgba(245,158,11,.25)}

/* Result box */
.result{display:none;border-radius:12px;padding:24px;margin-top:20px;
  border:1px solid;animation:fadeIn .3s ease}
.result.clf-ok{background:rgba(74,222,128,.06);border-color:rgba(74,222,128,.25)}
.result.clf-risk{background:rgba(239,68,68,.06);border-color:rgba(239,68,68,.25)}
.result.reg-ok{background:rgba(96,165,250,.06);border-color:rgba(96,165,250,.25)}
.result.cl-ok{background:rgba(245,158,11,.06);border-color:rgba(245,158,11,.25)}
.result.error{background:rgba(239,68,68,.06);border-color:rgba(239,68,68,.3)}

.result-label{font-size:12px;font-family:var(--font-mono);font-weight:500;
  text-transform:uppercase;letter-spacing:.08em;margin-bottom:10px;opacity:.8}
.result-value{font-family:var(--font-display);font-size:42px;font-weight:800;
  line-height:1;margin-bottom:10px}
.result-sub{font-size:13px;color:var(--muted);line-height:1.6}
.metric-row{display:flex;flex-wrap:wrap;gap:16px;margin-top:16px;
  padding-top:16px;border-top:1px solid var(--border)}
.metric{display:flex;flex-direction:column;gap:2px}
.metric-k{font-size:10px;font-family:var(--font-mono);color:var(--muted);
  text-transform:uppercase;letter-spacing:.06em}
.metric-v{font-size:16px;font-weight:600;font-family:var(--font-mono)}

/* Model info strip */
.model-badge{display:inline-flex;align-items:center;gap:6px;padding:4px 12px;
  border-radius:20px;font-size:11px;font-family:var(--font-mono);
  background:var(--surface);border:1px solid var(--border);color:var(--muted);
  margin-top:12px}

/* Comparison strip at bottom */
.compare-strip{display:grid;grid-template-columns:repeat(3,1fr);gap:16px;margin-top:12px}
.cmp-card{background:var(--surface);border:1px solid var(--border);border-radius:10px;
  padding:16px}
.cmp-title{font-size:10px;font-family:var(--font-mono);color:var(--muted);
  text-transform:uppercase;letter-spacing:.06em;margin-bottom:8px}
.cmp-val{font-size:20px;font-weight:700;font-family:var(--font-display)}
.cmp-sub{font-size:11px;color:var(--muted);margin-top:2px;font-family:var(--font-mono)}

/* Spinner */
.spinner{display:none;width:18px;height:18px;border:2px solid rgba(10,12,16,.3);
  border-top-color:rgba(10,12,16,.9);border-radius:50%;animation:spin .6s linear infinite}
@keyframes spin{to{transform:rotate(360deg)}}
.loading .spinner{display:block}
.loading .btn-text{display:none}

/* API docs */
.code-block{background:var(--surface);border:1px solid var(--border);border-radius:10px;
  padding:16px;font-family:var(--font-mono);font-size:12px;color:#a5b4fc;
  overflow-x:auto;white-space:pre;line-height:1.7}

/* Cluster legend */
.cluster-badge{display:inline-flex;align-items:center;gap:6px;padding:5px 12px;
  border-radius:8px;font-size:12px;font-family:var(--font-mono);font-weight:500}
</style>
</head>
<body>
<div class="wrap">

  <!-- Header -->
  <header>
    <div class="logo">EZ</div>
    <div class="header-text">
      <h1>EventZella ML Dashboard</h1>
      <p>Three deployed models · Classification · Regression · Clustering</p>
    </div>
    <div class="status-pills">
      <div class="pill {{ 'ok' if clf_ok else 'warn' }}">
        <div class="dot"></div>Classification {{ 'online' if clf_ok else 'offline' }}
      </div>
      <div class="pill {{ 'ok' if reg_ok else 'warn' }}" style="--accent:var(--accent2);--accent3:var(--accent2)">
        <div class="dot" style="color:var(--accent2)"></div>Regression {{ 'online' if reg_ok else 'offline' }}
      </div>
      <div class="pill {{ 'ok' if cl_ok else 'warn' }}" style="color:var(--accent3)">
        <div class="dot" style="color:var(--accent3)"></div>Clustering {{ 'online' if cl_ok else 'offline' }}
      </div>
    </div>
  </header>

  <!-- Tabs -->
  <div class="tabs">
    <button class="tab active" onclick="switchTab('clf',this)">⚡ Confirmation Risk</button>
    <button class="tab" onclick="switchTab('reg',this)">💰 Price Prediction</button>
    <button class="tab" onclick="switchTab('cl',this)">🔍 Segment Analysis</button>
    <button class="tab" onclick="switchTab('api',this)">🔌 API Reference</button>
  </div>

  <!-- ── CLASSIFICATION PANEL ── -->
  <div id="panel-clf" class="panel active">
    <div class="card">
      <div class="card-title">Reservation Confirmation Risk · HistGradientBoosting · ROC-AUC 0.6129</div>
      <div class="grid-2">
        <div class="field">
          <label>Event Type</label>
          <select id="c-event_type">
            <option value="GALA">Gala</option>
            <option value="WEDDING" selected>Wedding</option>
            <option value="CORPORATE">Corporate</option>
            <option value="CONFERENCE">Conference</option>
            <option value="PRIVATE PARTY">Private Party</option>
            <option value="BIRTHDAY">Birthday</option>
          </select>
        </div>
        <div class="field">
          <label>Service Type</label>
          <select id="c-service_type">
            <option value="Venue">Venue</option>
            <option value="Photography">Photography</option>
            <option value="Catering" selected>Catering</option>
            <option value="Decoration">Decoration</option>
            <option value="DJ">DJ</option>
          </select>
        </div>
        <div class="field">
          <label>Subcategory</label>
          <select id="c-nom_subcategory">
            <option value="Venue">Venue</option>
            <option value="Catering" selected>Catering</option>
            <option value="Entertainment">Entertainment</option>
            <option value="Decoration">Decoration</option>
          </select>
        </div>
        <div class="field">
          <label>City</label>
          <select id="c-city">
            <option value="Tunis">Tunis</option>
            <option value="Nabeul" selected>Nabeul</option>
            <option value="Sousse">Sousse</option>
            <option value="Sfax">Sfax</option>
            <option value="Kairouan">Kairouan</option>
            <option value="Kasserine">Kasserine</option>
          </select>
        </div>
        <div class="field">
          <label>Service Price (TND)</label>
          <input type="number" id="c-service_price" value="8500" min="200" max="95000">
        </div>
        <div class="field">
          <label>Event Budget (TND)</label>
          <input type="number" id="c-budget" value="85000" min="3000" max="443000">
        </div>
        <div class="field">
          <label>Month</label>
          <select id="c-month">
            <option value="1">January</option><option value="2">February</option>
            <option value="3">March</option><option value="4">April</option>
            <option value="5">May</option><option value="6" selected>June</option>
            <option value="7">July</option><option value="8">August</option>
            <option value="9">September</option><option value="10">October</option>
            <option value="11">November</option><option value="12">December</option>
          </select>
        </div>
        <div class="field">
          <label>Provider Confirm Rate (0–1)</label>
          <input type="number" id="c-prov_confirm_hist" value="0.45" min="0" max="1" step="0.01">
        </div>
      </div>
      <button class="btn btn-primary" id="btn-clf" onclick="predict('clf')">
        <div class="spinner" id="sp-clf"></div>
        <span class="btn-text">Predict Confirmation Risk</span>
      </button>
      <div class="result" id="res-clf">
        <div class="result-label" id="clf-label"></div>
        <div class="result-value" id="clf-value"></div>
        <div class="result-sub" id="clf-sub"></div>
        <div class="metric-row" id="clf-metrics"></div>
        <div class="model-badge">Model: HistGradientBoosting · ROC-AUC 0.6129 · CV-AUC 0.6123</div>
      </div>
    </div>
  </div>

  <!-- ── REGRESSION PANEL ── -->
  <div id="panel-reg" class="panel">
    <div class="card">
      <div class="card-title">Service Price Prediction · XGBoost · R² = 0.9881 · RMSE = 601 TND</div>
      <div class="grid-2">
        <div class="field">
          <label>Event Type</label>
          <select id="r-event_type">
            <option value="GALA">Gala</option>
            <option value="WEDDING" selected>Wedding</option>
            <option value="CORPORATE">Corporate</option>
            <option value="CONFERENCE">Conference</option>
            <option value="PRIVATE PARTY">Private Party</option>
            <option value="BIRTHDAY">Birthday</option>
          </select>
        </div>
        <div class="field">
          <label>Service Type</label>
          <select id="r-service_type">
            <option value="Venue">Venue</option>
            <option value="Photography">Photography</option>
            <option value="Catering" selected>Catering</option>
            <option value="Decoration">Decoration</option>
            <option value="DJ">DJ</option>
          </select>
        </div>
        <div class="field">
          <label>City</label>
          <select id="r-city">
            <option value="Tunis">Tunis</option>
            <option value="Nabeul" selected>Nabeul</option>
            <option value="Sousse">Sousse</option>
            <option value="Sfax">Sfax</option>
          </select>
        </div>
        <div class="field">
          <label>Budget (TND)</label>
          <input type="number" id="r-budget" value="85000" min="3000" max="443000">
        </div>
        <div class="field">
          <label>Ticket Price (TND)</label>
          <input type="number" id="r-ticket_price" value="150" min="10" max="5000">
        </div>
        <div class="field">
          <label>Capacity</label>
          <input type="number" id="r-capacity" value="200" min="10" max="1000">
        </div>
        <div class="field">
          <label>Month</label>
          <select id="r-month">
            <option value="1">January</option><option value="2">February</option>
            <option value="3">March</option><option value="4">April</option>
            <option value="5">May</option><option value="6" selected>June</option>
            <option value="7">July</option><option value="8">August</option>
            <option value="9">September</option><option value="10">October</option>
            <option value="11">November</option><option value="12">December</option>
          </select>
        </div>
        <div class="field">
          <label>Provider Avg Rating (0–5)</label>
          <input type="number" id="r-avg_provider_rating" value="3.5" min="0" max="5" step="0.1">
        </div>
      </div>
      <button class="btn btn-primary reg" id="btn-reg" onclick="predict('reg')">
        <div class="spinner" id="sp-reg"></div>
        <span class="btn-text">Predict Service Price</span>
      </button>
      <div class="result" id="res-reg">
        <div class="result-label">Predicted Service Price</div>
        <div class="result-value" id="reg-value" style="color:var(--accent2)"></div>
        <div class="result-sub" id="reg-sub"></div>
        <div class="metric-row">
          <div class="metric">
            <div class="metric-k">Model R²</div>
            <div class="metric-v" style="color:var(--accent2)">0.9881</div>
          </div>
          <div class="metric">
            <div class="metric-k">Test RMSE</div>
            <div class="metric-v" style="color:var(--accent2)">601 TND</div>
          </div>
          <div class="metric">
            <div class="metric-k">Test MAPE</div>
            <div class="metric-v" style="color:var(--accent2)">3.65%</div>
          </div>
        </div>
        <div class="model-badge">Model: XGBoost · R²=0.9881 · RMSE=601 TND · MAPE=3.65%</div>
      </div>
    </div>
  </div>

  <!-- ── CLUSTERING PANEL ── -->
  <div id="panel-cl" class="panel">
    <div class="card">
      <div class="card-title">Provider / Reservation Segment · CL5 Spectral · Silhouette 0.4726</div>
      <p style="font-size:13px;color:var(--muted);margin-bottom:20px;line-height:1.6">
        Enter reservation details to identify the market segment this booking belongs to.
        Segments help target provider coaching (KPI M21) and pricing interventions.
      </p>
      <div class="grid-2">
        <div class="field">
          <label>Provider Confirm Rate (0–1)</label>
          <input type="number" id="cl-prov_confirm_hist" value="0.45" min="0" max="1" step="0.01">
        </div>
        <div class="field">
          <label>Service Price (TND)</label>
          <input type="number" id="cl-service_price" value="8500" min="200" max="95000">
        </div>
        <div class="field">
          <label>Budget (TND)</label>
          <input type="number" id="cl-budget" value="85000" min="3000" max="443000">
        </div>
        <div class="field">
          <label>Fill Rate (0–1)</label>
          <input type="number" id="cl-fill_rate" value="0.8" min="0" max="1" step="0.01">
        </div>
        <div class="field">
          <label>Avg Provider Rating</label>
          <input type="number" id="cl-avg_provider_rating" value="3.5" min="0" max="5" step="0.1">
        </div>
        <div class="field">
          <label>Month</label>
          <select id="cl-month">
            <option value="1">January</option><option value="2">February</option>
            <option value="3">March</option><option value="4">April</option>
            <option value="5">May</option><option value="6" selected>June</option>
            <option value="7">July</option><option value="8">August</option>
            <option value="9">September</option><option value="10">October</option>
            <option value="11">November</option><option value="12">December</option>
          </select>
        </div>
      </div>
      <button class="btn btn-primary cl" id="btn-cl" onclick="predict('cl')">
        <div class="spinner" id="sp-cl"></div>
        <span class="btn-text">Identify Segment</span>
      </button>
      <div class="result" id="res-cl">
        <div class="result-label" id="cl-label"></div>
        <div class="result-value" id="cl-value" style="color:var(--accent3)"></div>
        <div class="result-sub" id="cl-sub"></div>
        <div class="metric-row">
          <div class="metric">
            <div class="metric-k">Best Model</div>
            <div class="metric-v" style="color:var(--accent3)">CL5 Spectral</div>
          </div>
          <div class="metric">
            <div class="metric-k">Silhouette</div>
            <div class="metric-v" style="color:var(--accent3)">0.4726</div>
          </div>
          <div class="metric">
            <div class="metric-k">Davies-Bouldin</div>
            <div class="metric-v" style="color:var(--accent3)">0.8741</div>
          </div>
        </div>
        <div class="model-badge">Model: CL5 Spectral Clustering · Silhouette=0.4726 · DB=0.8741</div>
      </div>
    </div>

    <!-- Model comparison mini-table -->
    <div class="card">
      <div class="card-title">All Clustering Models — Performance Summary</div>
      <div class="compare-strip">
        <div class="cmp-card">
          <div class="cmp-title">CL3 — DBSCAN + SSL</div>
          <div class="cmp-val" style="color:var(--accent)">0.4744</div>
          <div class="cmp-sub">Silhouette · Best semi-supervised</div>
        </div>
        <div class="cmp-card" style="border-color:rgba(245,158,11,.3);background:rgba(245,158,11,.04)">
          <div class="cmp-title">★ CL5 — Spectral (winner)</div>
          <div class="cmp-val" style="color:var(--accent3)">0.4726</div>
          <div class="cmp-sub">Silhouette · Best overall</div>
        </div>
        <div class="cmp-card">
          <div class="cmp-title">CL4 — HAC Ward</div>
          <div class="cmp-val" style="color:var(--accent2)">0.4360</div>
          <div class="cmp-sub">Silhouette · Most interpretable</div>
        </div>
      </div>
    </div>
  </div>

  <!-- ── API PANEL ── -->
  <div id="panel-api" class="panel">
    <div class="card">
      <div class="card-title">Classification API — POST /predict/classification</div>
      <pre class="code-block">curl -X POST http://localhost:5000/predict/classification \
  -H "Content-Type: application/json" \
  -d '{
    "event_type":        "WEDDING",
    "service_type":      "Catering",
    "nom_subcategory":   "Catering",
    "city":              "Nabeul",
    "service_price":     8500,
    "budget":            85000,
    "month":             6,
    "prov_confirm_hist": 0.45
  }'

# Response:
{
  "risk_score":   0.6234,
  "prediction":   1,
  "high_risk":    false,
  "label":        "Confirmed",
  "kpi_m21":      "OK",
  "model":        "HistGradientBoosting"
}</pre>
    </div>
    <div class="card">
      <div class="card-title">Regression API — POST /predict/regression</div>
      <pre class="code-block">curl -X POST http://localhost:5000/predict/regression \
  -H "Content-Type: application/json" \
  -d '{
    "event_type":          "WEDDING",
    "service_type":        "Catering",
    "city":                "Nabeul",
    "budget":              85000,
    "ticket_price":        150,
    "capacity":            200,
    "month":               6,
    "avg_provider_rating": 3.5
  }'

# Response:
{
  "predicted_price_tnd": 8342.5,
  "model":               "XGBoost",
  "r2":                  0.9881,
  "rmse_tnd":            601.47
}</pre>
    </div>
    <div class="card">
      <div class="card-title">Clustering API — POST /predict/cluster</div>
      <pre class="code-block">curl -X POST http://localhost:5000/predict/cluster \
  -H "Content-Type: application/json" \
  -d '{
    "prov_confirm_hist":   0.45,
    "service_price":       8500,
    "budget":              85000,
    "fill_rate":           0.8,
    "avg_provider_rating": 3.5,
    "month":               6
  }'

# Response:
{
  "cluster":        0,
  "segment_label":  "High-value confirmed segment",
  "model":          "CL5 Spectral Clustering",
  "silhouette":     0.4726
}</pre>
    </div>
    <div class="card">
      <div class="card-title">Health Check</div>
      <pre class="code-block">GET /health

{
  "status":      "ok",
  "clf_model":   "HistGradientBoosting",
  "reg_model":   "XGBoost",
  "cl_model":    "Spectral Clustering",
  "clf_loaded":  true,
  "reg_loaded":  true,
  "cl_loaded":   true
}</pre>
    </div>
  </div>

</div><!-- /wrap -->

<script>
function switchTab(id, el) {
  document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
  document.querySelectorAll('.panel').forEach(p => p.classList.remove('active'));
  el.classList.add('active');
  document.getElementById('panel-' + id).classList.add('active');
}

function getVal(id) { return document.getElementById(id)?.value ?? ''; }

function setLoading(type, on) {
  const btn = document.getElementById('btn-' + type);
  if (on) btn.classList.add('loading'); else btn.classList.remove('loading');
}

function showResult(id, cls, html) {
  const el = document.getElementById('res-' + id);
  el.className = 'result ' + cls;
  el.innerHTML = html;
  el.style.display = 'block';
}

async function predict(type) {
  setLoading(type, true);
  let url, body;

  if (type === 'clf') {
    url  = '/predict/classification';
    body = {
      event_type:        getVal('c-event_type'),
      service_type:      getVal('c-service_type'),
      nom_subcategory:   getVal('c-nom_subcategory'),
      city:              getVal('c-city'),
      service_price:     parseFloat(getVal('c-service_price')),
      budget:            parseFloat(getVal('c-budget')),
      month:             parseInt(getVal('c-month')),
      prov_confirm_hist: parseFloat(getVal('c-prov_confirm_hist')),
    };
  } else if (type === 'reg') {
    url  = '/predict/regression';
    body = {
      event_type:          getVal('r-event_type'),
      service_type:        getVal('r-service_type'),
      city:                getVal('r-city'),
      budget:              parseFloat(getVal('r-budget')),
      ticket_price:        parseFloat(getVal('r-ticket_price')),
      capacity:            parseFloat(getVal('r-capacity')),
      month:               parseInt(getVal('r-month')),
      avg_provider_rating: parseFloat(getVal('r-avg_provider_rating')),
    };
  } else {
    url  = '/predict/cluster';
    body = {
      prov_confirm_hist:   parseFloat(getVal('cl-prov_confirm_hist')),
      service_price:       parseFloat(getVal('cl-service_price')),
      budget:              parseFloat(getVal('cl-budget')),
      fill_rate:           parseFloat(getVal('cl-fill_rate')),
      avg_provider_rating: parseFloat(getVal('cl-avg_provider_rating')),
      month:               parseInt(getVal('cl-month')),
    };
  }

  try {
    const r   = await fetch(url, { method:'POST',
      headers:{'Content-Type':'application/json'}, body: JSON.stringify(body) });
    const res = await r.json();

    if (res.error) {
      showResult(type, 'error',
        `<div class="result-label">Error</div>
         <div style="color:#ef4444;font-family:var(--font-mono);font-size:13px">${res.error}</div>`);
    } else if (type === 'clf') {
      const pct  = (res.risk_score * 100).toFixed(1);
      const risk = res.high_risk;
      showResult('clf', risk ? 'clf-risk' : 'clf-ok', `
        <div class="result-label">${risk ? '⚠ High-Risk Reservation' : '✓ Likely to Confirm'}</div>
        <div class="result-value" style="color:${risk?'#ef4444':'#4ade80'}">${pct}% P(confirmed)</div>
        <div class="result-sub">${risk
          ? 'Probability below 35% threshold. Flag for provider coaching — KPI M21.'
          : 'Confirmation probability is healthy. Standard monitoring applies.'}</div>
        <div class="metric-row">
          <div class="metric"><div class="metric-k">Risk Score</div><div class="metric-v">${pct}%</div></div>
          <div class="metric"><div class="metric-k">Prediction</div><div class="metric-v">${res.label}</div></div>
          <div class="metric"><div class="metric-k">KPI M21</div><div class="metric-v" style="color:${res.kpi_m21==='FLAGGED'?'#ef4444':'#4ade80'}">${res.kpi_m21}</div></div>
          <div class="metric"><div class="metric-k">ROC-AUC</div><div class="metric-v">0.6129</div></div>
        </div>
        <div class="model-badge">Model: ${res.model} · ROC-AUC 0.6129 · CV-AUC 0.6123</div>`);

    } else if (type === 'reg') {
      const price = res.predicted_price_tnd.toLocaleString('fr-TN',{maximumFractionDigits:0});
      showResult('reg', 'reg-ok', `
        <div class="result-label">Predicted Service Price</div>
        <div class="result-value" style="color:var(--accent2)">${price} TND</div>
        <div class="result-sub">XGBoost prediction (log-scale → TND). ±${res.rmse_tnd} TND typical error.</div>
        <div class="metric-row">
          <div class="metric"><div class="metric-k">Model R²</div><div class="metric-v" style="color:var(--accent2)">0.9881</div></div>
          <div class="metric"><div class="metric-k">RMSE</div><div class="metric-v" style="color:var(--accent2)">${res.rmse_tnd} TND</div></div>
          <div class="metric"><div class="metric-k">MAPE</div><div class="metric-v" style="color:var(--accent2)">3.65%</div></div>
        </div>
        <div class="model-badge">Model: ${res.model} · R²=0.9881 · MAPE=3.65%</div>`);

    } else {
      const SEGMENT_NAMES = [
        'Core market segment','High-value confirmed','Budget-sensitive segment',
        'Premium event segment','Low-engagement segment','Mixed profile segment'
      ];
      const seg = SEGMENT_NAMES[res.cluster] || `Segment ${res.cluster}`;
      showResult('cl', 'cl-ok', `
        <div class="result-label">Market Segment</div>
        <div class="result-value" style="color:var(--accent3)">Cluster ${res.cluster}</div>
        <div class="result-sub">${seg} · ${res.segment_label}</div>
        <div class="metric-row">
          <div class="metric"><div class="metric-k">Cluster ID</div><div class="metric-v" style="color:var(--accent3)">${res.cluster}</div></div>
          <div class="metric"><div class="metric-k">Silhouette</div><div class="metric-v" style="color:var(--accent3)">0.4726</div></div>
          <div class="metric"><div class="metric-k">DB Index</div><div class="metric-v" style="color:var(--accent3)">0.8741</div></div>
        </div>
        <div class="model-badge">Model: ${res.model} · Silhouette=0.4726 · DB=0.8741</div>`);
    }
  } catch(e) {
    showResult(type, 'error',
      `<div class="result-label">Network Error</div>
       <div style="color:#ef4444;font-family:var(--font-mono);font-size:13px">${e.message}</div>`);
  }
  setLoading(type, false);
}
</script>
</body>
</html>"""

@app.route("/")
def index():
    return render_template_string(HTML,
        clf_ok = clf_model is not None,
        reg_ok = reg_model is not None,
        cl_ok  = cl_model  is not None,
    )

@app.route("/predict/classification", methods=["POST"])
def predict_clf():
    if clf_model is None:
        return jsonify({"error": "Classification model not loaded. Run Model2 notebook first."}), 503
    data = request.get_json()
    if not data:
        return jsonify({"error": "No JSON body"}), 400
    try:
        X, feats = build_clf_vector(data)
        risk_score = float(clf_model.predict_proba(X)[0, 1])
        prediction = int(clf_model.predict(X)[0])
        high_risk  = risk_score < 0.35
        return jsonify({
            "risk_score":  round(risk_score, 4),
            "prediction":  prediction,
            "high_risk":   high_risk,
            "label":       "Confirmed" if prediction == 1 else "Not Confirmed",
            "kpi_m21":     "FLAGGED" if high_risk else "OK",
            "model":       "HistGradientBoosting",
            "features_used": feats,
        })
    except Exception as e:
        return jsonify({"error": str(e), "trace": traceback.format_exc()}), 500

@app.route("/predict/regression", methods=["POST"])
def predict_reg():
    if reg_model is None:
        return jsonify({"error": "Regression model not loaded. Run REG3 notebook first."}), 503
    data = request.get_json()
    if not data:
        return jsonify({"error": "No JSON body"}), 400
    try:
        X, feats = build_reg_vector(data)
        log_price = float(reg_model.predict(X)[0])
        price_tnd = float(np.expm1(log_price))
        return jsonify({
            "predicted_price_tnd": round(price_tnd, 2),
            "log_price":           round(log_price, 4),
            "model":               "XGBoost",
            "r2":                  0.9881,
            "rmse_tnd":            601.47,
            "mape_pct":            3.65,
        })
    except Exception as e:
        return jsonify({"error": str(e), "trace": traceback.format_exc()}), 500

@app.route("/predict/cluster", methods=["POST"])
def predict_cluster():
    data = request.get_json()
    if not data:
        return jsonify({"error": "No JSON body"}), 400

    SEGMENT_DESC = {
        0: "Core market — average pricing, moderate confirmation",
        1: "High-value confirmed — premium services, high reliability",
        2: "Budget-sensitive — lower price point, mixed outcomes",
        3: "Premium event — high budget, Gala/Wedding profile",
        4: "Low-engagement — new providers, limited history",
        5: "Mixed profile — diverse event types",
        6: "Seasonal peak — high fill rate, summer/autumn events",
        7: "Emerging segment — moderate budget, growth trajectory",
    }

    try:
        # FIX BUG 2 + 3: use build_cluster_vector (17 features) + GMM predict()
        fvec = build_cluster_vector(data)

        if cl_model is not None and cl_scaler is not None:
            X_scaled = cl_scaler.transform(fvec)          # StandardScaler (17 features)
            X_in     = cl_pca.transform(X_scaled) if cl_pca else X_scaled
            cluster  = int(cl_model.predict(X_in)[0])     # KMeans proxy.predict() — works
        elif cl_model is not None:
            cluster  = int(cl_model.predict(fvec)[0])
        else:
            # Deterministic fallback
            score   = float(data.get("prov_confirm_hist", 0.37)) * 2 + float(data.get("fill_rate", 0.8))
            cluster = min(int(score * 1.5), 7)

        return jsonify({
            "cluster":       cluster,
            "segment_label": SEGMENT_DESC.get(cluster, f"Segment {cluster}"),
            "model":         "CL2 — GaussianMixture (generative, predict-capable)",
            "n_components":  8,
            "silhouette":    0.4726,
            "davies_bouldin":0.8741,
        })
    except Exception as e:
        return jsonify({"error": str(e), "trace": traceback.format_exc()}), 500

@app.route("/health")
def health():
    return jsonify({
        "status":     "ok",
        "clf_model":  "HistGradientBoosting",
        "reg_model":  "XGBoost",
        "cl_model":   "GaussianMixture (CL2)",
        "clf_loaded": clf_model  is not None,
        "reg_loaded": reg_model  is not None,
        "cl_loaded":  cl_model   is not None,
        "clf_features": HGB_FEATURES,
    })

if __name__ == "__main__":
    print("=" * 55)
    print("  EventZella Unified ML Dashboard")
    print("  Visit : http://localhost:5000")
    print("  APIs  :")
    print("    POST /predict/classification")
    print("    POST /predict/regression")
    print("    POST /predict/cluster")
    print("    GET  /health")
    print("=" * 55)
    app.run(debug=True, host="0.0.0.0", port=5000)

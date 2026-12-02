"""API de détection d'URL de phishing.

    uvicorn serving.app:app --port 8000          # local (bundle dans serving_model/)
    docker compose up -d                         # API + Prometheus + Grafana

Variables d'environnement :
    MODEL_DIR       dossier du bundle (défaut : serving_model/)
    FEEDBACK_DB     journal SQLite des prédictions / retours (défaut : runtime/feedback.db)
    ADMIN_TOKEN     si défini, exigé dans l'en-tête X-Admin-Token des routes /admin/*
    DRIFT_WINDOW    taille de la fenêtre glissante de dérive (défaut 500)
    DRIFT_MIN_ROWS  lignes minimales avant de calculer la dérive (défaut 200)
    DRIFT_EVERY     recalcul de la dérive toutes les N prédictions (défaut 50)
"""
from __future__ import annotations

import os
import re
import threading
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

import yaml
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, Field, field_validator

from mlops.drift.drift import POLICY as DRIFT_POLICY
from mlops.drift.drift import evaluate_retraining
from serving.bundle import DEFAULT_DIR, load_bundle
from serving.monitoring import Monitor
from serving.store import Store
from src.common import ROOT
from src.features.url_features import extract_features_df
from src.features.url_parsing import parse_url

API_VERSION = "1.0.0"
MAX_URL_LEN = 2048
MAX_BATCH = 100
_ANY_SCHEME = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.\-]*://")
_HOST_OK = re.compile(r"^([a-z0-9-]+\.)+[a-z0-9-]{2,}$|^\d{1,3}(\.\d{1,3}){3}$|^\[[0-9a-f:]+\]$")


# ---------------------------------------------------------------- contrat ---
def validate_url(v: str) -> str:
    v = v.strip()
    if not v:
        raise ValueError("URL vide")
    if len(v) > MAX_URL_LEN:
        raise ValueError(f"URL trop longue (> {MAX_URL_LEN} caractères)")
    if any(ord(c) < 32 or c.isspace() for c in v):
        raise ValueError("espaces ou caractères de contrôle interdits")
    if _ANY_SCHEME.match(v) and not v.lower().startswith(("http://", "https://")):
        raise ValueError("schéma non supporté (seuls http et https sont acceptés)")
    host = parse_url(v).host
    if not _HOST_OK.match(host):
        raise ValueError(f"hôte invalide : {host!r}")
    return v


class PredictRequest(BaseModel):
    url: str = Field(..., examples=["http://secure-login.paypa1-account.com/verify?id=123"])

    @field_validator("url")
    @classmethod
    def _url(cls, v: str) -> str:
        return validate_url(v)


class BatchRequest(BaseModel):
    urls: list[str] = Field(..., min_length=1, max_length=MAX_BATCH)

    @field_validator("urls")
    @classmethod
    def _each(cls, v: list[str]) -> list[str]:
        return [validate_url(u) for u in v]


class Prediction(BaseModel):
    prediction_id: str
    url: str
    is_phishing: bool
    phishing_probability: float = Field(..., ge=0, le=1)
    decision_threshold: float
    model_version: int
    feature_version: str


class FeedbackRequest(BaseModel):
    prediction_id: str
    true_label: Literal["phishing", "legitimate"]
    source: str = Field("analyst", max_length=64)


# ----------------------------------------------------------------- état -----
class State:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.model = self.info = self.profile = None
        policy = yaml.safe_load(Path(DRIFT_POLICY).read_text(encoding="utf-8"))
        self.policy = policy
        self.monitor = Monitor(policy, window=int(os.environ.get("DRIFT_WINDOW", "500")),
                               min_rows=int(os.environ.get("DRIFT_MIN_ROWS", "200")),
                               every=int(os.environ.get("DRIFT_EVERY", "50")))
        self.store = Store(os.environ.get("FEEDBACK_DB", str(ROOT / "runtime" / "feedback.db")))
        self.model_dir = Path(os.environ.get("MODEL_DIR", DEFAULT_DIR))

    def load(self) -> dict:
        model, info, profile = load_bundle(self.model_dir)
        with self.lock:
            self.model, self.info, self.profile = model, info, profile
        self.monitor.set_model(info)
        self.monitor.reset_window()
        return info


state: State | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global state
    state = State()
    try:
        state.load()
        state.monitor.reloads.labels("ok").inc()
    except Exception as e:  # l'API démarre quand même : /health le signale (readiness = 503)
        state.monitor.model_loaded.set(0)
        state.monitor.reloads.labels("error").inc()
        print(f"[ERREUR] bundle non chargé depuis {state.model_dir} : {e}")
    yield


app = FastAPI(title="Phishing URL detector", version=API_VERSION, lifespan=lifespan,
              description="Contrat : docs/API_CONTRACT.md. Classe positive = phishing.")


@app.middleware("http")
async def instrument(request: Request, call_next):
    t0 = time.perf_counter()
    endpoint = request.url.path
    try:
        response = await call_next(request)
    except Exception:
        state.monitor.requests.labels(endpoint, "500").inc()
        raise
    if endpoint != "/metrics":
        state.monitor.latency.labels(endpoint).observe(time.perf_counter() - t0)
        state.monitor.requests.labels(endpoint, str(response.status_code)).inc()
    return response


@app.exception_handler(RequestValidationError)
async def invalid_input(request: Request, exc: RequestValidationError):
    state.monitor.invalid.inc()
    errors = [{"loc": list(e["loc"]), "msg": e["msg"]} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": errors})


def require_model():
    if state.model is None:
        raise HTTPException(503, "aucun modèle chargé")
    return state


def require_admin(x_admin_token: str | None = Header(default=None)):
    token = os.environ.get("ADMIN_TOKEN")
    if token and x_admin_token != token:
        raise HTTPException(401, "jeton d'administration invalide")


# ---------------------------------------------------------------- routes ----
def _predict(s: State, urls: list[str]) -> list[Prediction]:
    with s.lock:
        model, info, profile = s.model, s.info, s.profile
    X = extract_features_df(urls)
    scores = model.predict_proba(X)[:, 1]
    thr, version = info["decision_threshold"], info["version"]
    out = []
    for url, score, (_, row) in zip(urls, scores, X.iterrows(), strict=True):
        score = float(score)
        label = int(score >= thr)
        pid = uuid.uuid4().hex
        feats = row.to_dict()
        s.store.log_prediction(pid, url, score, label, version, feats)
        s.monitor.observe_prediction(feats, score, label, version, profile)
        out.append(Prediction(prediction_id=pid, url=url, is_phishing=bool(label), phishing_probability=score,
                              decision_threshold=thr, model_version=version, feature_version=info["feature_version"]))
    return out


@app.post("/predict", response_model=Prediction)
def predict(req: PredictRequest, s: State = Depends(require_model)):
    return _predict(s, [req.url])[0]


@app.post("/predict/batch", response_model=list[Prediction])
def predict_batch(req: BatchRequest, s: State = Depends(require_model)):
    return _predict(s, req.urls)


@app.post("/feedback")
def feedback(req: FeedbackRequest):
    pred = state.store.get_prediction(req.prediction_id)
    if pred is None:
        raise HTTPException(404, "prediction_id inconnu")
    true = int(req.true_label == "phishing")
    if not state.store.add_feedback(req.prediction_id, true, req.source):
        raise HTTPException(409, "un retour existe déjà pour cette prédiction")
    version = state.info["version"] if state.info else None
    online = state.monitor.observe_feedback(true, pred["is_phishing"],
                                            state.store.labeled(state.monitor.feedback_window, version))
    return {"accepted": True, "correct": true == pred["is_phishing"], "online": online}


@app.get("/health")
def health():
    ok = state.model is not None
    body = {"status": "ok" if ok else "degraded", "model_loaded": ok,
            "model_version": state.info["version"] if ok else None, "api_version": API_VERSION}
    return JSONResponse(body, status_code=200 if ok else 503)


@app.get("/model-info")
def model_info(s: State = Depends(require_model)):
    i = s.info
    return {
        "model_name": i["model_name"], "version": i["version"], "alias": i["alias"], "run_id": i["run_id"],
        "candidate_type": i["tags"].get("candidate_type"), "quality_gate": i["tags"].get("quality_gate"),
        "gate_warnings": i["tags"].get("gate_warnings"), "data_sha256": i["tags"].get("data_sha256"),
        "git_commit": i["tags"].get("git_commit"), "feature_version": i["feature_version"],
        "n_features": len(i["feature_names"]), "decision_threshold": i["decision_threshold"],
        "reference_metrics": i["reference_metrics"], "model_sha256": i["model_sha256"],
        "exported_at": i["exported_at"], "api_version": API_VERSION,
    }


@app.get("/monitoring/drift")
def monitoring_drift(s: State = Depends(require_model)):
    d = s.monitor.compute_drift(s.profile) or s.monitor.last_drift
    if d is None:
        return {"status": "insufficient_data", "window_rows": s.monitor.window_rows, "min_rows": s.monitor.min_rows}
    online, ref = s.monitor.last_online, s.info["reference_metrics"]
    perf = None
    if online:
        perf = {"n_labeled": online["n_labeled"], "recall": online["recall"], "fpr": online["fpr"],
                "ref_recall": ref["recall"], "ref_fpr": ref["fpr"]}
    decision = evaluate_retraining(d, s.policy, perf=perf, n_new_labeled=s.store.counts()["feedback"])
    top = sorted(d["features"].items(), key=lambda kv: -kv[1]["psi"])[:5]
    return {"status": "ok", "window_rows": d["n_current_rows"], "score": d["score"], "summary": d["summary"],
            "top_features": {f: r for f, r in top}, "online_performance": online, "retraining_decision": decision}


@app.get("/monitoring/performance")
def monitoring_performance(s: State = Depends(require_model)):
    return {"online": s.monitor.last_online, "reference": s.info["reference_metrics"], "store": s.store.counts()}


@app.post("/admin/reload", dependencies=[Depends(require_admin)])
def admin_reload():
    before = state.info["version"] if state.info else None
    try:
        info = state.load()
    except Exception as e:
        state.monitor.reloads.labels("error").inc()
        raise HTTPException(500, f"rechargement impossible, modèle précédent conservé : {e}") from e
    state.monitor.reloads.labels("ok").inc()
    return {"reloaded": True, "previous_version": before, "version": info["version"], "alias": info["alias"]}


@app.post("/admin/reset-monitoring", dependencies=[Depends(require_admin)])
def admin_reset():
    state.monitor.reset_window()
    return {"reset": True}


@app.get("/metrics")
def metrics():
    return Response(generate_latest(state.monitor.registry), media_type=CONTENT_TYPE_LATEST)

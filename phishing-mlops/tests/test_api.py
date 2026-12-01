"""Tests du contrat d'API (serving/app.py) sur un bundle miniature : aucune donnée réelle requise (CI)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from serving.demo_bundle import make_demo_bundle
from serving.demo_bundle import synthetic_urls as _urls
from src.features.url_features import FEATURE_NAMES


@pytest.fixture(scope="module")
def bundle(tmp_path_factory):
    return make_demo_bundle(tmp_path_factory.mktemp("bundle"))


@pytest.fixture()
def client(bundle, tmp_path, monkeypatch):
    monkeypatch.setenv("MODEL_DIR", str(bundle))
    monkeypatch.setenv("FEEDBACK_DB", str(tmp_path / "fb.db"))
    monkeypatch.setenv("DRIFT_MIN_ROWS", "20")
    monkeypatch.setenv("DRIFT_EVERY", "10")
    monkeypatch.delenv("ADMIN_TOKEN", raising=False)
    from serving.app import app
    with TestClient(app) as c:
        yield c


def test_health_and_model_info(client):
    assert client.get("/health").json() == {"status": "ok", "model_loaded": True, "model_version": 7, "api_version": "1.0.0"}
    info = client.get("/model-info").json()
    assert info["version"] == 7 and info["quality_gate"] == "PASS" and info["n_features"] == len(FEATURE_NAMES)


def test_predict_contract(client):
    r = client.post("/predict", json={"url": "http://secure-login12.verify-account.xyz/signin?id=4"})
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"prediction_id", "url", "is_phishing", "phishing_probability", "decision_threshold",
                         "model_version", "feature_version"}
    assert 0 <= body["phishing_probability"] <= 1 and body["is_phishing"] is True and body["model_version"] == 7


def test_scheme_invariance_in_api(client):
    a = client.post("/predict", json={"url": "example12.com"}).json()["phishing_probability"]
    b = client.post("/predict", json={"url": "https://www.example12.com"}).json()["phishing_probability"]
    assert a == b


@pytest.mark.parametrize("bad", ["", "   ", "not a url", "ftp://example.com/file", "javascript://alert(1)",
                                 "http://", "http://exa mple.com", "x" * 3000, "http://localhost/path"])
def test_invalid_inputs_rejected(client, bad):
    r = client.post("/predict", json={"url": bad})
    assert r.status_code == 422, bad
    assert "phishing_api_invalid_input_total 1.0" in client.get("/metrics").text


def test_missing_field_and_wrong_type(client):
    assert client.post("/predict", json={}).status_code == 422
    assert client.post("/predict", json={"url": 123}).status_code == 422


def test_batch_limits(client):
    ok = client.post("/predict/batch", json={"urls": ["example1.com", "http://192.168.0.4/paypal/update.php?u=1"]})
    assert ok.status_code == 200 and len(ok.json()) == 2
    assert client.post("/predict/batch", json={"urls": []}).status_code == 422
    assert client.post("/predict/batch", json={"urls": ["example1.com"] * 101}).status_code == 422
    assert client.post("/predict/batch", json={"urls": ["example1.com", "bad url"]}).status_code == 422


def test_feedback_loop_updates_online_metrics(client):
    pid = client.post("/predict", json={"url": "https://www.example5.com"}).json()["prediction_id"]
    r = client.post("/feedback", json={"prediction_id": pid, "true_label": "legitimate"})
    assert r.status_code == 200 and r.json()["correct"] is True
    assert client.post("/feedback", json={"prediction_id": pid, "true_label": "phishing"}).status_code == 409
    assert client.post("/feedback", json={"prediction_id": "nope", "true_label": "phishing"}).status_code == 404
    assert client.post("/feedback", json={"prediction_id": pid, "true_label": "maybe"}).status_code == 422
    perf = client.get("/monitoring/performance").json()
    assert perf["online"]["n_labeled"] == 1 and perf["store"]["feedback"] == 1


def test_drift_stable_vs_degraded(client):
    assert client.get("/monitoring/drift").json()["status"] == "insufficient_data"
    urls, _ = _urls(60, 1)
    client.post("/predict/batch", json={"urls": urls})
    stable = client.get("/monitoring/drift").json()
    assert stable["status"] == "ok" and stable["summary"]["share_significant"] < 0.2

    client.post("/admin/reset-monitoring")
    deep = [f"https://www.example{i}.com/docs/2024/guide/page-{i}.html?ref=nav&lang=fr" for i in range(60)]
    client.post("/predict/batch", json={"urls": deep})
    degraded = client.get("/monitoring/drift").json()
    assert degraded["summary"]["n_significant"] > stable["summary"]["n_significant"]
    assert degraded["retraining_decision"]["triggers"]
    m = client.get("/metrics").text
    assert "phishing_drift_score_psi" in m and "phishing_model_predictions_total" in m


def test_reload_and_admin_token(client, monkeypatch):
    assert client.post("/admin/reload").json()["version"] == 7
    monkeypatch.setenv("ADMIN_TOKEN", "s3cret")
    assert client.post("/admin/reload").status_code == 401
    assert client.post("/admin/reload", headers={"X-Admin-Token": "s3cret"}).status_code == 200


def test_corrupted_bundle_refused(bundle, tmp_path, monkeypatch):
    import shutil
    bad = tmp_path / "bad"
    shutil.copytree(bundle, bad)
    (bad / "model.joblib").write_bytes(b"corrupted")
    monkeypatch.setenv("MODEL_DIR", str(bad))
    monkeypatch.setenv("FEEDBACK_DB", str(tmp_path / "fb.db"))
    from serving.app import app
    with TestClient(app) as c:
        h = c.get("/health")
        assert h.status_code == 503 and h.json()["model_loaded"] is False
        assert c.post("/predict", json={"url": "example.com"}).status_code == 503

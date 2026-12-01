"""Instrumentation Prometheus : métriques de service, de modèle, de dérive et de performance en ligne.

Métriques de service : requêtes, erreurs, latence, entrées invalides.
Métriques de modèle  : distribution des scores, part de prédictions « phishing », version servie.
Dérive               : PSI des scores et des caractéristiques sur une fenêtre glissante des N dernières
                       requêtes, comparée au profil de référence du bundle (même code que mlops/drift).
Performance en ligne : rappel / FPR / précision calculés sur les derniers retours étiquetés (/feedback),
                       comparés aux métriques de référence du modèle (test figé).
Les seuils d'alerte sont dans monitoring/prometheus/alert_rules.yml et reprennent retraining_policy.yaml.
"""
from __future__ import annotations

import threading
from collections import deque

import numpy as np
import pandas as pd
from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram

from mlops.drift.drift import compute_drift
from src.features.url_features import FEATURE_NAMES

LATENCY_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.075, 0.1, 0.25, 0.5, 1.0)
SCORE_BUCKETS = tuple(np.round(np.linspace(0.1, 1.0, 10), 2))


class Monitor:
    def __init__(self, policy: dict, window: int = 500, min_rows: int = 200, every: int = 50,
                 feedback_window: int = 500):
        self.policy, self.window, self.min_rows = policy, window, min_rows
        self.every, self.feedback_window = every, feedback_window
        self.registry = r = CollectorRegistry()
        self.requests = Counter("phishing_api_requests_total", "Requêtes HTTP", ["endpoint", "status"], registry=r)
        self.latency = Histogram("phishing_api_request_latency_seconds", "Latence des requêtes", ["endpoint"],
                                 buckets=LATENCY_BUCKETS, registry=r)
        self.invalid = Counter("phishing_api_invalid_input_total", "Entrées refusées (validation du contrat)", registry=r)
        self.predictions = Counter("phishing_model_predictions_total", "Prédictions", ["label", "model_version"], registry=r)
        self.scores = Histogram("phishing_model_score", "Distribution de la probabilité de phishing", buckets=SCORE_BUCKETS, registry=r)
        self.model_info = Gauge("phishing_model_info", "Modèle servi (valeur 1)",
                                ["model_name", "version", "run_id", "feature_version"], registry=r)
        self.model_loaded = Gauge("phishing_model_loaded", "1 si un modèle est chargé", registry=r)
        self.reloads = Counter("phishing_model_reloads_total", "Rechargements du bundle", ["result"], registry=r)
        # dérive
        self.drift_window_rows = Gauge("phishing_drift_window_rows", "Lignes dans la fenêtre de dérive", registry=r)
        self.drift_score_psi = Gauge("phishing_drift_score_psi", "PSI de la distribution des scores", registry=r)
        self.drift_share = Gauge("phishing_drift_share_significant_features", "Part des caractéristiques en PSI significatif", registry=r)
        self.drift_top = Gauge("phishing_drift_top_features_significant", "Nb de caractéristiques clés en dérive significative", registry=r)
        self.drift_feature_psi = Gauge("phishing_drift_feature_psi", "PSI par caractéristique", ["feature"], registry=r)
        # performance en ligne
        self.feedback = Counter("phishing_feedback_total", "Retours étiquetés", ["outcome"], registry=r)
        self.online = {k: Gauge(f"phishing_online_{k}", f"{k} sur les {feedback_window} derniers retours", registry=r)
                       for k in ("recall", "fpr", "precision", "f1")}
        self.online_n = Gauge("phishing_online_labeled_samples", "Retours étiquetés dans la fenêtre", registry=r)
        self.ref = {k: Gauge(f"phishing_reference_{k}", f"{k} de référence (test figé) du modèle servi", registry=r)
                    for k in ("recall", "fpr", "precision", "f1")}

        self._lock = threading.Lock()
        self._rows: deque = deque(maxlen=window)
        self._scores: deque = deque(maxlen=window)
        self._since = 0
        self.last_drift: dict | None = None
        self.last_online: dict | None = None

    @property
    def window_rows(self) -> int:
        """Nombre de requêtes actuellement dans la fenêtre de dérive."""
        return len(self._rows)

    # ------------------------------------------------------------- modèle ----
    def set_model(self, info: dict) -> None:
        self.model_info.clear()
        self.model_info.labels(info["model_name"], str(info["version"]), info["run_id"], info["feature_version"]).set(1)
        self.model_loaded.set(1)
        for k, g in self.ref.items():
            g.set(info["reference_metrics"][k])

    def reset_window(self) -> None:
        with self._lock:
            self._rows.clear()
            self._scores.clear()
            self._since = 0
            self.last_drift = None
        self.drift_window_rows.set(0)

    # --------------------------------------------------------- prédictions ---
    def observe_prediction(self, features: dict, score: float, label: int, version: int, profile: dict) -> None:
        self.predictions.labels("phishing" if label else "legitimate", str(version)).inc()
        self.scores.observe(score)
        with self._lock:
            self._rows.append([features[f] for f in FEATURE_NAMES])
            self._scores.append(score)
            self._since += 1
            n, due = len(self._rows), self._since >= self.every
        self.drift_window_rows.set(n)
        if due and n >= self.min_rows:
            self.compute_drift(profile)

    def compute_drift(self, profile: dict) -> dict | None:
        with self._lock:
            if len(self._rows) < self.min_rows:
                return None
            X = pd.DataFrame(list(self._rows), columns=FEATURE_NAMES)
            s = np.array(self._scores)
            self._since = 0
        d = compute_drift(profile, X, s, self.policy)
        self.drift_score_psi.set(d["score"]["psi"])
        self.drift_share.set(d["summary"]["share_significant"])
        self.drift_top.set(len(d["summary"]["top_features_significant"]))
        for f, row in d["features"].items():
            self.drift_feature_psi.labels(f).set(row["psi"])
        self.last_drift = d
        return d

    # ------------------------------------------------------------ feedback ---
    def observe_feedback(self, true_label: int, predicted: int, labeled: list[tuple[int, int, float]]) -> dict:
        self.feedback.labels("correct" if true_label == predicted else "incorrect").inc()
        # Calcul à partir de la décision réellement renvoyée (seuil du modèle servi), pas du score brut.
        y = np.array([t for t, _, _ in labeled])
        pred = np.array([q for _, q, _ in labeled])
        tp, fp = int(((pred == 1) & (y == 1)).sum()), int(((pred == 1) & (y == 0)).sum())
        fn, tn = int(((pred == 0) & (y == 1)).sum()), int(((pred == 0) & (y == 0)).sum())
        recall = tp / (tp + fn) if tp + fn else 0.0
        precision = tp / (tp + fp) if tp + fp else 0.0
        online = {
            "n_labeled": int(len(y)),
            "recall": recall,
            "fpr": fp / (fp + tn) if fp + tn else 0.0,
            "precision": precision,
            "f1": 2 * precision * recall / (precision + recall) if precision + recall else 0.0,
            "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        }
        self.online_n.set(online["n_labeled"])
        for k, g in self.online.items():
            g.set(online[k])
        self.last_online = online
        return online

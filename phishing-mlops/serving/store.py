"""Journal des prédictions et du feedback (SQLite, un fichier, sans serveur).

Chaque prédiction reçoit un `prediction_id`. Un retour utilisateur / analyste SOC (`/feedback`)
y associe la vraie étiquette : c'est la matière première du suivi de performance en ligne
et du réentraînement (`python -m mlops.feedback.analyze`).
"""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS predictions (
    prediction_id TEXT PRIMARY KEY,
    ts            TEXT NOT NULL,
    url           TEXT NOT NULL,
    score         REAL NOT NULL,
    is_phishing   INTEGER NOT NULL,
    model_version INTEGER NOT NULL,
    features      TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS feedback (
    prediction_id TEXT PRIMARY KEY REFERENCES predictions(prediction_id),
    ts            TEXT NOT NULL,
    true_label    INTEGER NOT NULL,
    source        TEXT NOT NULL
);
"""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


class Store:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(self.path, check_same_thread=False)
        self._db.executescript(SCHEMA)
        self._db.commit()

    def log_prediction(self, pid: str, url: str, score: float, label: int, version: int, features: dict) -> None:
        with self._lock:
            self._db.execute("INSERT INTO predictions VALUES (?,?,?,?,?,?,?)",
                             (pid, _now(), url, score, label, version, json.dumps(features)))
            self._db.commit()

    def get_prediction(self, pid: str) -> dict | None:
        cols = ("prediction_id", "score", "is_phishing", "model_version")
        with self._lock:
            row = self._db.execute(f"SELECT {', '.join(cols)} FROM predictions WHERE prediction_id=?", (pid,)).fetchone()
        return None if row is None else dict(zip(cols, row, strict=True))

    def add_feedback(self, pid: str, true_label: int, source: str) -> bool:
        """Retourne False si un feedback existe déjà pour cette prédiction (pas d'écrasement silencieux)."""
        with self._lock:
            try:
                self._db.execute("INSERT INTO feedback VALUES (?,?,?,?)", (pid, _now(), true_label, source))
            except sqlite3.IntegrityError:
                return False
            self._db.commit()
            return True

    def labeled(self, limit: int | None = None, model_version: int | None = None) -> list[tuple[int, int, float]]:
        """(vraie étiquette, prédiction, score) des retours les plus récents."""
        q = ("SELECT f.true_label, p.is_phishing, p.score FROM feedback f JOIN predictions p USING(prediction_id)"
             + (" WHERE p.model_version = ?" if model_version is not None else "") + " ORDER BY f.ts DESC")
        args: tuple = (model_version,) if model_version is not None else ()
        if limit:
            q += " LIMIT ?"
            args += (limit,)
        with self._lock:
            return self._db.execute(q, args).fetchall()

    def counts(self) -> dict:
        with self._lock:
            n_pred = self._db.execute("SELECT COUNT(*) FROM predictions").fetchone()[0]
            n_fb = self._db.execute("SELECT COUNT(*) FROM feedback").fetchone()[0]
        return {"predictions": n_pred, "feedback": n_fb}

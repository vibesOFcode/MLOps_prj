"""Simule du trafic de production contre l'API, avec retours étiquetés (feedback).

    python scripts/simulate_traffic.py --scenario stable   --n 600
    python scripts/simulate_traffic.py --scenario degraded --n 600

stable   : URL tirées du jeu de test (même distribution que l'entraînement), étiquette vraie renvoyée en feedback.
degraded : trafic réaliste d'entreprise. Les URL légitimes sont des pages PROFONDES (chemin, paramètres)
           alors que le dataset n'en contient aucune (voir docs/LIMITATIONS.md §1) ; les phishings sont inchangés.
           Attendu : dérive de path_len / n_slashes, hausse du score moyen, FPR en ligne qui explose -> alertes.
invalid  : rafale d'entrées invalides (contrat d'API) -> 422 + alerte sur le taux d'entrées invalides.

Ne dépend que de la bibliothèque standard (+ pandas pour lire le CSV). Écrit reports/monitoring/scenario_<nom>.json.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DEEP_PATHS = ["/docs/getting-started/install.html", "/blog/2024/11/security-update", "/products/item?id={n}&ref=home",
              "/support/account/settings", "/fr/actualites/article-{n}.html", "/search?q=report+{n}&page=2",
              "/login", "/en-us/help/billing/invoice/{n}", "/wiki/Special:Random", "/static/js/app.{n}.js"]
INVALID = ["", "not a url", "ftp://files.example.com/a", "http://", "javascript://alert(1)", "http://exa mple.com", "x" * 3000]


def call(api: str, path: str, body: dict | None = None) -> tuple[int, object]:
    req = urllib.request.Request(api + path, method="POST" if body is not None else "GET",
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def sample(scenario: str, n: int, seed: int) -> list[tuple[str, int]]:
    df = pd.read_csv(ROOT / "data" / "processed" / "test.csv", usecols=["URL", "is_phishing"])
    df = df[df["URL"].str.len() <= 2048].sample(n, random_state=seed)
    rnd = random.Random(seed)
    rows = []
    for url, y in zip(df["URL"], df["is_phishing"], strict=True):
        if scenario == "degraded" and y == 0:
            url = url.rstrip("/") + rnd.choice(DEEP_PATHS).format(n=rnd.randint(1, 9999))
        rows.append((url, int(y)))
    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://localhost:8000")
    ap.add_argument("--scenario", choices=["stable", "degraded", "invalid"], required=True)
    ap.add_argument("--n", type=int, default=600)
    ap.add_argument("--feedback-rate", type=float, default=1.0, help="part des prédictions recevant un retour")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--no-reset", action="store_true", help="ne pas vider la fenêtre de dérive avant le scénario")
    a = ap.parse_args()

    status, health = call(a.api, "/health")
    if status != 200:
        print(f"API indisponible ({status}) : {health}")
        return 1
    started_at = datetime.now(UTC).isoformat(timespec="milliseconds")
    if not a.no_reset:
        call(a.api, "/admin/reset-monitoring", {})

    if a.scenario == "invalid":
        codes = [call(a.api, "/predict", {"url": u})[0] for u in INVALID * max(1, a.n // len(INVALID))]
        summary = {"scenario": "invalid", "n": len(codes), "status_codes": {str(c): codes.count(c) for c in set(codes)}}
    else:
        rows, rnd, preds = sample(a.scenario, a.n, a.seed), random.Random(a.seed), []
        for i in range(0, len(rows), 50):
            chunk = rows[i:i + 50]
            st, out = call(a.api, "/predict/batch", {"urls": [u for u, _ in chunk]})
            if st != 200:
                print("erreur batch", st, out)
                return 1
            preds += [(p, y) for p, (_, y) in zip(out, chunk, strict=True)]
        n_fb = 0
        for p, y in preds:
            if rnd.random() < a.feedback_rate:
                call(a.api, "/feedback", {"prediction_id": p["prediction_id"], "true_label": "phishing" if y else "legitimate",
                                          "source": f"simulation:{a.scenario}"})
                n_fb += 1
        _, drift = call(a.api, "/monitoring/drift")
        summary = {"scenario": a.scenario, "started_at": started_at, "n": len(preds), "n_feedback": n_fb,
                   "share_predicted_phishing": sum(p["is_phishing"] for p, _ in preds) / len(preds),
                   "model_version": preds[0][0]["model_version"], "drift": drift}

    out = ROOT / "reports" / "monitoring" / f"scenario_{a.scenario}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    d = summary.get("drift") or {}
    print(json.dumps({k: summary[k] for k in summary if k != "drift"}, ensure_ascii=False))
    if d.get("status") == "ok":
        perf = d.get("online_performance") or {}
        print(f"PSI scores={d['score']['psi']:.3f} ({d['score']['status']}) · features significatives={d['summary']['n_significant']} "
              f"· rappel en ligne={perf.get('recall', float('nan')):.3f} · FPR en ligne={perf.get('fpr', float('nan')):.3f}")
        print("décision :", d["retraining_decision"])
    return 0


if __name__ == "__main__":
    sys.exit(main())

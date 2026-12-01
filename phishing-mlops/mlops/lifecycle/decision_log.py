"""Journal de décisions du cycle de vie (append-only, versionné dans Git) : reports/lifecycle/decision_log.jsonl.

Chaque ligne = une décision (gate, enregistrement, promotion, rejet, rollback, réentraînement) avec sa justification.
"""
from __future__ import annotations

import json
from datetime import UTC, datetime

from src.common import REPORTS_DIR, git_commit

LOG = REPORTS_DIR / "lifecycle" / "decision_log.jsonl"


def log_decision(kind: str, decision: str, reasons: list[str], **details) -> dict:
    entry = {"ts": datetime.now(UTC).isoformat(timespec="seconds"), "kind": kind, "decision": decision,
             "reasons": reasons, "git_commit": git_commit() or "unknown", **details}
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")
    return entry


def read_log() -> list[dict]:
    if not LOG.exists():
        return []
    return [json.loads(line) for line in LOG.read_text(encoding="utf-8").splitlines() if line.strip()]

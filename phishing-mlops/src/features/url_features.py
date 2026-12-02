"""Extraction de caractéristiques lexicales à partir de l'URL seule.

Contrat avec le serving (API) : `extract_features(url)` renvoie exactement les
colonnes de `FEATURE_NAMES`, dans cet ordre. Toute modification de la liste, de l'ordre
ou du calcul doit incrémenter `FEATURE_VERSION` (le Quality Gate vérifie la cohérence).

Choix de conception : seules des caractéristiques calculables à partir de la chaîne
d'URL sont utilisées. Les 50 colonnes HTML/pré-calculées de PhiUSIIL (LineOfCode,
URLSimilarityIndex, TLDLegitimateProb…) exigent de télécharger la page ou de disposer
de listes de référence : inutilisables dans un endpoint /predict qui reçoit une URL.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Iterable

import pandas as pd

from src.features.url_parsing import parse_url

FEATURE_VERSION = "1.0.0"

SUSPICIOUS_KEYWORDS = (
    "login", "signin", "secure", "account", "verify", "update", "bank", "pay",
    "confirm", "password", "wallet", "webscr", "support", "free", "bonus",
)
COMMON_TLDS = {"com", "org", "net", "edu", "gov", "io", "co", "info", "uk", "de", "fr"}

FEATURE_NAMES: list[str] = [
    "url_len", "host_len", "path_len", "query_len",
    "n_dots_host", "n_subdomains", "tld_len", "tld_is_common",
    "is_ip", "has_port", "has_userinfo_at", "has_punycode",
    "n_hyphens_host", "n_hyphens_url", "n_underscores", "n_slashes",
    "n_digits", "digit_ratio", "n_letters", "letter_ratio", "uppercase_ratio",
    "n_special", "special_ratio", "n_equals", "n_ampersands", "n_percent",
    "host_digit_ratio", "longest_digit_run", "longest_token_len", "n_tokens",
    "path_depth", "entropy_url", "entropy_host", "n_suspicious_keywords",
]

_TOKEN_RE = re.compile(r"[A-Za-z0-9]+")
_DIGIT_RUN_RE = re.compile(r"\d+")


def _entropy(s: str) -> float:
    if not s:
        return 0.0
    n = len(s)
    return -sum((c / n) * math.log2(c / n) for c in Counter(s).values())


def extract_features(url: str | None) -> dict[str, float]:
    p = parse_url(url)
    u, host = p.normalized, p.host
    n = max(len(u), 1)

    n_digits = sum(ch.isdigit() for ch in u)
    n_letters = sum(ch.isalpha() for ch in u)
    n_upper = sum(ch.isupper() for ch in u)
    n_special = sum(not ch.isalnum() for ch in u)
    tokens = _TOKEN_RE.findall(u)
    digit_runs = _DIGIT_RUN_RE.findall(u)
    lower = u.lower()
    host_digits = sum(ch.isdigit() for ch in host)

    feats = {
        "url_len": len(u),
        "host_len": len(host),
        "path_len": len(p.path),
        "query_len": len(p.query),
        "n_dots_host": host.count("."),
        "n_subdomains": p.n_subdomains,
        "tld_len": len(p.tld),
        "tld_is_common": int(p.tld in COMMON_TLDS),
        "is_ip": int(p.is_ip),
        "has_port": int(p.has_port),
        "has_userinfo_at": int(p.has_userinfo),
        "has_punycode": int("xn--" in host),
        "n_hyphens_host": host.count("-"),
        "n_hyphens_url": u.count("-"),
        "n_underscores": u.count("_"),
        "n_slashes": u.count("/"),
        "n_digits": n_digits,
        "digit_ratio": n_digits / n,
        "n_letters": n_letters,
        "letter_ratio": n_letters / n,
        "uppercase_ratio": n_upper / n,
        "n_special": n_special,
        "special_ratio": n_special / n,
        "n_equals": u.count("="),
        "n_ampersands": u.count("&"),
        "n_percent": u.count("%"),
        "host_digit_ratio": host_digits / max(len(host), 1),
        "longest_digit_run": max((len(r) for r in digit_runs), default=0),
        "longest_token_len": max((len(t) for t in tokens), default=0),
        "n_tokens": len(tokens),
        "path_depth": len([s for s in p.path.split("/") if s]),
        "entropy_url": _entropy(u),
        "entropy_host": _entropy(host),
        "n_suspicious_keywords": sum(lower.count(k) for k in SUSPICIOUS_KEYWORDS),
    }
    return {k: float(feats[k]) for k in FEATURE_NAMES}


def extract_features_df(urls: Iterable[str | None]) -> pd.DataFrame:
    rows = [extract_features(u) for u in urls]
    return pd.DataFrame(rows, columns=FEATURE_NAMES)

"""Découpage d'une URL en composantes, SANS dépendre du schéma ni du préfixe « www. ».

Pourquoi : dans PhiUSIIL, 100 % des URL légitimes commencent par `https://www.`
alors que seulement ~49 % (https) et ~41 % (www) des URL de phishing le font.
Un modèle qui lirait ces deux marqueurs apprendrait un artefact de collecte,
pas un signal de phishing. On les retire donc avant toute extraction.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

_SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.\-]*://")
_IPV4_RE = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$")
_SECOND_LEVEL = {"co", "com", "org", "net", "gov", "edu", "ac"}


@dataclass(frozen=True)
class ParsedURL:
    normalized: str   # URL sans schéma ni « www. » initial
    host: str
    has_userinfo: bool
    has_port: bool
    path: str
    query: str
    fragment: str

    @property
    def is_ip(self) -> bool:
        return bool(_IPV4_RE.match(self.host)) or self.host.startswith("[")

    @property
    def labels(self) -> list[str]:
        return [] if self.is_ip else [p for p in self.host.split(".") if p]

    @property
    def tld(self) -> str:
        labels = self.labels
        return labels[-1].lower() if labels else ""

    @property
    def n_subdomains(self) -> int:
        labels = self.labels
        if len(labels) <= 2:
            return 0
        n = len(labels) - 2
        # co.uk, com.au, ac.ma… : le second niveau fait partie du suffixe
        if len(labels[-1]) == 2 and labels[-2].lower() in _SECOND_LEVEL:
            n -= 1
        return max(n, 0)


def normalize_url(url: str | None) -> str:
    u = (url or "").strip()
    u = _SCHEME_RE.sub("", u, count=1)
    if u[:4].lower() == "www.":
        u = u[4:]
    return u


def parse_url(url: str | None) -> ParsedURL:
    u = normalize_url(url)
    m = re.search(r"[/?#]", u)
    authority = u if m is None else u[: m.start()]
    rest = "" if m is None else u[m.start():]

    has_userinfo = "@" in authority
    hostport = authority.rsplit("@", 1)[-1]
    has_port = False
    if hostport.startswith("["):
        host = hostport.split("]", 1)[0] + "]"
        has_port = "]:" in hostport
    elif ":" in hostport:
        host, _, port = hostport.rpartition(":")
        has_port = port.isdigit()
        if not has_port:
            host = hostport
    else:
        host = hostport

    rest, _, fragment = rest.partition("#")
    path, _, query = rest.partition("?")
    return ParsedURL(u, host.lower(), has_userinfo, has_port, path, query, fragment)


def group_key(url: str | None) -> str:
    """Clé de regroupement pour le split : l'hôte sans « www. ».

    Toutes les URL d'un même hôte vont dans le même sous-ensemble, pour éviter qu'un
    domaine apparaisse à la fois en entraînement et en test (fuite de données).
    """
    return parse_url(url).host

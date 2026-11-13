import pytest

from src.features.url_parsing import group_key, normalize_url, parse_url


@pytest.mark.parametrize("raw,expected", [
    ("https://www.example.com", "example.com"),
    ("http://WWW.Example.com/a?b=1", "Example.com/a?b=1"),
    ("example.com/path", "example.com/path"),
    ("  https://example.com  ", "example.com"),
    ("https://www2.example.com", "www2.example.com"),   # seul « www. » exact est retiré
])
def test_normalize_url(raw, expected):
    assert normalize_url(raw) == expected


def test_parse_components():
    p = parse_url("https://user@login.secure.example.co.uk:8080/a/b.php?x=1&y=2#frag")
    assert p.host == "login.secure.example.co.uk"
    assert p.has_userinfo and p.has_port
    assert p.path == "/a/b.php" and p.query == "x=1&y=2" and p.fragment == "frag"
    assert p.tld == "uk"
    assert p.n_subdomains == 2   # login, secure (co.uk traité comme suffixe)


def test_ip_host():
    p = parse_url("http://192.168.0.1/login")
    assert p.is_ip and p.n_subdomains == 0 and p.tld == ""


def test_group_key_ignores_scheme_and_www():
    assert group_key("https://www.a.com/x") == group_key("http://a.com/y") == "a.com"


def test_empty_or_none():
    assert parse_url(None).host == "" and parse_url("").normalized == ""

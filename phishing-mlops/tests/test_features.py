import math

import numpy as np
import pytest

from src.features.url_features import (
    COMMON_TLDS,
    FEATURE_NAMES,
    FEATURE_VERSION,
    extract_features,
    extract_features_df,
)

URLS = [
    "https://www.southbankmosaics.com",
    "http://paypa1-secure-login.verify-account.example.xyz/webscr?cmd=_login&id=12345",
    "http://192.168.1.20:8080/update/password.php",
    "https://xn--80ak6aa92e.com/%E2%82%AC",
    "https://a.b.c.d.example.co.uk/x/y/z?q=1#top",
]


def test_feature_contract_names_and_order():
    f = extract_features(URLS[0])
    assert list(f.keys()) == FEATURE_NAMES
    assert len(set(FEATURE_NAMES)) == len(FEATURE_NAMES)
    assert FEATURE_VERSION.count(".") == 2


@pytest.mark.parametrize("url", URLS + ["", None, "not a url", "https://"])
def test_features_finite_and_non_negative(url):
    f = extract_features(url)
    assert all(isinstance(v, float) and math.isfinite(v) and v >= 0 for v in f.values())


@pytest.mark.parametrize("url", URLS)
def test_ratios_between_0_and_1(url):
    f = extract_features(url)
    for k in ("digit_ratio", "letter_ratio", "uppercase_ratio", "special_ratio", "host_digit_ratio"):
        assert 0.0 <= f[k] <= 1.0


@pytest.mark.parametrize("url", URLS)
def test_invariant_to_scheme_and_www(url):
    base = extract_features(url)
    bare = url.split("://", 1)[1].removeprefix("www.")
    for variant in (f"http://{bare}", f"https://{bare}", f"https://www.{bare}", f"HTTP://www.{bare}"):
        assert extract_features(variant) == base


def test_known_values():
    f = extract_features("https://www.example.com/a/b?x=1&y=2")
    assert f["url_len"] == len("example.com/a/b?x=1&y=2")
    assert f["host_len"] == 11 and f["n_dots_host"] == 1 and f["n_subdomains"] == 0
    assert f["path_len"] == 4 and f["path_depth"] == 2
    assert f["n_equals"] == 2 and f["n_ampersands"] == 1
    assert f["tld_len"] == 3 and f["tld_is_common"] == 1.0 and "com" in COMMON_TLDS


def test_phishing_style_url_triggers_signals():
    f = extract_features(URLS[1])
    assert f["n_suspicious_keywords"] >= 4          # secure, login, verify, account, webscr…
    assert f["n_hyphens_host"] >= 3 and f["tld_is_common"] == 0.0


def test_ip_port_userinfo_punycode_flags():
    assert extract_features(URLS[2])["is_ip"] == 1.0
    assert extract_features(URLS[2])["has_port"] == 1.0
    assert extract_features("http://user@evil.com/")["has_userinfo_at"] == 1.0
    assert extract_features(URLS[3])["has_punycode"] == 1.0


def test_entropy_bounds():
    assert extract_features("aaaa.com")["entropy_host"] < extract_features("a8Xk2zQp.com")["entropy_host"]
    assert extract_features("")["entropy_url"] == 0.0


def test_batch_matches_single_and_is_deterministic():
    df = extract_features_df(URLS)
    assert list(df.columns) == FEATURE_NAMES and len(df) == len(URLS)
    for i, u in enumerate(URLS):
        np.testing.assert_allclose(df.iloc[i].to_numpy(), list(extract_features(u).values()))
    pd_equal = extract_features_df(URLS).equals(df)
    assert pd_equal

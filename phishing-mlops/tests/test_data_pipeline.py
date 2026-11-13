import pandas as pd

from src.common import TARGET
from src.data.clean import clean_dataframe
from src.data.split import group_split, manifest


def _raw():
    return pd.DataFrame({
        "URL": ["https://www.a.com", "https://www.a.com", "http://b.com/x", "ftp://bad.com", "", "https://c.com", "https://c.com",
                "https://d.com/1", "https://d.com/2"],
        "label": [1, 1, 0, 0, 1, 1, 0, 1, 1],
    })


def test_clean_removes_invalid_duplicates_and_conflicts():
    clean, stats = clean_dataframe(_raw())
    assert stats["n_rows_raw"] == 9
    assert stats["removed_invalid_url"] == 2          # ftp:// et chaîne vide
    assert stats["removed_conflicting_labels"] == 2   # c.com avec 2 labels
    assert stats["removed_duplicate_urls"] == 1       # a.com dupliquée
    assert stats["n_rows_clean"] == len(clean) == 4
    assert clean["URL"].is_unique and not clean.isna().any().any()


def test_target_is_inverted_so_phishing_is_positive():
    clean, _ = clean_dataframe(_raw())
    row = clean[clean["URL"] == "http://b.com/x"].iloc[0]
    assert row[TARGET] == 1     # label dataset 0 = phishing -> cible 1
    assert clean[clean["URL"] == "https://www.a.com"].iloc[0][TARGET] == 0


def test_group_is_host_without_www():
    clean, _ = clean_dataframe(_raw())
    assert set(clean["group"]) >= {"a.com", "b.com", "d.com"}
    assert (clean[clean["URL"].str.contains("d.com")]["group"] == "d.com").all()


def test_split_has_no_group_leak_and_is_reproducible():
    n = 3000
    df = pd.DataFrame({"URL": [f"https://h{i % 700}.com/{i}" for i in range(n)],
                       "group": [f"h{i % 700}.com" for i in range(n)],
                       TARGET: [(i % 700) % 2 for i in range(n)]})
    a = group_split(df, 0.15, 0.15, seed=1)
    b = group_split(df, 0.15, 0.15, seed=1)
    m = manifest(*a, seed=1)
    assert m["group_overlap"] == {"train_val": 0, "train_test": 0, "val_test": 0}
    assert m["url_overlap"] == {"train_val": 0, "train_test": 0, "val_test": 0}
    assert sum(len(x) for x in a) == n
    assert all(x.equals(y) for x, y in zip(a, b))
    assert abs(m["splits"]["test"]["share"] - 0.15) < 0.05

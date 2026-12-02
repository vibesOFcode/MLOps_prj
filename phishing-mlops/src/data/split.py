"""Étape 3 — Split train / validation / test, groupé par hôte (pas de fuite de domaine)."""
from __future__ import annotations

import pandas as pd
from sklearn.model_selection import GroupShuffleSplit

from src.common import (
    INTERIM_DIR,
    PROCESSED_DIR,
    REPORTS_DIR,
    TARGET,
    load_params,
    write_json,
)


def group_split(df: pd.DataFrame, val_size: float, test_size: float, seed: int):
    gss = GroupShuffleSplit(n_splits=1, test_size=test_size, random_state=seed)
    trainval_idx, test_idx = next(gss.split(df, groups=df["group"]))
    trainval, test = df.iloc[trainval_idx], df.iloc[test_idx]

    rel_val = val_size / (1.0 - test_size)
    gss2 = GroupShuffleSplit(n_splits=1, test_size=rel_val, random_state=seed + 1)
    tr_idx, val_idx = next(gss2.split(trainval, groups=trainval["group"]))
    return (
        trainval.iloc[tr_idx].reset_index(drop=True),
        trainval.iloc[val_idx].reset_index(drop=True),
        test.reset_index(drop=True),
    )


def manifest(train: pd.DataFrame, val: pd.DataFrame, test: pd.DataFrame, seed: int) -> dict:
    sets = {"train": train, "val": val, "test": test}
    total = sum(len(d) for d in sets.values())
    overall = pd.concat(sets.values())[TARGET].mean()
    g = {k: set(d["group"]) for k, d in sets.items()}
    u = {k: set(d["URL"]) for k, d in sets.items()}
    return {
        "seed": seed,
        "strategy": "GroupShuffleSplit sur l'hôte (sans www.)",
        "overall_phishing_rate": float(overall),
        "splits": {
            k: {
                "n_rows": len(d),
                "share": float(len(d) / total),
                "n_groups": len(g[k]),
                "phishing_rate": float(d[TARGET].mean()),
            }
            for k, d in sets.items()
        },
        "group_overlap": {
            "train_val": len(g["train"] & g["val"]),
            "train_test": len(g["train"] & g["test"]),
            "val_test": len(g["val"] & g["test"]),
        },
        "url_overlap": {
            "train_val": len(u["train"] & u["val"]),
            "train_test": len(u["train"] & u["test"]),
            "val_test": len(u["val"] & u["test"]),
        },
        "max_phishing_rate_deviation": float(max(abs(d[TARGET].mean() - overall) for d in sets.values())),
    }


def main() -> None:
    p = load_params()["split"]
    df = pd.read_csv(INTERIM_DIR / "clean.csv")
    train, val, test = group_split(df, p["val_size"], p["test_size"], p["seed"])
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    for name, d in (("train", train), ("val", val), ("test", test)):
        d.to_csv(PROCESSED_DIR / f"{name}.csv", index=False)
    m = manifest(train, val, test, p["seed"])
    write_json(m, REPORTS_DIR / "data_quality" / "split_manifest.json")
    print({k: v["n_rows"] for k, v in m["splits"].items()}, m["group_overlap"])


if __name__ == "__main__":
    main()

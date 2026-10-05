import numpy as np
import pandas as pd

CITIES = ["delhi", "mumbai", "ranchi", "pune", "kolkata", "chennai"]


def _rows(ids, rng) -> pd.DataFrame:
    n = len(ids)
    return pd.DataFrame({
        "id": ids,
        "name": [f"user_{i}" for i in ids],
        "age": rng.integers(18, 70, n),
        "income": rng.integers(20_000, 150_000, n),
        "city": rng.choice(CITIES, n),
        "signup_date": pd.date_range("2024-01-01", periods=n, freq="h").strftime("%Y-%m-%d").values,
    })


def csv_bytes(df: pd.DataFrame) -> bytes:
    return df.to_csv(index=False).encode()


def make_versions(n: int = 1000, seed: int = 42):
    """Returns ((v1, v2, v3), expected). Expected counts come from the operations
    applied here, NOT from diff_frames, so they are independent ground truth."""
    rng = np.random.default_rng(seed)

    v1 = _rows(np.arange(1, n + 1), rng)
    v1["age"] = v1["age"].astype("Int64")
    null_idx = rng.choice(n, 30, replace=False)
    messy_idx = rng.choice(n, 50, replace=False)
    v1.loc[null_idx, "age"] = pd.NA
    v1.loc[messy_idx, "city"] = v1.loc[messy_idx, "city"].map(lambda s: f"  {s.upper()} ")

    # v1 -> v2: fill null ages, normalize city text, append 20 new rows
    v2 = v1.copy()
    v2["age"] = v2["age"].fillna(int(v1["age"].median())).astype("int64")
    v2["city"] = v2["city"].str.strip().str.lower()
    v2 = pd.concat([v2, _rows(np.arange(n + 1, n + 21), rng)], ignore_index=True)

    # v2 -> v3: drop a column, rename a column, filter rows, edit 50 ages
    v3 = v2.drop(columns=["signup_date"]).rename(columns={"income": "annual_income"})
    deleted_ids = v3.loc[v3["age"] < 21, "id"].tolist()
    v3 = v3[v3["age"] >= 21].reset_index(drop=True)
    edit_pos = rng.choice(len(v3), 50, replace=False)
    v3.loc[edit_pos, "age"] = v3.loc[edit_pos, "age"] + 1

    expected = {
        "v1_v2": {"added": 20, "deleted": 0,
                  "modified": len(set(null_idx.tolist()) | set(messy_idx.tolist())),
                  "column_changes": {"age": 30, "city": 50}, "dtype_changed": ["age"]},
        "v2_v3": {"added": 0, "deleted": len(deleted_ids), "modified": 50,
                  "column_changes": {"age": 50},
                  "columns_removed": ["income", "signup_date"],
                  "columns_added": ["annual_income"],
                  "possible_renames": [{"from": "income", "to": "annual_income"}]},
    }
    return (v1, v2, v3), expected
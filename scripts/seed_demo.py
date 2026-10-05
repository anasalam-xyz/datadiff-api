"""Run with the API up:  uv run python -m scripts.seed_demo"""
import os

import httpx

from app.core.config import get_settings
from scripts.synthetic import csv_bytes, make_versions

BASE = os.environ.get("API_URL", "http://localhost:8000/api/v1")


def main():
    headers = {"X-API-Key": get_settings().api_key, "X-Actor": "seed_demo"}
    dfs, expected = make_versions()
    print(f"API: {BASE}", flush=True)
    try:
        with httpx.Client(base_url=BASE, headers=headers, timeout=180) as c:
            print("creating dataset...", flush=True)
            r = c.post("/datasets", json={
                "name": "Loan Applications (demo)", "primary_key": ["id"],
                "description": "Synthetic demo dataset", "source": "scripts/synthetic.py",
                "license": "CC0", "tags": ["demo", "finance"]})
            if r.status_code == 409:
                print("Demo dataset already exists.", flush=True)
                return
            r.raise_for_status()
            ds = r.json()["id"]

            for i, df in enumerate(dfs, 1):
                print(f"uploading v{i} ({len(df)} rows)...", flush=True)
                c.post(f"/datasets/{ds}/versions",
                       files={"file": (f"loans_v{i}.csv", csv_bytes(df), "text/csv")}).raise_for_status()

            for a, b, key in ((1, 2, "v1_v2"), (2, 3, "v2_v3")):
                s = c.get(f"/datasets/{ds}/diff", params={"from": a, "to": b, "limit": 0}).json()["summary"]
                exp = expected[key]
                for k in ("added", "deleted", "modified"):
                    assert s[k] == exp[k], f"{key} {k}: got {s[k]}, expected {exp[k]}"
                print(f"{key}: OK  {s['added']} added, {s['deleted']} deleted, {s['modified']} modified", flush=True)

            steps = [
                (1, 2, "impute", {"column": "age", "strategy": "median"}, "Filled missing ages with the median"),
                (1, 2, "normalize", {"column": "city", "ops": ["strip", "lower"]}, "Normalized city text"),
                (2, 3, "drop_column", {"column": "signup_date"}, "Dropped signup_date"),
                (2, 3, "rename", {"income": "annual_income"}, "Renamed income to annual_income"),
                (2, 3, "filter", {"rule": "age >= 21"}, "Removed applicants under 21"),
            ]
            for a, b, t, params, desc in steps:
                print(f"logging transformation {t} (v{a} to v{b})...", flush=True)
                c.post(f"/datasets/{ds}/transformations", json={
                    "type": t, "params": params, "description": desc,
                    "from_version": a, "to_version": b}).raise_for_status()
            
            v = c.post(f"/datasets/{ds}/passport/verify").json()
            print(f"dataset {ds} seeded, passport valid={v['valid']}, entries={v['entries_checked']}", flush=True)
    except httpx.HTTPError as e:
        print(f"FAILED: {type(e).__name__}: {e}", flush=True)
        raise SystemExit(1)


if __name__ == "__main__":
    main()

    
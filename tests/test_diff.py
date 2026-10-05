import io

import pandas as pd
import pytest

from app.core.diff import diff_frames
from scripts.synthetic import csv_bytes, make_versions

API = "/api/v1"


def roundtrip(df):
    """Read back from CSV, exactly like the server does."""
    return pd.read_csv(io.BytesIO(csv_bytes(df)))


@pytest.fixture(scope="module")
def synth():
    dfs, expected = make_versions()
    return [roundtrip(d) for d in dfs], expected


def test_v1_to_v2_matches_ground_truth(synth):
    (v1, v2, _), exp = synth
    exp = exp["v1_v2"]
    d = diff_frames(v1, v2, ["id"], limit=1000)
    s = d["summary"]
    assert (s["added"], s["deleted"], s["modified"]) == (exp["added"], exp["deleted"], exp["modified"])
    assert s["unchanged"] == 1000 - exp["modified"]
    assert d["column_changes"] == exp["column_changes"]
    assert [x["column"] for x in d["schema_diff"]["dtype_changed"]] == exp["dtype_changed"]
    assert len(d["rows"]["added"]) == exp["added"]


def test_v2_to_v3_matches_ground_truth(synth):
    (_, v2, v3), exp = synth
    exp = exp["v2_v3"]
    d = diff_frames(v2, v3, ["id"], limit=1000)
    s = d["summary"]
    assert (s["added"], s["deleted"], s["modified"]) == (exp["added"], exp["deleted"], exp["modified"])
    assert d["column_changes"] == exp["column_changes"]
    sd = d["schema_diff"]
    assert set(sd["columns_removed"]) == set(exp["columns_removed"])
    assert sd["columns_added"] == exp["columns_added"]
    assert sd["possible_renames"] == exp["possible_renames"]
    ch = d["rows"]["modified"][0]["changes"][0]
    assert ch["column"] == "age" and int(ch["new"]) == int(ch["old"]) + 1


def test_pagination_caps_rows_but_not_counts(synth):
    (v1, v2, _), exp = synth
    d = diff_frames(v1, v2, ["id"], limit=5, offset=0)
    assert len(d["rows"]["modified"]) == 5
    assert d["summary"]["modified"] == exp["v1_v2"]["modified"]
    d0 = diff_frames(v1, v2, ["id"], limit=0)
    assert d0["rows"] == {"added": [], "deleted": [], "modified": []}


def test_int_vs_float_and_nulls_are_not_changes():
    a = pd.DataFrame({"id": [1, 2], "x": [30.0, 5.0], "y": [None, "a"]})
    b = pd.DataFrame({"id": [1, 2], "x": [30, 5], "y": [None, "a"]})
    d = diff_frames(a, b, ["id"])
    assert d["summary"]["modified"] == 0
    assert d["schema_diff"]["dtype_changed"][0]["column"] == "x"


def test_composite_primary_key():
    a = pd.DataFrame({"a": [1, 1, 2], "b": ["x", "y", "x"], "v": [1, 2, 3]})
    b = pd.DataFrame({"a": [1, 1, 3], "b": ["x", "y", "x"], "v": [1, 9, 3]})
    d = diff_frames(a, b, ["a", "b"])
    assert (d["summary"]["added"], d["summary"]["deleted"], d["summary"]["modified"]) == (1, 1, 1)
    assert d["rows"]["modified"][0]["key"] == {"a": "1", "b": "y"}
    assert d["rows"]["modified"][0]["changes"] == [{"column": "v", "old": "2", "new": "9"}]


def test_no_primary_key_uses_row_hash_mode():
    a = pd.DataFrame({"id": [1, 2, 2], "n": ["a", "b", "b"]})
    b = pd.DataFrame({"id": [2, 3], "n": ["b", "c"]})
    d = diff_frames(a, b, [], limit=10)
    s = d["summary"]
    assert s["mode"] == "row_hash" and s["modified"] is None
    assert (s["added"], s["deleted"], s["unchanged"]) == (1, 2, 1)
    assert d["rows"]["added"] == [{"id": "3", "n": "c"}]
    assert d["warnings"]


def test_missing_pk_in_new_version_falls_back():
    a = pd.DataFrame({"id": [1, 2], "n": ["a", "b"]})
    b = pd.DataFrame({"n": ["a", "b"]})
    d = diff_frames(a, b, ["id"])
    assert d["mode"] == "row_hash" and d["warnings"]


def _upload(client, ds, content):
    r = client.post(f"{API}/datasets/{ds}/versions",
                    files={"file": ("d.csv", content, "text/csv")})
    assert r.status_code == 201, r.text


def test_diff_endpoint_and_passport_records_diff(client):
    ds = client.post(f"{API}/datasets", json={"name": "d", "primary_key": ["id"]}).json()["id"]
    _upload(client, ds, b"id,name,age\n1,A,30\n2,B,25\n3,C,41\n")
    _upload(client, ds, b"id,name,age\n1,A,30\n2,B,26\n4,D,19\n")

    d = client.get(f"{API}/datasets/{ds}/diff", params={"from": 1, "to": 2}).json()
    assert (d["summary"]["added"], d["summary"]["deleted"], d["summary"]["modified"]) == (1, 1, 1)
    assert d["rows"]["modified"][0]["changes"] == [{"column": "age", "old": "25", "new": "26"}]

    d0 = client.get(f"{API}/datasets/{ds}/diff", params={"from": 1, "to": 2, "limit": 0}).json()
    assert d0["rows"]["added"] == [] and d0["summary"]["added"] == 1

    assert client.get(f"{API}/datasets/{ds}/diff", params={"from": 1, "to": 9}).status_code == 404

    entries = client.get(f"{API}/datasets/{ds}/passport").json()
    rec = entries[2]["payload"]["diff_vs_previous"]  # seq 3 = v2 upload
    assert (rec["added"], rec["deleted"], rec["modified"], rec["from_version"]) == (1, 1, 1, 1)
    assert client.post(f"{API}/datasets/{ds}/passport/verify").json()["valid"]
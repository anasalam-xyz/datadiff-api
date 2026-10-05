from scripts.verify_passport import verify

API = "/api/v1"


def two_versions(client) -> int:
    ds = client.post(f"{API}/datasets", json={"name": "t", "primary_key": ["id"]}).json()["id"]
    for content in (b"id,age\n1,30\n2,25\n", b"id,age\n1,30\n2,26\n"):
        r = client.post(f"{API}/datasets/{ds}/versions",
                        files={"file": ("d.csv", content, "text/csv")})
        assert r.status_code == 201
    return ds


def log(client, ds, **over):
    body = {"type": "dedup", "params": {"subset": ["id"]}, "description": "x",
            "from_version": 1, "to_version": 2, **over}
    return client.post(f"{API}/datasets/{ds}/transformations", json=body)


def test_transformation_adds_chained_entry(client):
    ds = two_versions(client)
    r = log(client, ds)
    assert r.status_code == 201
    t = r.json()
    assert (t["from_version"], t["to_version"], t["type"]) == (1, 2, "dedup")

    last = client.get(f"{API}/datasets/{ds}/passport").json()[-1]
    assert last["entry_type"] == "TRANSFORMATION" and last["transformation_id"] == t["id"]
    assert last["payload"]["from_version"] == 1 and last["payload"]["to_version"] == 2
    assert client.post(f"{API}/datasets/{ds}/passport/verify").json()["valid"]

    listed = client.get(f"{API}/datasets/{ds}/transformations").json()
    assert [x["id"] for x in listed] == [t["id"]]


def test_unknown_version_404_and_same_version_400(client):
    ds = two_versions(client)
    assert log(client, ds, to_version=9).status_code == 404
    assert log(client, ds, from_version=2, to_version=2).status_code == 400
    assert len(client.get(f"{API}/datasets/{ds}/passport").json()) == 3  # nothing was appended


def test_export_verifies_offline(client):
    ds = two_versions(client)
    log(client, ds)
    data = client.get(f"{API}/datasets/{ds}/passport/export").json()
    assert data["verification"]["valid"]
    assert all(e["created_at"].endswith("+00:00") for e in data["entries"])
    r = verify(data)
    assert r["valid"] and r["entries_checked"] == len(data["entries"]) == 4


def test_edited_export_fails_offline(client):
    ds = two_versions(client)
    data = client.get(f"{API}/datasets/{ds}/passport/export").json()
    data["entries"][1]["payload"]["row_count"] = 999
    r = verify(data)
    assert not r["valid"] and r["first_broken_seq"] == 2


def test_export_version_hash_mismatch_detected(client):
    ds = two_versions(client)
    data = client.get(f"{API}/datasets/{ds}/passport/export").json()
    data["versions"][0]["file_sha256"] = "0" * 64
    r = verify(data)
    assert not r["valid"] and r["problems"]
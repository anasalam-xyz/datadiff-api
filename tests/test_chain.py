from app.models import DatasetVersion, PassportEntry, VersionFile
from app.models import DatasetVersion, PassportEntry

API = "/api/v1"
CSV1 = b"id,name,age\n1,A,30\n2,B,25\n3,C,41\n"
CSV2 = b"id,name,age\n1,A,30\n2,B,26\n4,D,19\n"
CSV3 = b"id,name,age\n1,A,30\n4,D,19\n"


def make_dataset(client, pk=("id",)) -> int:
    r = client.post(f"{API}/datasets", json={"name": "t", "primary_key": list(pk)})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def upload(client, ds, content, name="d.csv"):
    return client.post(f"{API}/datasets/{ds}/versions",
                       files={"file": (name, content, "text/csv")})


def verify(client, ds):
    return client.post(f"{API}/datasets/{ds}/passport/verify").json()


def three_versions(client) -> int:
    ds = make_dataset(client)
    for c in (CSV1, CSV2, CSV3):
        assert upload(client, ds, c).status_code == 201
    return ds


def test_chain_valid_after_three_versions(client):
    ds = three_versions(client)
    entries = client.get(f"{API}/datasets/{ds}/passport").json()
    assert [e["seq"] for e in entries] == [1, 2, 3, 4]  # CREATED + 3 versions
    assert entries[0]["prev_hash"] == "0" * 64
    for prev, cur in zip(entries, entries[1:]):
        assert cur["prev_hash"] == prev["entry_hash"]
    r = verify(client, ds)
    assert r["valid"] and r["entries_checked"] == 4 and not r["file_mismatches"]


def test_edited_entry_detected(client, Session):
    ds = three_versions(client)
    with Session() as db:
        e = db.query(PassportEntry).filter_by(dataset_id=ds, seq=2).one()
        e.payload = {**e.payload, "row_count": 999}
        db.commit()
    r = verify(client, ds)
    assert not r["valid"] and r["first_broken_seq"] == 2


def test_deleted_entry_detected(client, Session):
    ds = three_versions(client)
    with Session() as db:
        db.query(PassportEntry).filter_by(dataset_id=ds, seq=3).delete()
        db.commit()
    r = verify(client, ds)
    assert not r["valid"] and r["first_broken_seq"] == 4


def test_modified_file_detected(client, Session):
    ds = three_versions(client)
    with Session() as db:
        v = db.query(DatasetVersion).filter_by(dataset_id=ds, version_no=1).one()
        f = db.get(VersionFile, v.id)
        f.content = f.content + b"9,Z,99\n"
        db.commit()
    r = verify(client, ds)
    assert not r["valid"]
    assert r["first_broken_seq"] is None  # the chain itself is intact
    assert r["file_mismatches"][0]["version_no"] == 1


def test_duplicate_primary_key_rejected_and_nothing_stored(client, Session):
    ds = make_dataset(client)
    r = upload(client, ds, b"id,name\n1,A\n1,B\n")
    assert r.status_code == 422
    with Session() as db:
        assert db.query(DatasetVersion).count() == 0
        assert db.query(VersionFile).count() == 0
    entries = client.get(f"{API}/datasets/{ds}/passport").json()
    assert len(entries) == 1 and verify(client, ds)["valid"]

def test_deleted_file_row_reported_missing(client, Session):
    ds = three_versions(client)
    with Session() as db:
        db.query(VersionFile).delete()
        db.commit()
    r = verify(client, ds)
    assert not r["valid"] and len(r["file_mismatches"]) == 3
    assert r["file_mismatches"][0]["actual"] == "FILE MISSING"

def test_unsupported_file_type_rejected(client):
    ds = make_dataset(client)
    assert upload(client, ds, b"hello", name="notes.txt").status_code == 422


def test_identical_reupload_has_same_file_hash(client):
    ds = make_dataset(client)
    a = upload(client, ds, CSV1).json()
    b = upload(client, ds, CSV1).json()
    assert a["file_sha256"] == b["file_sha256"] and b["version_no"] == 2
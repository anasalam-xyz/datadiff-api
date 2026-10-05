from scripts.tamper_demo import (
    restore_all,
    tamper_delete,
    tamper_entry,
    tamper_file,
)
from app.crud.passport import verify_chain

API = "/api/v1"
CSV1 = b"id,name,age\n1,A,30\n2,B,25\n3,C,41\n"
CSV2 = b"id,name,age\n1,A,30\n2,B,26\n4,D,19\n"


def make_dataset(client) -> int:
    ds = client.post(f"{API}/datasets", json={"name": "tamper_test_ds", "primary_key": ["id"]}).json()["id"]
    for c in (CSV1, CSV2):
        assert client.post(f"{API}/datasets/{ds}/versions",
                           files={"file": ("d.csv", c, "text/csv")}).status_code == 201
    return ds


def test_tamper_demo_file_cycle(client, Session):
    ds = make_dataset(client)
    with Session() as db:
        assert verify_chain(db, ds)["valid"]

    # Tamper file
    assert tamper_file(ds, version_no=1, session_factory=Session)
    with Session() as db:
        r = verify_chain(db, ds)
        assert not r["valid"]
        assert len(r["file_mismatches"]) == 1
        assert r["file_mismatches"][0]["version_no"] == 1

    # Restore
    assert restore_all(ds, session_factory=Session)
    with Session() as db:
        assert verify_chain(db, ds)["valid"]


def test_tamper_demo_entry_cycle(client, Session):
    ds = make_dataset(client)
    with Session() as db:
        assert verify_chain(db, ds)["valid"]

    # Tamper entry seq 2
    assert tamper_entry(ds, seq=2, session_factory=Session)
    with Session() as db:
        r = verify_chain(db, ds)
        assert not r["valid"]
        assert r["first_broken_seq"] == 2

    # Restore
    assert restore_all(ds, session_factory=Session)
    with Session() as db:
        assert verify_chain(db, ds)["valid"]


def test_tamper_demo_delete_cycle(client, Session):
    ds = make_dataset(client)
    with Session() as db:
        assert verify_chain(db, ds)["valid"]

    # Delete entry seq 2
    assert tamper_delete(ds, seq=2, session_factory=Session)
    with Session() as db:
        r = verify_chain(db, ds)
        assert not r["valid"]
        assert r["first_broken_seq"] is not None

    # Restore
    assert restore_all(ds, session_factory=Session)
    with Session() as db:
        assert verify_chain(db, ds)["valid"]

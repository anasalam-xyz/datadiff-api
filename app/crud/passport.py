from datetime import datetime, timezone
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.hashing import GENESIS_HASH, compute_entry_hash, sha256_hex
from app.models import Dataset, DatasetVersion, PassportEntry, VersionFile


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def _hash_fields(*, dataset_id, seq, entry_type, version_id, transformation_id,
                 payload, actor_type, actor_label, created_at, prev_hash) -> dict:
    return {
        "dataset_id": dataset_id, "seq": seq, "entry_type": entry_type,
        "version_id": version_id, "transformation_id": transformation_id,
        "payload": payload, "actor_type": actor_type, "actor_label": actor_label,
        "created_at": _iso(created_at), "prev_hash": prev_hash,
    }


def _fields_from_entry(e: PassportEntry) -> dict:
    return _hash_fields(
        dataset_id=e.dataset_id, seq=e.seq, entry_type=e.entry_type,
        version_id=e.version_id, transformation_id=e.transformation_id,
        payload=e.payload, actor_type=e.actor_type, actor_label=e.actor_label,
        created_at=e.created_at, prev_hash=e.prev_hash,
    )


def append_entry(db: Session, dataset_id: int, entry_type: str, payload: dict | None = None,
                 *, actor_type: str = "user", actor_label: str = "anonymous",
                 version_id: int | None = None, transformation_id: int | None = None) -> PassportEntry:
    """Caller commits, so the entry lands in the same transaction as the change it records."""
    # Lock the dataset row so concurrent appends can't claim the same seq.
    db.execute(select(Dataset.id).where(Dataset.id == dataset_id).with_for_update()).scalar_one()

    last = db.execute(
        select(PassportEntry).where(PassportEntry.dataset_id == dataset_id)
        .order_by(PassportEntry.seq.desc()).limit(1)
    ).scalar_one_or_none()

    seq = 1 if last is None else last.seq + 1
    prev_hash = GENESIS_HASH if last is None else last.entry_hash
    created_at = datetime.now(timezone.utc)
    payload = payload or {}

    fields = _hash_fields(
        dataset_id=dataset_id, seq=seq, entry_type=entry_type, version_id=version_id,
        transformation_id=transformation_id, payload=payload, actor_type=actor_type,
        actor_label=actor_label, created_at=created_at, prev_hash=prev_hash,
    )
    entry = PassportEntry(
        dataset_id=dataset_id, seq=seq, entry_type=entry_type, version_id=version_id,
        transformation_id=transformation_id, payload=payload, actor_type=actor_type,
        actor_label=actor_label, created_at=created_at, prev_hash=prev_hash,
        entry_hash=compute_entry_hash(fields),
    )
    db.add(entry)
    db.flush()
    return entry


def verify_chain(db: Session, dataset_id: int) -> dict:
    entries = db.execute(
        select(PassportEntry).where(PassportEntry.dataset_id == dataset_id)
        .order_by(PassportEntry.seq)
    ).scalars().all()

    result = {"valid": True, "entries_checked": 0, "first_broken_seq": None,
              "reason": None, "file_mismatches": []}

    expected_prev, expected_seq = GENESIS_HASH, 1
    for e in entries:
        problem = None
        if e.seq != expected_seq:
            problem = f"sequence gap: expected {expected_seq}, found {e.seq}"
        elif e.prev_hash != expected_prev:
            problem = "prev_hash does not match previous entry"
        elif compute_entry_hash(_fields_from_entry(e)) != e.entry_hash:
            problem = "entry content does not match its hash"
        if problem:
            result.update(valid=False, first_broken_seq=e.seq, reason=problem)
            break
        result["entries_checked"] += 1
        expected_prev, expected_seq = e.entry_hash, e.seq + 1

    versions = db.execute(
        select(DatasetVersion).where(DatasetVersion.dataset_id == dataset_id)
        .order_by(DatasetVersion.version_no)
    ).scalars().all()

    files = db.execute(
        select(VersionFile.version_id, VersionFile.content)
        .where(VersionFile.version_id.in_([v.id for v in versions]))
    ).all() if versions else []
    hashes = {version_id: sha256_hex(content) for version_id, content in files}

    for v in versions:
        actual = hashes.get(v.id)
        if actual != v.file_sha256:
            result["valid"] = False
            result["file_mismatches"].append(
                {"version_no": v.version_no, "expected": v.file_sha256,
                 "actual": actual or "FILE MISSING"})
    return result

def entry_to_export(e: PassportEntry) -> dict:
    return {**_fields_from_entry(e), "entry_hash": e.entry_hash}

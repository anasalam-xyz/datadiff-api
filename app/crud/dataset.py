from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, ConflictError, IngestError, NotFoundError
from app.core.ingest import ALLOWED_EXT, infer_schema, load_dataframe_bytes, validate_primary_key
from app.core.diff import diff_frames
from app.core.hashing import sha256_hex
from app.crud.files import load_version_frame, save_file
from app.crud.passport import append_entry
from app.models import Dataset, DatasetVersion
from app.schemas.dataset import DatasetCreate


def get_dataset(db: Session, dataset_id: int) -> Dataset:
    ds = db.get(Dataset, dataset_id)
    if not ds:
        raise NotFoundError(f"Dataset {dataset_id} not found")
    return ds


def list_datasets(db: Session) -> list[Dataset]:
    return list(db.execute(select(Dataset).order_by(Dataset.created_at.desc())).scalars())


def create_dataset(db: Session, data: DatasetCreate, actor_label: str) -> Dataset:
    if db.execute(select(Dataset.id).where(Dataset.name == data.name)).first():
        raise ConflictError(f"A dataset named '{data.name}' already exists")
    ds = Dataset(**data.model_dump())
    db.add(ds)
    db.flush()
    append_entry(db, ds.id, "CREATED",
                 {"name": ds.name, "primary_key": ds.primary_key},
                 actor_label=actor_label)
    db.commit()
    return ds


def list_versions(db: Session, dataset_id: int) -> list[DatasetVersion]:
    get_dataset(db, dataset_id)
    return list(db.execute(
        select(DatasetVersion).where(DatasetVersion.dataset_id == dataset_id)
        .order_by(DatasetVersion.version_no)).scalars())


def get_version(db: Session, dataset_id: int, version_no: int) -> DatasetVersion:
    v = db.execute(select(DatasetVersion).where(
        DatasetVersion.dataset_id == dataset_id,
        DatasetVersion.version_no == version_no)).scalar_one_or_none()
    if not v:
        raise NotFoundError(f"Version {version_no} not found")
    return v


def _diff_summary(db: Session, prev: DatasetVersion, df, pk: list[str]) -> dict:
    try:
        prev_df = load_version_frame(db, prev)
    except AppError:
        return {"error": "previous version file unavailable", "from_version": prev.version_no}
    s = diff_frames(prev_df, df, pk, limit=0)["summary"]
    keys = ("mode", "added", "deleted", "modified", "unchanged",
            "columns_added", "columns_removed", "columns_dtype_changed")
    return {"from_version": prev.version_no, **{k: s[k] for k in keys}}


def create_version(db: Session, dataset_id: int, filename: str, content: bytes,
                   actor_label: str) -> DatasetVersion:
    settings = get_settings()
    if len(content) > settings.max_upload_bytes:
        raise IngestError(f"File exceeds {settings.max_upload_mb} MB limit")
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXT:
        raise IngestError(f"Unsupported file type '{ext}'. Use CSV, JSON or JSONL.")

    # Lock the dataset row: serializes concurrent uploads (version_no + chain seq).
    ds = db.execute(select(Dataset).where(Dataset.id == dataset_id)
                    .with_for_update()).scalar_one_or_none()
    if not ds:
        raise NotFoundError(f"Dataset {dataset_id} not found")

    try:
        df = load_dataframe_bytes(content, ext)           # parse before storing anything
        validate_primary_key(df, ds.primary_key)

        last = db.execute(
            select(DatasetVersion).where(DatasetVersion.dataset_id == dataset_id)
            .order_by(DatasetVersion.version_no.desc()).limit(1)).scalar_one_or_none()
        version_no = 1 if last is None else last.version_no + 1
        sha = sha256_hex(content)

        v = DatasetVersion(
            dataset_id=dataset_id, version_no=version_no,
            parent_version_id=last.id if last else None,
            file_path=f"db://{dataset_id}/v{version_no}/{filename}",
            file_name=filename, file_size=len(content), file_sha256=sha,
            row_count=int(len(df)), column_count=int(len(df.columns)),
            schema_json=infer_schema(df), created_by=actor_label)
        db.add(v)
        db.flush()
        save_file(db, v.id, content)

        payload = {"version_no": version_no, "file_name": filename, "file_sha256": sha,
                   "file_size": len(content), "row_count": int(len(df)),
                   "column_count": int(len(df.columns))}
        if last is not None:
            payload["diff_vs_previous"] = _diff_summary(db, last, df, ds.primary_key)
        append_entry(db, dataset_id, "VERSION_ADDED", payload,
                     actor_label=actor_label, version_id=v.id)
        db.commit()
        return v
    except Exception:
        db.rollback()          # nothing was written outside the transaction, so no cleanup
        raise

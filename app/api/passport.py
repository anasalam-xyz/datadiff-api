from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.crud.dataset import get_dataset
from app.crud.passport import verify_chain
from app.db.session import get_db
from app.models import PassportEntry
from app.schemas.passport import PassportEntryOut, VerifyOut

from fastapi.responses import JSONResponse

from app.crud.dataset import list_versions
from app.crud.passport import entry_to_export, verify_chain
from app.schemas.dataset import DatasetOut
from datetime import datetime, timezone

router = APIRouter(prefix="/datasets/{dataset_id}/passport", tags=["passport"])


@router.get("", response_model=list[PassportEntryOut])
def entries(dataset_id: int, type: str | None = None, db: Session = Depends(get_db)):
    get_dataset(db, dataset_id)
    q = select(PassportEntry).where(PassportEntry.dataset_id == dataset_id)
    if type:
        q = q.where(PassportEntry.entry_type == type)
    return list(db.execute(q.order_by(PassportEntry.seq)).scalars())


@router.post("/verify", response_model=VerifyOut)
def verify(dataset_id: int, db: Session = Depends(get_db)):
    get_dataset(db, dataset_id)
    return verify_chain(db, dataset_id)

@router.get("/export")
def export(dataset_id: int, db: Session = Depends(get_db)):
    ds = get_dataset(db, dataset_id)
    entries = db.execute(select(PassportEntry).where(PassportEntry.dataset_id == dataset_id)
                         .order_by(PassportEntry.seq)).scalars().all()
    body = {
        "format_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "hash_algorithm": "sha256",
        "chain_rule": "entry_hash = sha256(canonical_json(entry fields except entry_hash)); "
                      "canonical_json = sorted keys, separators (',',':'), ensure_ascii=False",
        "dataset": DatasetOut.model_validate(ds).model_dump(mode="json"),
        "versions": [{"version_no": v.version_no, "file_name": v.file_name,
                      "file_sha256": v.file_sha256, "row_count": v.row_count,
                      "column_count": v.column_count, "created_by": v.created_by,
                      "created_at": v.created_at.isoformat()}
                     for v in list_versions(db, dataset_id)],
        "entries": [entry_to_export(e) for e in entries],
        "verification": verify_chain(db, dataset_id),
    }
    return JSONResponse(content=body, headers={
        "Content-Disposition": f'attachment; filename="passport_{dataset_id}.json"'})
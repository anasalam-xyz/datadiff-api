from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.diff import diff_frames
from app.core.ingest import load_dataframe
from app.crud import dataset as crud
from app.db.session import get_db
from app.schemas.diff import DiffOut

router = APIRouter(prefix="/datasets/{dataset_id}", tags=["diff"])


@router.get("/diff", response_model=DiffOut)
def diff(dataset_id: int,
         from_version: int = Query(alias="from"),
         to_version: int = Query(alias="to"),
         limit: int = Query(100, ge=0, le=1000),
         offset: int = Query(0, ge=0),
         db: Session = Depends(get_db)):
    ds = crud.get_dataset(db, dataset_id)
    va = crud.get_version(db, dataset_id, from_version)
    vb = crud.get_version(db, dataset_id, to_version)
    result = diff_frames(load_dataframe(va.file_path), load_dataframe(vb.file_path),
                         ds.primary_key, limit, offset)
    return DiffOut(from_version=from_version, to_version=to_version, **result)
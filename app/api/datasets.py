from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy.orm import Session
from sqlalchemy import func, select

from app.api.deps import get_actor
from app.crud import dataset as crud
from app.db.session import get_db
from app.schemas.dataset import DatasetCreate, DatasetOut, VersionOut, LatestVersion
from app.models.dataset import Dataset, DatasetVersion
from app.crud.files import load_version_frame

router = APIRouter(prefix="/datasets", tags=["datasets"])


@router.post("", response_model=DatasetOut, status_code=201)
def create(data: DatasetCreate, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    return crud.create_dataset(db, data, actor)


@router.get("", response_model=list[DatasetOut])
def list_all(db: Session = Depends(get_db)):
    return crud.list_datasets(db)


@router.get("/{dataset_id}", response_model=DatasetOut)
def detail(dataset_id: int, db: Session = Depends(get_db)):
    return crud.get_dataset(db, dataset_id)


@router.post("/{dataset_id}/versions", response_model=VersionOut, status_code=201)
def upload_version(dataset_id: int, file: UploadFile = File(...),
                   db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    # Plain `def`: FastAPI runs it in a threadpool, so blocking pandas/DB calls are fine.
    return crud.create_version(db, dataset_id, file.filename or "upload.csv",
                               file.file.read(), actor)


@router.get("/{dataset_id}/versions", response_model=list[VersionOut])
def versions(dataset_id: int, db: Session = Depends(get_db)):
    return crud.list_versions(db, dataset_id)


@router.get("/{dataset_id}/versions/{version_no}", response_model=VersionOut)
def version_detail(dataset_id: int, version_no: int, db: Session = Depends(get_db)):
    return crud.get_version(db, dataset_id, version_no)


@router.get("/{dataset_id}/versions/{version_no}/preview")
def preview(dataset_id: int, version_no: int, limit: int = 50, db: Session = Depends(get_db)):
    v = crud.get_version(db, dataset_id, version_no)
    df = load_version_frame(db, v).head(min(limit, 500))
    rows = df.astype(object).where(df.notna(), None).to_dict("records")
    return {"columns": list(df.columns), "rows": rows}

def _dataset_out(db: Session, d: Dataset) -> DatasetOut:
    out = DatasetOut.model_validate(d)
    latest = db.scalars(
        select(DatasetVersion)
        .where(DatasetVersion.dataset_id == d.id)
        .order_by(DatasetVersion.version_no.desc())
        .limit(1)
    ).first()
    out.latest_version = LatestVersion.model_validate(latest) if latest else None
    out.version_count = db.scalar(
        select(func.count()).select_from(DatasetVersion).where(DatasetVersion.dataset_id == d.id)
    ) or 0
    return out
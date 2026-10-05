from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_actor
from app.crud import transformation as crud
from app.db.session import get_db
from app.schemas.transformation import TransformationCreate, TransformationOut

router = APIRouter(prefix="/datasets/{dataset_id}/transformations", tags=["transformations"])


@router.post("", response_model=TransformationOut, status_code=201)
def create(dataset_id: int, data: TransformationCreate,
           db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    return crud.create_transformation(db, dataset_id, data, actor)


@router.get("", response_model=list[TransformationOut])
def list_all(dataset_id: int, db: Session = Depends(get_db)):
    return crud.list_transformations(db, dataset_id)
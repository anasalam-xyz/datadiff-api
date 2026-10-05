from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.crud.dataset import get_dataset, get_version
from app.crud.passport import append_entry
from app.models import DatasetVersion, Transformation
from app.schemas.transformation import TransformationCreate, TransformationOut


def _out(t: Transformation, vno: dict[int, int]) -> TransformationOut:
    return TransformationOut(
        id=t.id, dataset_id=t.dataset_id, type=t.type, params=t.params,
        description=t.description, from_version=vno.get(t.from_version_id),
        to_version=vno.get(t.to_version_id), actor_label=t.actor_label,
        created_at=t.created_at)


def _version_map(db: Session, dataset_id: int) -> dict[int, int]:
    rows = db.execute(select(DatasetVersion.id, DatasetVersion.version_no)
                      .where(DatasetVersion.dataset_id == dataset_id)).all()
    return {i: n for i, n in rows}


def create_transformation(db: Session, dataset_id: int, data: TransformationCreate,
                          actor_label: str) -> TransformationOut:
    get_dataset(db, dataset_id)
    va = get_version(db, dataset_id, data.from_version)
    vb = get_version(db, dataset_id, data.to_version)
    if va.id == vb.id:
        raise AppError("from_version and to_version must be different")

    t = Transformation(dataset_id=dataset_id, from_version_id=va.id, to_version_id=vb.id,
                       type=data.type, params=data.params, description=data.description,
                       actor_label=actor_label)
    db.add(t)
    db.flush()
    append_entry(
        db, dataset_id, "TRANSFORMATION",
        {"type": data.type, "params": data.params, "description": data.description,
         "from_version": data.from_version, "to_version": data.to_version},
        actor_label=actor_label, version_id=vb.id, transformation_id=t.id)
    db.commit()
    return _out(t, {va.id: va.version_no, vb.id: vb.version_no})


def list_transformations(db: Session, dataset_id: int) -> list[TransformationOut]:
    get_dataset(db, dataset_id)
    vno = _version_map(db, dataset_id)
    rows = db.execute(select(Transformation).where(Transformation.dataset_id == dataset_id)
                      .order_by(Transformation.id)).scalars()
    return [_out(t, vno) for t in rows]
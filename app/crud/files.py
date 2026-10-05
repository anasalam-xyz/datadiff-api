from pathlib import Path

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.core.ingest import load_dataframe_bytes
from app.models import DatasetVersion, VersionFile


def save_file(db: Session, version_id: int, content: bytes) -> None:
    db.add(VersionFile(version_id=version_id, content=content))
    db.flush()


def load_version_frame(db: Session, v: DatasetVersion) -> pd.DataFrame:
    content = db.execute(select(VersionFile.content)
                         .where(VersionFile.version_id == v.id)).scalar_one_or_none()
    if content is None:
        raise NotFoundError(f"Stored file for version {v.version_no} is missing")
    return load_dataframe_bytes(content, Path(v.file_name).suffix)
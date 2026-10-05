from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class TransformationCreate(BaseModel):
    type: str = Field(min_length=1, max_length=50)  # dedup, normalize, filter, impute, drop_column, rename, join, custom
    params: dict[str, Any] = {}
    description: str | None = None
    from_version: int = Field(ge=1)   # version_no
    to_version: int = Field(ge=1)     # version_no


class TransformationOut(BaseModel):
    id: int
    dataset_id: int
    type: str
    params: dict[str, Any]
    description: str | None
    from_version: int | None
    to_version: int | None
    actor_label: str
    created_at: datetime
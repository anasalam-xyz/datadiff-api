from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

class LatestVersion(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    version_no: int
    row_count: int
    column_count: int
    created_at: datetime


class DatasetCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = None
    source: str | None = None
    license: str | None = None
    tags: list[str] = []
    primary_key: list[str] = []


class DatasetOut(DatasetCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime
    latest_version: LatestVersion | None = None


class VersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    dataset_id: int
    version_no: int
    parent_version_id: int | None
    file_name: str
    file_size: int
    file_sha256: str
    row_count: int
    column_count: int
    columns_schema: list[dict] = Field(validation_alias="schema_json")
    created_by: str
    created_at: datetime
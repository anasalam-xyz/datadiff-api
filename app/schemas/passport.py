from datetime import datetime

from pydantic import BaseModel, ConfigDict


class PassportEntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    dataset_id: int
    seq: int
    entry_type: str
    version_id: int | None
    transformation_id: int | None
    payload: dict
    actor_type: str
    actor_label: str
    created_at: datetime
    prev_hash: str
    entry_hash: str


class FileMismatch(BaseModel):
    version_no: int
    expected: str
    actual: str


class VerifyOut(BaseModel):
    valid: bool
    entries_checked: int
    first_broken_seq: int | None
    reason: str | None
    file_mismatches: list[FileMismatch]
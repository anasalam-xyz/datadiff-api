from typing import Any

from pydantic import BaseModel


class DiffOut(BaseModel):
    from_version: int
    to_version: int
    mode: str
    summary: dict[str, Any]
    schema_diff: dict[str, Any]
    rows: dict[str, list[dict[str, Any]]]
    column_changes: dict[str, int]
    warnings: list[str]
    page: dict[str, int]
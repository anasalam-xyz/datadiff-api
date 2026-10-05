from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.dataset import utcnow


class Transformation(Base):
    __tablename__ = "transformations"

    id: Mapped[int] = mapped_column(primary_key=True)
    dataset_id: Mapped[int] = mapped_column(ForeignKey("datasets.id"), index=True)
    from_version_id: Mapped[int | None] = mapped_column(ForeignKey("dataset_versions.id"))
    to_version_id: Mapped[int | None] = mapped_column(ForeignKey("dataset_versions.id"))
    type: Mapped[str] = mapped_column(String(50))
    params: Mapped[dict] = mapped_column(JSONB, default=dict)
    description: Mapped[str | None] = mapped_column(Text)
    actor_label: Mapped[str] = mapped_column(String(100), default="system")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PassportEntry(Base):
    __tablename__ = "passport_entries"
    __table_args__ = (UniqueConstraint("dataset_id", "seq"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    dataset_id: Mapped[int] = mapped_column(ForeignKey("datasets.id"), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    entry_type: Mapped[str] = mapped_column(String(30))
    version_id: Mapped[int | None] = mapped_column(ForeignKey("dataset_versions.id"))
    transformation_id: Mapped[int | None] = mapped_column(ForeignKey("transformations.id"))
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    actor_type: Mapped[str] = mapped_column(String(20))  # user | system
    actor_label: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    prev_hash: Mapped[str] = mapped_column(String(64))
    entry_hash: Mapped[str] = mapped_column(String(64))
from datetime import datetime
from uuid import UUID
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.core.models import Base, RecordMixin


class RecipeImport(RecordMixin, Base):
    __tablename__ = 'imports'
    household_id: Mapped[UUID] = mapped_column(ForeignKey('households.id'))
    actor_id: Mapped[UUID] = mapped_column(ForeignKey('users.id'))
    file_digest: Mapped[str] = mapped_column(String(64))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20))
    counts: Mapped[dict] = mapped_column(JSONB, default=dict)
    __table_args__ = (UniqueConstraint('household_id','id',name='uq_import_household_id'),
                      CheckConstraint("status IN ('running','completed','partial','failed')",name='import_status'))


class ImportItem(RecordMixin, Base):
    __tablename__ = 'import_items'
    household_id: Mapped[UUID] = mapped_column()
    import_id: Mapped[UUID] = mapped_column()
    entry_index: Mapped[int] = mapped_column(Integer)
    source_key: Mapped[str | None] = mapped_column(Text)
    result: Mapped[str] = mapped_column(String(20))
    error_code: Mapped[str | None] = mapped_column(String(100))
    warnings: Mapped[list] = mapped_column(JSONB, default=list)
    __table_args__ = (
        ForeignKeyConstraint(['household_id','import_id'],['imports.household_id','imports.id']),
        UniqueConstraint('import_id','entry_index',name='uq_import_entry'),
        CheckConstraint("result IN ('created','updated','unchanged','failed') AND entry_index > 0",name='import_item_result'),
    )

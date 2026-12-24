from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKeyConstraint, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.core.models import Base, RecordMixin


class Recipe(RecordMixin, Base):
    __tablename__ = 'recipes'
    household_id: Mapped[UUID] = mapped_column()
    source: Mapped[str] = mapped_column(String(20), default='mela')
    source_key: Mapped[str] = mapped_column(Text)
    current_version_id: Mapped[UUID | None] = mapped_column()
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        ForeignKeyConstraint(['household_id'],['households.id']),
        UniqueConstraint('household_id','id',name='uq_recipes_household_id'),
        UniqueConstraint('household_id','source','source_key',name='uq_recipe_source'),
        ForeignKeyConstraint(['household_id','id','current_version_id'],
                             ['recipe_versions.household_id','recipe_versions.recipe_id','recipe_versions.id'],
                             name='fk_recipe_current_version', use_alter=True),
    )


class RecipeVersion(RecordMixin, Base):
    __tablename__ = 'recipe_versions'
    household_id: Mapped[UUID] = mapped_column()
    recipe_id: Mapped[UUID] = mapped_column()
    digest: Mapped[str] = mapped_column(String(64))
    raw_ref: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    servings: Mapped[Decimal | None] = mapped_column(Numeric(14,4))
    prep_min: Mapped[int | None] = mapped_column(Integer)
    cook_min: Mapped[int | None] = mapped_column(Integer)
    total_min: Mapped[int | None] = mapped_column(Integer)
    description: Mapped[str | None] = mapped_column(Text)
    categories: Mapped[list] = mapped_column(JSONB, default=list)
    ingredients_raw: Mapped[str | None] = mapped_column(Text)
    instructions_raw: Mapped[str | None] = mapped_column(Text)
    nutrition_raw: Mapped[str | None] = mapped_column(Text)
    source_url: Mapped[str | None] = mapped_column(Text)
    warnings: Mapped[list] = mapped_column(JSONB, default=list)
    __table_args__ = (
        ForeignKeyConstraint(['household_id','recipe_id'], ['recipes.household_id','recipes.id']),
        UniqueConstraint('household_id','id',name='uq_version_household_id'),
        UniqueConstraint('household_id','recipe_id','id',name='uq_version_recipe_id'),
        UniqueConstraint('household_id','recipe_id','digest',name='uq_recipe_digest'),
        CheckConstraint('servings IS NULL OR servings > 0',name='version_positive_servings'),
        CheckConstraint('(prep_min IS NULL OR prep_min >= 0) AND (cook_min IS NULL OR cook_min >= 0) AND (total_min IS NULL OR total_min >= 0)',name='version_valid_times'),
    )


class RecipeOverride(RecordMixin, Base):
    __tablename__ = 'recipe_overrides'
    household_id: Mapped[UUID] = mapped_column()
    recipe_id: Mapped[UUID] = mapped_column()
    field: Mapped[str] = mapped_column(String(100))
    value_json: Mapped[object] = mapped_column(JSONB)
    based_on_version_id: Mapped[UUID] = mapped_column()
    needs_review: Mapped[bool] = mapped_column(default=False)
    __table_args__ = (
        ForeignKeyConstraint(['household_id','recipe_id'],['recipes.household_id','recipes.id']),
        ForeignKeyConstraint(['household_id','recipe_id','based_on_version_id'],
                             ['recipe_versions.household_id','recipe_versions.recipe_id','recipe_versions.id']),
        UniqueConstraint('household_id','recipe_id','field',name='uq_recipe_override'),
    )


class RecipeFacts(RecordMixin, Base):
    """Dish type and preparation facts from an agent file or a person. No row means suggested."""
    __tablename__ = 'recipe_facts'
    household_id: Mapped[UUID] = mapped_column()
    recipe_id: Mapped[UUID] = mapped_column()
    dish_types: Mapped[list] = mapped_column(JSONB)
    treat: Mapped[bool] = mapped_column(default=False)
    # Who decided dish_types and treat. A person's choice survives later agent files.
    origin: Mapped[str] = mapped_column(String(10))
    good_leftover: Mapped[bool | None] = mapped_column()
    # The label of an agent file. A person's choice is own_cuisine: a group, 'none', or null when nobody chose.
    cuisine: Mapped[str | None] = mapped_column(String(80))
    own_cuisine: Mapped[str | None] = mapped_column(String(20))
    active_min: Mapped[int | None] = mapped_column(Integer)
    parts: Mapped[list] = mapped_column(JSONB, default=list)
    questions: Mapped[list] = mapped_column(JSONB, default=list)
    servings_estimated: Mapped[bool] = mapped_column(default=False)
    # Readable replacement for a source title such as "Rezept | Example Site". The original stays in raw_ref.
    title: Mapped[str | None] = mapped_column(Text)
    agent_digest: Mapped[str | None] = mapped_column(String(64))
    __table_args__ = (
        ForeignKeyConstraint(['household_id','recipe_id'],['recipes.household_id','recipes.id']),
        UniqueConstraint('household_id','recipe_id',name='uq_recipe_facts'),
        CheckConstraint("origin IN ('agent','user')",name='recipe_facts_origin'),
        CheckConstraint("own_cuisine IN ('asian', 'indian', 'middle_eastern', 'mediterranean', 'italian', 'european', 'mexican', 'american', 'none')",name='recipe_facts_own_cuisine'),
        CheckConstraint('jsonb_array_length(dish_types) > 0',name='recipe_facts_has_type'),
        CheckConstraint('active_min IS NULL OR active_min >= 0',name='recipe_facts_active_time'),
    )


class Media(RecordMixin, Base):
    __tablename__ = 'media'
    household_id: Mapped[UUID] = mapped_column()
    version_id: Mapped[UUID] = mapped_column()
    position: Mapped[int] = mapped_column(Integer)
    mime: Mapped[str] = mapped_column(String(100))
    storage_key: Mapped[str] = mapped_column(Text)
    thumbnail_key: Mapped[str] = mapped_column(Text)
    byte_size: Mapped[int] = mapped_column(Integer)
    __table_args__ = (
        ForeignKeyConstraint(['household_id','version_id'],['recipe_versions.household_id','recipe_versions.id']),
        UniqueConstraint('household_id','version_id','position',name='uq_media_position'),
        UniqueConstraint('household_id','id',name='uq_media_household_id'),
        CheckConstraint('position >= 0 AND byte_size > 0',name='media_valid_size'),
    )

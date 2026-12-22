"""Public immutable food datasets and household-private confirmed ingredient mappings."""
from decimal import Decimal
from uuid import UUID
from sqlalchemy import CheckConstraint, ForeignKeyConstraint, Index, Numeric, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped,mapped_column
from app.core.models import Base,RecordMixin


def nutrient_columns():
    return ' AND '.join(f'({metric} IS NULL OR {metric} >= 0)' for metric in ('kcal','protein_g','fibre_g','carbs_g','fat_g'))


class FoodDataset(RecordMixin,Base):
    __tablename__='food_datasets'
    source:Mapped[str]=mapped_column(String(30))
    version:Mapped[str]=mapped_column(String(30))
    release:Mapped[str]=mapped_column(String(40))
    digest:Mapped[str]=mapped_column(String(64))
    active:Mapped[bool]=mapped_column(default=True)
    components_digest:Mapped[str]=mapped_column(String(64))
    attribution:Mapped[str]=mapped_column(Text)
    license_url:Mapped[str]=mapped_column(Text)
    source_url:Mapped[str]=mapped_column(Text)
    modifications:Mapped[str]=mapped_column(Text)
    __table_args__=(UniqueConstraint('digest','components_digest',name='uq_food_dataset_files'),Index('uq_active_food_dataset_source','source',unique=True,postgresql_where=text('active')),)


class FoodEntry(RecordMixin,Base):
    __tablename__='food_entries'
    dataset_id:Mapped[UUID]=mapped_column()
    source_key:Mapped[str]=mapped_column(String(100))
    name_de:Mapped[str]=mapped_column(Text)
    name_en:Mapped[str]=mapped_column(Text)
    kcal:Mapped[Decimal|None]=mapped_column(Numeric(20,8))
    protein_g:Mapped[Decimal|None]=mapped_column(Numeric(20,8))
    fibre_g:Mapped[Decimal|None]=mapped_column(Numeric(20,8))
    carbs_g:Mapped[Decimal|None]=mapped_column(Numeric(20,8))
    fat_g:Mapped[Decimal|None]=mapped_column(Numeric(20,8))
    provenance:Mapped[dict]=mapped_column(JSONB)
    __table_args__=(
        ForeignKeyConstraint(['dataset_id'],['food_datasets.id']),
        UniqueConstraint('dataset_id','source_key',name='uq_food_dataset_code'),
        CheckConstraint(nutrient_columns(),name='food_nonnegative_nutrients'),
    )


class Ingredient(RecordMixin,Base):
    __tablename__='ingredients'
    household_id:Mapped[UUID]=mapped_column()
    identity_key:Mapped[str]=mapped_column(String(200))
    canonical_name:Mapped[str]=mapped_column(Text)
    state:Mapped[str]=mapped_column(String(80))
    default_unit:Mapped[str]=mapped_column(String(20),default='g')
    category:Mapped[str]=mapped_column(String(50),default='miscellaneous')
    current_profile_id:Mapped[UUID|None]=mapped_column()
    __table_args__=(
        ForeignKeyConstraint(['household_id'],['households.id']),
        UniqueConstraint('household_id','id',name='uq_ingredient_household_id'),
        UniqueConstraint('household_id','identity_key','state',name='uq_ingredient_identity'),
        ForeignKeyConstraint(['household_id','id','current_profile_id'],['nutrient_profiles.household_id','nutrient_profiles.ingredient_id','nutrient_profiles.id'],name='fk_ingredient_current_profile',use_alter=True),
    )


class IngredientAlias(RecordMixin,Base):
    __tablename__='aliases'
    household_id:Mapped[UUID]=mapped_column()
    ingredient_id:Mapped[UUID]=mapped_column()
    alias:Mapped[str]=mapped_column(Text)
    alias_key:Mapped[str]=mapped_column(Text)
    language:Mapped[str]=mapped_column(String(10),default='und')
    state:Mapped[str]=mapped_column(String(80))
    __table_args__=(
        ForeignKeyConstraint(['household_id','ingredient_id'],['ingredients.household_id','ingredients.id']),
        UniqueConstraint('household_id','ingredient_id','alias_key','language','state',name='uq_ingredient_alias'),
        Index('ix_alias_household_key','household_id','alias_key'),
    )


class NutrientProfile(RecordMixin,Base):
    __tablename__='nutrient_profiles'
    household_id:Mapped[UUID]=mapped_column()
    ingredient_id:Mapped[UUID]=mapped_column()
    food_entry_id:Mapped[UUID|None]=mapped_column()
    source:Mapped[str]=mapped_column(String(30))
    source_version:Mapped[str]=mapped_column(String(100))
    source_label:Mapped[str]=mapped_column(Text)
    basis_g:Mapped[Decimal]=mapped_column(Numeric(14,4),default=100)
    kcal:Mapped[Decimal|None]=mapped_column(Numeric(20,8))
    protein_g:Mapped[Decimal|None]=mapped_column(Numeric(20,8))
    fibre_g:Mapped[Decimal|None]=mapped_column(Numeric(20,8))
    carbs_g:Mapped[Decimal|None]=mapped_column(Numeric(20,8))
    fat_g:Mapped[Decimal|None]=mapped_column(Numeric(20,8))
    confirmed:Mapped[bool]=mapped_column(default=False)
    provenance:Mapped[dict]=mapped_column(JSONB,default=dict)
    __table_args__=(
        ForeignKeyConstraint(['household_id','ingredient_id'],['ingredients.household_id','ingredients.id']),
        ForeignKeyConstraint(['food_entry_id'],['food_entries.id']),
        UniqueConstraint('household_id','id',name='uq_nutrient_profile_household_id'),
        UniqueConstraint('household_id','ingredient_id','id',name='uq_nutrient_profile_ingredient'),
        CheckConstraint('basis_g > 0',name='nutrient_profile_positive_basis'),
        CheckConstraint(nutrient_columns(),name='profile_nonnegative_nutrients'),
    )


class RecipeIngredient(RecordMixin,Base):
    __tablename__='recipe_ingredients'
    household_id:Mapped[UUID]=mapped_column()
    recipe_version_id:Mapped[UUID]=mapped_column()
    position:Mapped[int]=mapped_column()
    raw_line:Mapped[str]=mapped_column(Text)
    ingredient_id:Mapped[UUID|None]=mapped_column()
    profile_id:Mapped[UUID|None]=mapped_column()
    edible_g:Mapped[Decimal|None]=mapped_column(Numeric(14,4))
    purchase_qty:Mapped[Decimal|None]=mapped_column(Numeric(14,4))
    purchase_unit:Mapped[str|None]=mapped_column(String(20))
    confirmed:Mapped[bool]=mapped_column(default=False)
    purchase_confirmed:Mapped[bool]=mapped_column(default=False,server_default='false')
    # 'agent' while only an agent file filled this line; a person's edit clears it.
    mapping_origin:Mapped[str|None]=mapped_column(String(10))
    __table_args__=(
        ForeignKeyConstraint(['household_id','recipe_version_id'],['recipe_versions.household_id','recipe_versions.id']),
        ForeignKeyConstraint(['household_id','ingredient_id'],['ingredients.household_id','ingredients.id']),
        ForeignKeyConstraint(['household_id','ingredient_id','profile_id'],['nutrient_profiles.household_id','nutrient_profiles.ingredient_id','nutrient_profiles.id']),
        UniqueConstraint('household_id','id',name='uq_recipe_ingredient_household_id'),
        UniqueConstraint('household_id','recipe_version_id','id',name='uq_recipe_ingredient_version_id'),
        UniqueConstraint('household_id','recipe_version_id','position',name='uq_recipe_ingredient_position'),
        CheckConstraint('position >= 0 AND (edible_g IS NULL OR edible_g >= 0) AND (purchase_qty IS NULL OR purchase_qty >= 0)',name='recipe_ingredient_valid_quantity'),
        CheckConstraint('profile_id IS NULL OR ingredient_id IS NOT NULL',name='recipe_ingredient_profile_identity'),
    )


class RecipeNutritionPreference(RecordMixin,Base):
    __tablename__='recipe_nutrition_preferences'
    household_id:Mapped[UUID]=mapped_column()
    recipe_id:Mapped[UUID]=mapped_column()
    based_on_version_id:Mapped[UUID|None]=mapped_column()
    source_choices:Mapped[dict]=mapped_column(JSONB,default=dict)
    manual_tags:Mapped[list]=mapped_column(JSONB,default=list)
    __table_args__=(
        ForeignKeyConstraint(['household_id','recipe_id'],['recipes.household_id','recipes.id']),
        UniqueConstraint('household_id','recipe_id',name='uq_recipe_nutrition_preference'),
        ForeignKeyConstraint(['household_id','recipe_id','based_on_version_id'],['recipe_versions.household_id','recipe_versions.recipe_id','recipe_versions.id']),
    )


class NutritionTarget(RecordMixin,Base):
    __tablename__='nutrition_targets'
    household_id:Mapped[UUID]=mapped_column()
    membership_id:Mapped[UUID]=mapped_column()
    kcal:Mapped[Decimal|None]=mapped_column(Numeric(14,4))
    protein_g:Mapped[Decimal|None]=mapped_column(Numeric(14,4))
    fibre_g:Mapped[Decimal|None]=mapped_column(Numeric(14,4))
    share_with_planner:Mapped[bool]=mapped_column(default=False,server_default='false')
    __table_args__=(
        ForeignKeyConstraint(['household_id','membership_id'],['memberships.household_id','memberships.id']),
        UniqueConstraint('household_id','membership_id',name='uq_nutrition_target_member'),
        CheckConstraint('(kcal IS NULL OR kcal > 0) AND (protein_g IS NULL OR protein_g > 0) AND (fibre_g IS NULL OR fibre_g > 0)',name='nutrition_positive_targets'),
    )


class NutritionSettings(RecordMixin,Base):
    __tablename__='nutrition_settings'
    household_id:Mapped[UUID]=mapped_column()
    protein_thresholds:Mapped[list]=mapped_column(JSONB,default=lambda:['0.5','0.65','0.8','1'])
    fibre_thresholds:Mapped[list]=mapped_column(JSONB,default=lambda:['1','1.5','2'])
    protein_tags:Mapped[bool]=mapped_column(default=True)
    fibre_tags:Mapped[bool]=mapped_column(default=True)
    __table_args__=(ForeignKeyConstraint(['household_id'],['households.id']),UniqueConstraint('household_id',name='uq_nutrition_settings_household'))

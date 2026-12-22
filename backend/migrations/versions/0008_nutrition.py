"""Verified food datasets and household-private nutrition mappings."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision='0008'
down_revision='0007'
branch_labels=None
depends_on=None


def upgrade():
    op.create_table('food_datasets',
    sa.Column('source', sa.String(length=30), nullable=False),
    sa.Column('version', sa.String(length=30), nullable=False),
    sa.Column('release', sa.String(length=40), nullable=False),
    sa.Column('digest', sa.String(length=64), nullable=False),
    sa.Column('active',sa.Boolean(),nullable=False),
    sa.Column('components_digest', sa.String(length=64), nullable=False),
    sa.Column('attribution', sa.Text(), nullable=False),
    sa.Column('license_url', sa.Text(), nullable=False),
    sa.Column('source_url', sa.Text(), nullable=False),
    sa.Column('modifications', sa.Text(), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('revision', sa.Integer(), server_default='1', nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('digest','components_digest',name='uq_food_dataset_files')
    )
    op.create_index('uq_active_food_dataset_source','food_datasets',['source'],unique=True,postgresql_where=sa.text('active'))
    op.create_table('food_entries',
    sa.Column('dataset_id', sa.Uuid(), nullable=False),
    sa.Column('source_key', sa.String(length=100), nullable=False),
    sa.Column('name_de', sa.Text(), nullable=False),
    sa.Column('name_en', sa.Text(), nullable=False),
    sa.Column('kcal', sa.Numeric(precision=20, scale=8), nullable=True),
    sa.Column('protein_g', sa.Numeric(precision=20, scale=8), nullable=True),
    sa.Column('fibre_g', sa.Numeric(precision=20, scale=8), nullable=True),
    sa.Column('carbs_g', sa.Numeric(precision=20, scale=8), nullable=True),
    sa.Column('fat_g', sa.Numeric(precision=20, scale=8), nullable=True),
    sa.Column('provenance', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('revision', sa.Integer(), server_default='1', nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint('(kcal IS NULL OR kcal >= 0) AND (protein_g IS NULL OR protein_g >= 0) AND (fibre_g IS NULL OR fibre_g >= 0) AND (carbs_g IS NULL OR carbs_g >= 0) AND (fat_g IS NULL OR fat_g >= 0)', name='food_nonnegative_nutrients'),
    sa.ForeignKeyConstraint(['dataset_id'], ['food_datasets.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('dataset_id', 'source_key', name='uq_food_dataset_code')
    )
    op.create_table('ingredients',
    sa.Column('household_id', sa.Uuid(), nullable=False),
    sa.Column('identity_key', sa.String(length=200), nullable=False),
    sa.Column('canonical_name', sa.Text(), nullable=False),
    sa.Column('state', sa.String(length=80), nullable=False),
    sa.Column('default_unit', sa.String(length=20), nullable=False),
    sa.Column('category', sa.String(length=50), nullable=False),
    sa.Column('current_profile_id', sa.Uuid(), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('revision', sa.Integer(), server_default='1', nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['household_id'], ['households.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('household_id', 'id', name='uq_ingredient_household_id'),
    sa.UniqueConstraint('household_id', 'identity_key', 'state', name='uq_ingredient_identity')
    )
    op.create_table('nutrient_profiles',
    sa.Column('household_id', sa.Uuid(), nullable=False),
    sa.Column('ingredient_id', sa.Uuid(), nullable=False),
    sa.Column('food_entry_id', sa.Uuid(), nullable=True),
    sa.Column('source', sa.String(length=30), nullable=False),
    sa.Column('source_version', sa.String(length=100), nullable=False),
    sa.Column('source_label', sa.Text(), nullable=False),
    sa.Column('basis_g', sa.Numeric(precision=14, scale=4), nullable=False),
    sa.Column('kcal', sa.Numeric(precision=20, scale=8), nullable=True),
    sa.Column('protein_g', sa.Numeric(precision=20, scale=8), nullable=True),
    sa.Column('fibre_g', sa.Numeric(precision=20, scale=8), nullable=True),
    sa.Column('carbs_g', sa.Numeric(precision=20, scale=8), nullable=True),
    sa.Column('fat_g', sa.Numeric(precision=20, scale=8), nullable=True),
    sa.Column('confirmed', sa.Boolean(), nullable=False),
    sa.Column('provenance', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('revision', sa.Integer(), server_default='1', nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint('(kcal IS NULL OR kcal >= 0) AND (protein_g IS NULL OR protein_g >= 0) AND (fibre_g IS NULL OR fibre_g >= 0) AND (carbs_g IS NULL OR carbs_g >= 0) AND (fat_g IS NULL OR fat_g >= 0)', name='profile_nonnegative_nutrients'),
    sa.CheckConstraint('basis_g > 0', name='nutrient_profile_positive_basis'),
    sa.ForeignKeyConstraint(['food_entry_id'], ['food_entries.id'], ),
    sa.ForeignKeyConstraint(['household_id', 'ingredient_id'], ['ingredients.household_id', 'ingredients.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('household_id', 'id', name='uq_nutrient_profile_household_id'),
    sa.UniqueConstraint('household_id', 'ingredient_id', 'id', name='uq_nutrient_profile_ingredient')
    )
    op.create_table('aliases',
    sa.Column('household_id', sa.Uuid(), nullable=False),
    sa.Column('ingredient_id', sa.Uuid(), nullable=False),
    sa.Column('alias', sa.Text(), nullable=False),
    sa.Column('alias_key', sa.Text(), nullable=False),
    sa.Column('language', sa.String(length=10), nullable=False),
    sa.Column('state', sa.String(length=80), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('revision', sa.Integer(), server_default='1', nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['household_id', 'ingredient_id'], ['ingredients.household_id', 'ingredients.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('household_id', 'ingredient_id', 'alias_key', 'language', 'state', name='uq_ingredient_alias')
    )
    op.create_index('ix_alias_household_key', 'aliases', ['household_id', 'alias_key'], unique=False)
    op.create_table('recipe_ingredients',
    sa.Column('household_id', sa.Uuid(), nullable=False),
    sa.Column('recipe_version_id', sa.Uuid(), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('raw_line', sa.Text(), nullable=False),
    sa.Column('ingredient_id', sa.Uuid(), nullable=True),
    sa.Column('profile_id', sa.Uuid(), nullable=True),
    sa.Column('edible_g', sa.Numeric(precision=14, scale=4), nullable=True),
    sa.Column('purchase_qty', sa.Numeric(precision=14, scale=4), nullable=True),
    sa.Column('purchase_unit', sa.String(length=20), nullable=True),
    sa.Column('confirmed', sa.Boolean(), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('revision', sa.Integer(), server_default='1', nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint('position >= 0 AND (edible_g IS NULL OR edible_g >= 0) AND (purchase_qty IS NULL OR purchase_qty >= 0)', name='recipe_ingredient_valid_quantity'),
    sa.CheckConstraint('profile_id IS NULL OR ingredient_id IS NOT NULL', name='recipe_ingredient_profile_identity'),
    sa.ForeignKeyConstraint(['household_id', 'ingredient_id', 'profile_id'], ['nutrient_profiles.household_id', 'nutrient_profiles.ingredient_id', 'nutrient_profiles.id'], ),
    sa.ForeignKeyConstraint(['household_id', 'ingredient_id'], ['ingredients.household_id', 'ingredients.id'], ),
    sa.ForeignKeyConstraint(['household_id', 'recipe_version_id'], ['recipe_versions.household_id', 'recipe_versions.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('household_id', 'id', name='uq_recipe_ingredient_household_id'),
    sa.UniqueConstraint('household_id', 'recipe_version_id', 'position', name='uq_recipe_ingredient_position')
    )
    op.create_table('recipe_nutrition_preferences',
    sa.Column('household_id', sa.Uuid(), nullable=False),
    sa.Column('recipe_id', sa.Uuid(), nullable=False),
    sa.Column('based_on_version_id',sa.Uuid(),nullable=True),
    sa.Column('source_choices', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('manual_tags', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('revision', sa.Integer(), server_default='1', nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['household_id', 'recipe_id'], ['recipes.household_id', 'recipes.id'], ),
    sa.ForeignKeyConstraint(['household_id','recipe_id','based_on_version_id'],['recipe_versions.household_id','recipe_versions.recipe_id','recipe_versions.id']),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('household_id', 'recipe_id', name='uq_recipe_nutrition_preference')
    )
    op.create_table('nutrition_targets',
    sa.Column('household_id', sa.Uuid(), nullable=False),
    sa.Column('membership_id', sa.Uuid(), nullable=False),
    sa.Column('kcal', sa.Numeric(precision=14, scale=4), nullable=True),
    sa.Column('protein_g', sa.Numeric(precision=14, scale=4), nullable=True),
    sa.Column('fibre_g', sa.Numeric(precision=14, scale=4), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('revision', sa.Integer(), server_default='1', nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint('(kcal IS NULL OR kcal > 0) AND (protein_g IS NULL OR protein_g > 0) AND (fibre_g IS NULL OR fibre_g > 0)', name='nutrition_positive_targets'),
    sa.ForeignKeyConstraint(['household_id', 'membership_id'], ['memberships.household_id', 'memberships.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('household_id', 'membership_id', name='uq_nutrition_target_member')
    )
    op.create_table('nutrition_settings',
    sa.Column('household_id', sa.Uuid(), nullable=False),
    sa.Column('protein_thresholds', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('fibre_thresholds', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('protein_tags', sa.Boolean(), nullable=False),
    sa.Column('fibre_tags', sa.Boolean(), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('revision', sa.Integer(), server_default='1', nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['household_id'], ['households.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('household_id', name='uq_nutrition_settings_household')
    )
    op.create_foreign_key('fk_ingredient_current_profile', 'ingredients', 'nutrient_profiles', ['household_id', 'id', 'current_profile_id'], ['household_id', 'ingredient_id', 'id'], use_alter=True)
    connection=op.get_bind()
    rows=connection.execute(sa.text('SELECT id,household_id,ingredients_raw FROM recipe_versions'),execution_options={'stream_results':True,'yield_per':1}).mappings()
    from uuid import uuid4
    for version in rows:
        inserts=[]
        for position,line in enumerate((version['ingredients_raw'] or '').splitlines()):
            if line.strip() and not line.startswith('#'):
                inserts.append({'id':uuid4(),'household_id':version['household_id'],'version_id':version['id'],'position':position,'line':line})
        if inserts:
            connection.execute(sa.text('INSERT INTO recipe_ingredients (id,revision,updated_at,household_id,recipe_version_id,position,raw_line,confirmed) VALUES (:id,1,CURRENT_TIMESTAMP,:household_id,:version_id,:position,:line,false)'),inserts)


def downgrade():
    op.drop_constraint('fk_ingredient_current_profile','ingredients',type_='foreignkey')
    for table in ('nutrition_settings','nutrition_targets','recipe_nutrition_preferences','recipe_ingredients','aliases','nutrient_profiles','ingredients','food_entries','food_datasets'):
        op.drop_table(table)

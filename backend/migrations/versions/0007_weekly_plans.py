"""Weekly plans, independent diners and permanent cross-week production identities."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('productions',
    sa.Column('household_id', sa.Uuid(), nullable=False),
    sa.Column('recipe_version_id', sa.Uuid(), nullable=True),
    sa.Column('manual_title', sa.Text(), nullable=True),
    sa.Column('planned_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('yield_portions', sa.Numeric(precision=14, scale=4), nullable=False),
    sa.Column('actual_portions', sa.Numeric(precision=14, scale=4), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('revision', sa.Integer(), server_default='1', nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint('(recipe_version_id IS NOT NULL AND manual_title IS NULL) OR (recipe_version_id IS NULL AND manual_title IS NOT NULL)', name='production_one_source'),
    sa.CheckConstraint('yield_portions > 0 AND (actual_portions IS NULL OR actual_portions >= 0)', name='production_valid_yield'),
    sa.ForeignKeyConstraint(['household_id', 'recipe_version_id'], ['recipe_versions.household_id', 'recipe_versions.id'], ),
    sa.ForeignKeyConstraint(['household_id'], ['households.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('household_id', 'id', 'recipe_version_id', name='uq_production_recipe'),
    sa.UniqueConstraint('household_id', 'id', name='uq_production_household_id')
    )
    op.create_table('plans',
    sa.Column('household_id', sa.Uuid(), nullable=False),
    sa.Column('week_start', sa.Date(), nullable=False),
    sa.Column('variant', sa.String(length=50), nullable=False),
    sa.Column('state', sa.String(length=20), nullable=False),
    sa.Column('input_revision', sa.Integer(), nullable=False),
    sa.Column('based_on_plan_id', sa.Uuid(), nullable=True),
    sa.Column('round_id', sa.Uuid(), nullable=True),
    sa.Column('confirmed_snapshot', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('revision', sa.Integer(), server_default='1', nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("state IN ('draft','confirmed','superseded')", name='plan_valid_state'),
    sa.CheckConstraint('EXTRACT(ISODOW FROM week_start) = 1', name='plan_monday'),
    sa.CheckConstraint('input_revision > 0', name='plan_positive_input_revision'),
    sa.ForeignKeyConstraint(['household_id', 'based_on_plan_id'], ['plans.household_id', 'plans.id'], ),
    sa.ForeignKeyConstraint(['household_id', 'round_id'], ['rounds.household_id', 'rounds.id'], ),
    sa.ForeignKeyConstraint(['household_id'], ['households.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('household_id', 'id', name='uq_plan_household_id')
    )
    op.create_index('ix_plan_household_week', 'plans', ['household_id', 'week_start'], unique=False)
    op.create_index('uq_confirmed_plan_week', 'plans', ['household_id', 'week_start'], unique=True, postgresql_where=sa.text("state = 'confirmed'"))
    op.create_table('meals',
    sa.Column('household_id', sa.Uuid(), nullable=False),
    sa.Column('plan_id', sa.Uuid(), nullable=False),
    sa.Column('local_date', sa.Date(), nullable=False),
    sa.Column('slot', sa.String(length=80), nullable=False),
    sa.Column('recipe_version_id', sa.Uuid(), nullable=True),
    sa.Column('manual_title', sa.Text(), nullable=True),
    sa.Column('locked', sa.Boolean(), nullable=False),
    sa.Column('production_id', sa.Uuid(), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('revision', sa.Integer(), server_default='1', nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint('(recipe_version_id IS NOT NULL AND manual_title IS NULL) OR (recipe_version_id IS NULL AND manual_title IS NOT NULL)', name='meal_one_source'),
    sa.ForeignKeyConstraint(['household_id', 'plan_id'], ['plans.household_id', 'plans.id'], ),
    sa.ForeignKeyConstraint(['household_id', 'production_id', 'recipe_version_id'], ['productions.household_id', 'productions.id', 'productions.recipe_version_id'], ),
    sa.ForeignKeyConstraint(['household_id', 'production_id'], ['productions.household_id', 'productions.id'], ),
    sa.ForeignKeyConstraint(['household_id', 'recipe_version_id'], ['recipe_versions.household_id', 'recipe_versions.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('household_id', 'id', name='uq_meal_household_id')
    )
    op.create_index('ix_meal_household_plan', 'meals', ['household_id', 'plan_id'], unique=False)
    op.create_index('ix_meal_household_production', 'meals', ['household_id', 'production_id'], unique=False)
    op.create_table('diners',
    sa.Column('household_id', sa.Uuid(), nullable=False),
    sa.Column('meal_id', sa.Uuid(), nullable=False),
    sa.Column('membership_id', sa.Uuid(), nullable=True),
    sa.Column('guest_key', sa.String(length=100), nullable=True),
    sa.Column('portions', sa.Numeric(precision=14, scale=4), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('revision', sa.Integer(), server_default='1', nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint('(membership_id IS NOT NULL AND guest_key IS NULL) OR (membership_id IS NULL AND guest_key IS NOT NULL)', name='diner_one_identity'),
    sa.CheckConstraint('portions > 0', name='diner_positive_portions'),
    sa.ForeignKeyConstraint(['household_id', 'meal_id'], ['meals.household_id', 'meals.id'], ),
    sa.ForeignKeyConstraint(['household_id', 'membership_id'], ['memberships.household_id', 'memberships.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('household_id', 'meal_id', 'guest_key', name='uq_diner_guest'),
    sa.UniqueConstraint('household_id', 'meal_id', 'membership_id', name='uq_diner_member')
    )


def downgrade():
    for table in ('diners','meals','plans','productions'):
        op.drop_table(table)

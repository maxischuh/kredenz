"""Dish types, agent-provided recipe facts and the household's normal weekly need."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
revision = '0025'
down_revision = '0024'
branch_labels = None
depends_on = None


def record():
    return (sa.Column('id', sa.Uuid(), primary_key=True), sa.Column('revision', sa.Integer(), server_default='1', nullable=False),
            sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False), sa.Column('household_id', sa.Uuid(), nullable=False))


def upgrade():
    op.create_table('recipe_facts', *record(), sa.Column('recipe_id', sa.Uuid(), nullable=False),
        sa.Column('dish_types', postgresql.JSONB(), nullable=False), sa.Column('treat', sa.Boolean(), nullable=False),
        sa.Column('origin', sa.String(10), nullable=False), sa.Column('good_leftover', sa.Boolean()), sa.Column('cuisine', sa.String(80)),
        sa.Column('active_min', sa.Integer()), sa.Column('parts', postgresql.JSONB(), nullable=False),
        sa.Column('questions', postgresql.JSONB(), nullable=False), sa.Column('servings_estimated', sa.Boolean(), nullable=False),
        sa.Column('title', sa.Text()), sa.Column('agent_digest', sa.String(64)),
        sa.ForeignKeyConstraint(['household_id', 'recipe_id'], ['recipes.household_id', 'recipes.id']),
        sa.UniqueConstraint('household_id', 'recipe_id', name='uq_recipe_facts'),
        sa.CheckConstraint("origin IN ('agent','user')", name='recipe_facts_origin'),
        sa.CheckConstraint('jsonb_array_length(dish_types) > 0', name='recipe_facts_has_type'),
        sa.CheckConstraint('active_min IS NULL OR active_min >= 0', name='recipe_facts_active_time'))
    op.create_table('week_needs', *record(), sa.Column('lunch_portions', sa.Numeric(14, 4)), sa.Column('dinner_portions', sa.Numeric(14, 4)),
        *(sa.Column(name, sa.Integer(), nullable=False) for name in ('mains', 'breakfasts', 'snacks', 'desserts')),
        sa.ForeignKeyConstraint(['household_id'], ['households.id']), sa.UniqueConstraint('household_id', name='uq_week_needs_household'),
        sa.CheckConstraint('mains BETWEEN 0 AND 7 AND breakfasts BETWEEN 0 AND 7 AND snacks BETWEEN 0 AND 7 AND desserts BETWEEN 0 AND 7', name='week_needs_counts'),
        sa.CheckConstraint('(lunch_portions IS NULL OR lunch_portions >= 0) AND (dinner_portions IS NULL OR dinner_portions >= 0)', name='week_needs_portions'))
    op.add_column('recipe_ingredients', sa.Column('mapping_origin', sa.String(10)))


def downgrade():
    op.drop_column('recipe_ingredients', 'mapping_origin')
    op.drop_table('week_needs')
    op.drop_table('recipe_facts')

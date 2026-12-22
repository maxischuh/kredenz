"""Reviewed ingredient perishability facts for the waste metric."""
from alembic import op
import sqlalchemy as sa
revision = '0022'
down_revision = '0021'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('ingredient_perishability', sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('revision', sa.Integer(), server_default='1', nullable=False), sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('household_id', sa.Uuid(), nullable=False), sa.Column('ingredient_id', sa.Uuid(), nullable=False),
        sa.Column('perishable', sa.Boolean(), nullable=False), sa.Column('shelf_life_days', sa.Integer(), nullable=True),
        sa.Column('rule_source', sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(['household_id', 'ingredient_id'], ['ingredients.household_id', 'ingredients.id']),
        sa.UniqueConstraint('household_id', 'ingredient_id', name='uq_ingredient_perishability'),
        sa.CheckConstraint('perishable = (shelf_life_days IS NOT NULL) AND (shelf_life_days IS NULL OR shelf_life_days > 0)', name='perishability_valid_shelf_life'),
        sa.CheckConstraint("btrim(rule_source) <> ''", name='perishability_requires_source'))


def downgrade():
    op.drop_table('ingredient_perishability')

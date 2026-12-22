"""Pin unchecked planning alternatives to their complete input digest."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0011'
down_revision = '0010'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('plan_variants',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('revision', sa.Integer(), server_default='1', nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('household_id', sa.Uuid(), nullable=False),
        sa.Column('plan_id', sa.Uuid(), nullable=False),
        sa.Column('source_revision', sa.Integer(), nullable=False),
        sa.Column('input_digest', sa.String(64), nullable=False),
        sa.Column('mode', sa.String(20), nullable=False),
        sa.Column('request_input', postgresql.JSONB(), nullable=False),
        sa.Column('result', postgresql.JSONB(), nullable=False),
        sa.Column('meal_inputs', postgresql.JSONB(), nullable=False),
        sa.Column('applied_plan_id', sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(['household_id', 'plan_id'], ['plans.household_id', 'plans.id']),
        sa.ForeignKeyConstraint(['household_id', 'applied_plan_id'], ['plans.household_id', 'plans.id']),
        sa.UniqueConstraint('household_id', 'id', name='uq_plan_variant_household_id'),
        sa.CheckConstraint('source_revision > 0', name='variant_positive_source_revision'),
        sa.CheckConstraint("mode IN ('balanced','diverse','efficient','quick')", name='variant_valid_mode'),
    )


def downgrade():
    op.drop_table('plan_variants')

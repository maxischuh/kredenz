"""Reviewed preparation workflows for immutable component versions."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
revision = '0021'
down_revision = '0020'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('component_workflows', sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('revision', sa.Integer(), server_default='1', nullable=False), sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('household_id', sa.Uuid(), nullable=False), sa.Column('component_version_id', sa.Uuid(), nullable=False),
        sa.Column('source_digest', sa.String(64), nullable=False), sa.Column('reviewed', sa.Boolean(), nullable=False),
        sa.Column('rule_source', sa.Text(), nullable=False), sa.Column('prepared_step', sa.String(100), nullable=False),
        sa.Column('deadline_policy', sa.String(20), nullable=False), sa.Column('use_by_minutes', sa.Integer(), nullable=True),
        sa.Column('storage_not_required_confirmed', sa.Boolean(), nullable=False), sa.Column('steps', JSONB(), nullable=False),
        sa.ForeignKeyConstraint(['household_id', 'component_version_id'], ['component_versions.household_id', 'component_versions.id']),
        sa.UniqueConstraint('household_id', 'id', name='uq_component_workflow_household_id'),
        sa.UniqueConstraint('household_id', 'component_version_id', name='uq_component_workflow_version'),
        sa.CheckConstraint("deadline_policy IN ('exclusive','not_required') AND ((deadline_policy = 'exclusive') = (use_by_minutes IS NOT NULL)) AND (use_by_minutes IS NULL OR use_by_minutes > 0)", name='component_workflow_deadline'))


def downgrade():
    op.drop_table('component_workflows')

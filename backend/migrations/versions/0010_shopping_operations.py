"""Persist actor-scoped shopping operation results before offline replay."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('operations',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('revision', sa.Integer(), server_default='1', nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('actor_id', sa.Uuid(), nullable=False),
        sa.Column('household_id', sa.Uuid(), nullable=False),
        sa.Column('item_id', sa.Uuid(), nullable=False),
        sa.Column('client_operation_id', sa.Uuid(), nullable=False),
        sa.Column('request_digest', sa.String(64), nullable=False),
        sa.Column('result', postgresql.JSONB(), nullable=False),
        sa.ForeignKeyConstraint(['actor_id'], ['users.id']),
        sa.ForeignKeyConstraint(['household_id', 'item_id'], ['shopping_items.household_id', 'shopping_items.id']),
        sa.UniqueConstraint('actor_id', 'client_operation_id', name='uq_operation_actor_client'),
    )


def downgrade():
    op.drop_table('operations')

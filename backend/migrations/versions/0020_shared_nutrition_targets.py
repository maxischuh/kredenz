"""Explicit per-member opt-in for using nutrition targets in household planning."""
from alembic import op
import sqlalchemy as sa
revision = '0020'
down_revision = '0019'
branch_labels = None
depends_on = None


def upgrade():
    # Existing private targets stay private until their owner opts in.
    op.add_column('nutrition_targets', sa.Column('share_with_planner', sa.Boolean(), server_default=sa.false(), nullable=False))


def downgrade():
    op.drop_column('nutrition_targets', 'share_with_planner')

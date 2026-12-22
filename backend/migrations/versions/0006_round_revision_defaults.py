"""Align voting revision defaults with the shared record model."""
from alembic import op
import sqlalchemy as sa

revision='0006'
down_revision='0005'
branch_labels=None
depends_on=None


def upgrade():
    for table in ('rounds','round_members','round_recipes','votes'):
        op.alter_column(table,'revision',existing_type=sa.Integer(),server_default='1',existing_nullable=False)


def downgrade():
    for table in ('rounds','round_members','round_recipes','votes'):
        op.alter_column(table,'revision',existing_type=sa.Integer(),server_default=None,existing_nullable=False)

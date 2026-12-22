"""Persist individual UI language, including backfill for existing accounts."""
from alembic import op
import sqlalchemy as sa

revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('users', sa.Column('ui_language', sa.String(2), nullable=False, server_default='de'))
    op.create_check_constraint('user_ui_language', 'users', "ui_language IN ('de', 'en')")


def downgrade():
    op.drop_constraint('user_ui_language', 'users', type_='check')
    op.drop_column('users', 'ui_language')

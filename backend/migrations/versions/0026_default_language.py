"""One installation-wide default language: English for new installations, unchanged German for existing ones."""
from alembic import op
import sqlalchemy as sa
revision = '0026'
down_revision = '0025'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('installation', sa.Column('id', sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column('default_language', sa.String(2), nullable=False), sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint('id = 1', name='installation_single_row'),
        sa.CheckConstraint("default_language IN ('de', 'en')", name='installation_default_language'))
    op.execute("INSERT INTO installation (id, default_language, updated_at) "
               "SELECT 1, CASE WHEN EXISTS (SELECT 1 FROM users) THEN 'de' ELSE 'en' END, now()")
    op.alter_column('users', 'ui_language', server_default='en')


def downgrade():
    op.alter_column('users', 'ui_language', server_default='de')
    op.drop_table('installation')

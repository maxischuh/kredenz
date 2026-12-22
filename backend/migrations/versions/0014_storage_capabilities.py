"""Keep physical free-space confirmation separate from reviewed thermal states."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = '0014'
down_revision = '0013'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('kitchen_storage',sa.Column('states',JSONB(),nullable=False,server_default='[]'))
    op.add_column('kitchen_storage',sa.Column('capabilities_confirmed',sa.Boolean(),nullable=False,server_default=sa.false()))
    op.add_column('kitchen_storage',sa.Column('capabilities_rule_source',sa.Text(),nullable=False,server_default=''))


def downgrade():
    for name in ('capabilities_rule_source','capabilities_confirmed','states'):
        op.drop_column('kitchen_storage',name)

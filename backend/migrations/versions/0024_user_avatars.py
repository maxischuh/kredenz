"""Avatar color and optional picture per user. Users without a row show the default color."""
from alembic import op
import sqlalchemy as sa
revision = '0024'
down_revision = '0023'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('user_avatars', sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('revision', sa.Integer(), server_default='1', nullable=False), sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('user_id', sa.Uuid(), sa.ForeignKey('users.id'), nullable=False, unique=True),
        sa.Column('color', sa.String(10), server_default='orange', nullable=False),
        sa.Column('picture_id', sa.Uuid(), nullable=True), sa.Column('picture', sa.LargeBinary(), nullable=True),
        sa.CheckConstraint("color IN ('green', 'teal', 'blue', 'purple', 'pink', 'red', 'orange', 'gray')", name='avatar_color'),
        sa.CheckConstraint('(picture_id IS NULL) = (picture IS NULL)', name='avatar_picture_complete'))


def downgrade():
    op.drop_table('user_avatars')

"""Identity, household membership, server-side sessions and login rate limits."""
from alembic import op
import sqlalchemy as sa

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def identity_columns():
    return [sa.Column('id', sa.Uuid(), primary_key=True),
            sa.Column('revision', sa.Integer(), nullable=False, server_default='1'),
            sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False)]


def upgrade():
    op.create_table('users', *identity_columns(),
                    sa.Column('login_normalized', sa.String(200), nullable=False, unique=True),
                    sa.Column('password_hash', sa.String(512), nullable=False),
                    sa.Column('disabled_at', sa.DateTime(timezone=True)))
    op.create_table('households', *identity_columns(),
                    sa.Column('name', sa.String(200), nullable=False),
                    sa.Column('timezone', sa.String(100), nullable=False))
    op.create_table('memberships', *identity_columns(),
                    sa.Column('household_id', sa.Uuid(), sa.ForeignKey('households.id'), nullable=False),
                    sa.Column('user_id', sa.Uuid(), sa.ForeignKey('users.id'), nullable=False),
                    sa.Column('role', sa.String(10), nullable=False),
                    sa.Column('joined_at', sa.DateTime(timezone=True), nullable=False),
                    sa.Column('left_at', sa.DateTime(timezone=True)),
                    sa.CheckConstraint("role IN ('owner', 'member')", name='membership_role'),
                    sa.CheckConstraint('left_at IS NULL OR left_at >= joined_at', name='membership_dates'),
                    sa.UniqueConstraint('household_id', 'id', name='uq_membership_household_id'))
    op.create_index('ix_memberships_user_id', 'memberships', ['user_id'])
    op.create_index('uq_active_membership', 'memberships', ['household_id','user_id'], unique=True,
                    postgresql_where=sa.text('left_at IS NULL'))
    op.create_table('sessions', *identity_columns(),
                    sa.Column('user_id', sa.Uuid(), sa.ForeignKey('users.id'), nullable=False),
                    sa.Column('token_digest', sa.String(64), nullable=False, unique=True),
                    sa.Column('csrf_token', sa.String(100), nullable=False),
                    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
                    sa.Column('revoked_at', sa.DateTime(timezone=True)))
    op.create_index('ix_sessions_user_id', 'sessions', ['user_id'])
    op.create_table('login_limits', sa.Column('id', sa.Uuid(), primary_key=True),
                    sa.Column('key', sa.String(64), nullable=False, unique=True),
                    sa.Column('attempts', sa.Integer(), nullable=False),
                    sa.Column('reset_at', sa.DateTime(timezone=True), nullable=False))
    op.create_index('ix_login_limits_reset_at', 'login_limits', ['reset_at'])


def downgrade():
    for table in ['login_limits', 'sessions', 'memberships', 'households', 'users']:
        op.drop_table(table)

"""Drop passwords, login rate limits and member roles: users are chosen by name.

Password hashes are deleted for good. Downgrading restores the columns, not the credentials.
"""
from alembic import op
import sqlalchemy as sa
revision = '0023'
down_revision = '0022'
branch_labels = None
depends_on = None


def upgrade():
    op.drop_table('login_limits')
    op.drop_column('users', 'password_hash')
    op.drop_constraint('membership_role', 'memberships', type_='check')
    op.drop_column('memberships', 'role')


def downgrade():
    # Every member becomes an owner so that no household is left without one.
    op.add_column('memberships', sa.Column('role', sa.String(10), nullable=False, server_default='owner'))
    op.alter_column('memberships', 'role', server_default=None)
    op.create_check_constraint('membership_role', 'memberships', "role IN ('owner', 'member')")
    # Not a valid Argon2 hash, so nobody can sign in until a password is provisioned again.
    op.add_column('users', sa.Column('password_hash', sa.String(512), nullable=False, server_default='!'))
    op.alter_column('users', 'password_hash', server_default=None)
    op.create_table('login_limits', sa.Column('id', sa.Uuid(), primary_key=True),
                    sa.Column('key', sa.String(64), nullable=False, unique=True),
                    sa.Column('attempts', sa.Integer(), nullable=False),
                    sa.Column('reset_at', sa.DateTime(timezone=True), nullable=False))
    op.create_index('ix_login_limits_reset_at', 'login_limits', ['reset_at'])

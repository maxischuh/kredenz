"""Household-scoped voting rounds and private individual votes."""
from alembic import op
import sqlalchemy as sa

revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def records():
    return [sa.Column('id',sa.Uuid(),primary_key=True),sa.Column('revision',sa.Integer(),nullable=False),
            sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),sa.Column('household_id',sa.Uuid(),nullable=False)]


def upgrade():
    op.create_table('rounds',*records(),sa.Column('week_start',sa.Date(),nullable=False),sa.Column('state',sa.String(10),nullable=False),
        sa.ForeignKeyConstraint(['household_id'],['households.id']),
        sa.UniqueConstraint('household_id','id',name='uq_round_household_id'),
        sa.UniqueConstraint('household_id','week_start',name='uq_round_week'),
        sa.CheckConstraint("state IN ('draft','open','closed')",name='round_valid_state'),
        sa.CheckConstraint('EXTRACT(ISODOW FROM week_start) = 1',name='round_monday'))
    op.create_table('round_members',*records(),sa.Column('round_id',sa.Uuid(),nullable=False),sa.Column('membership_id',sa.Uuid(),nullable=False),sa.Column('active',sa.Boolean(),nullable=False),
        sa.ForeignKeyConstraint(['household_id','round_id'],['rounds.household_id','rounds.id']),
        sa.ForeignKeyConstraint(['household_id','membership_id'],['memberships.household_id','memberships.id']),
        sa.UniqueConstraint('household_id','round_id','membership_id',name='uq_round_member'))
    op.create_table('round_recipes',*records(),sa.Column('round_id',sa.Uuid(),nullable=False),sa.Column('recipe_id',sa.Uuid(),nullable=False),sa.Column('version_id',sa.Uuid(),nullable=False),
        sa.ForeignKeyConstraint(['household_id','round_id'],['rounds.household_id','rounds.id']),
        sa.ForeignKeyConstraint(['household_id','recipe_id','version_id'],['recipe_versions.household_id','recipe_versions.recipe_id','recipe_versions.id']),
        sa.UniqueConstraint('household_id','round_id','recipe_id',name='uq_round_recipe'))
    op.create_table('votes',*records(),sa.Column('round_id',sa.Uuid(),nullable=False),sa.Column('membership_id',sa.Uuid(),nullable=False),sa.Column('recipe_id',sa.Uuid(),nullable=False),sa.Column('choice',sa.String(10),nullable=False),
        sa.ForeignKeyConstraint(['household_id','round_id','membership_id'],['round_members.household_id','round_members.round_id','round_members.membership_id']),
        sa.ForeignKeyConstraint(['household_id','round_id','recipe_id'],['round_recipes.household_id','round_recipes.round_id','round_recipes.recipe_id']),
        sa.UniqueConstraint('household_id','round_id','membership_id','recipe_id',name='uq_vote'),
        sa.CheckConstraint("choice IN ('yes','favorite','maybe','no')",name='vote_valid_choice'))


def downgrade():
    for table in ('votes','round_recipes','round_members','rounds'):
        op.drop_table(table)

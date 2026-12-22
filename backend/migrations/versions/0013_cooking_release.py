"""Explicit storage, canonical allergens, diner requirements and release snapshots."""
from datetime import datetime, timezone
from uuid import uuid4
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = '0013'
down_revision = '0012'
branch_labels = None
depends_on = None


def records():
    return [sa.Column('id',sa.Uuid(),primary_key=True),
            sa.Column('revision',sa.Integer(),server_default='1',nullable=False),
            sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),
            sa.Column('household_id',sa.Uuid(),nullable=False)]


def upgrade():
    op.add_column('recipe_workflows', sa.Column('source_digest',sa.String(64),server_default='',nullable=False))
    op.create_table('kitchen_storage',*records(),
        sa.Column('name',sa.String(200),nullable=False),
        sa.Column('capacity',sa.Numeric(14,4),nullable=True),
        sa.Column('unit',sa.String(20),nullable=False),
        sa.Column('confirmed',sa.Boolean(),nullable=False),
        sa.ForeignKeyConstraint(['household_id'],['households.id']),
        sa.UniqueConstraint('household_id','id',name='uq_kitchen_storage_household_id'),
        sa.CheckConstraint('capacity IS NULL OR capacity > 0',name='storage_positive_capacity'))
    op.create_table('kitchen_allergens',*records(),
        sa.Column('name',sa.String(200),nullable=False),
        sa.ForeignKeyConstraint(['household_id'],['households.id']),
        sa.UniqueConstraint('household_id','id',name='uq_kitchen_allergen_household_id'),
        sa.UniqueConstraint('household_id','name',name='uq_kitchen_allergen_name'))
    # Preserve pre-registry labels as household canonical identities, without
    # treating the previous free-text review as a reviewed canonical mapping.
    connection = op.get_bind()
    workflows = sa.table('recipe_workflows',sa.column('id',sa.Uuid()),sa.column('household_id',sa.Uuid()),
                        sa.column('allergens',JSONB()),sa.column('reviewed',sa.Boolean()),sa.column('allergens_reviewed',sa.Boolean()))
    allergens = sa.table('kitchen_allergens',*[
        sa.column('id',sa.Uuid()),sa.column('revision',sa.Integer()),sa.column('updated_at',sa.DateTime(timezone=True)),
        sa.column('household_id',sa.Uuid()),sa.column('name',sa.String(200))])
    identities = {}
    for row in connection.execute(sa.select(workflows.c.id,workflows.c.household_id,workflows.c.allergens)):
        if not row.allergens:
            continue
        mapped = []
        for label in row.allergens:
            key = row.household_id,label
            if key not in identities:
                identities[key] = uuid4()
                connection.execute(sa.insert(allergens).values(id=identities[key],revision=1,updated_at=datetime.now(timezone.utc),
                                   household_id=row.household_id,name=label))
            mapped.append(str(identities[key]))
        connection.execute(sa.update(workflows).where(workflows.c.id == row.id).values(allergens=mapped,reviewed=False,allergens_reviewed=False))
    op.create_table('diner_requirements',*records(),
        sa.Column('membership_id',sa.Uuid(),nullable=True),
        sa.Column('guest_key',sa.String(100),nullable=True),
        sa.Column('excluded_allergens',JSONB(),nullable=False),
        sa.Column('reviewed',sa.Boolean(),nullable=False),
        sa.ForeignKeyConstraint(['household_id'],['households.id']),
        sa.ForeignKeyConstraint(['household_id','membership_id'],['memberships.household_id','memberships.id']),
        sa.UniqueConstraint('household_id','membership_id',name='uq_diner_requirements_member'),
        sa.UniqueConstraint('household_id','guest_key',name='uq_diner_requirements_guest'),
        sa.CheckConstraint('(membership_id IS NOT NULL) <> (guest_key IS NOT NULL)',name='requirements_one_diner'))
    op.create_table('cooking_releases',*records(),
        sa.Column('plan_id',sa.Uuid(),nullable=False),
        sa.Column('actor_membership_id',sa.Uuid(),nullable=False),
        sa.Column('sequence',sa.Integer(),nullable=False),
        sa.Column('input_digest',sa.String(64),nullable=False),
        sa.Column('request_digest',sa.String(64),nullable=False),
        sa.Column('schedule_snapshot',JSONB(),nullable=False),
        sa.ForeignKeyConstraint(['household_id','plan_id'],['plans.household_id','plans.id']),
        sa.ForeignKeyConstraint(['household_id','actor_membership_id'],['memberships.household_id','memberships.id']),
        sa.UniqueConstraint('household_id','plan_id','input_digest',name='uq_cooking_release_inputs'),
        sa.UniqueConstraint('household_id','plan_id','sequence',name='uq_cooking_release_sequence'),
        sa.CheckConstraint('sequence > 0',name='release_positive_sequence'))


def downgrade():
    op.drop_column('recipe_workflows','source_digest')
    for name in ('cooking_releases','diner_requirements','kitchen_allergens','kitchen_storage'):
        op.drop_table(name)

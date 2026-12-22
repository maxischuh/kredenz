"""Persist reviewed kitchen resources, independent cooks and workflow snapshots."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = '0012'
down_revision = '0011'
branch_labels = None
depends_on = None


def records():
    return [sa.Column('id', sa.Uuid(), primary_key=True),
            sa.Column('revision', sa.Integer(), server_default='1', nullable=False),
            sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
            sa.Column('household_id', sa.Uuid(), nullable=False)]


def upgrade():
    op.create_table('kitchen_resources', *records(),
        sa.Column('name', sa.String(200), nullable=False),
        sa.Column('capacity', sa.Integer(), nullable=False),
        sa.Column('windows', JSONB(), nullable=True),
        sa.ForeignKeyConstraint(['household_id'], ['households.id']),
        sa.UniqueConstraint('household_id', 'id', name='uq_kitchen_resource_household_id'),
        sa.CheckConstraint('capacity > 0', name='kitchen_resource_positive_capacity'))
    op.create_table('cook_availability', *records(),
        sa.Column('membership_id', sa.Uuid(), nullable=True),
        sa.Column('guest_key', sa.String(100), nullable=True),
        sa.Column('name', sa.String(200), nullable=False),
        sa.Column('windows', JSONB(), nullable=False),
        sa.ForeignKeyConstraint(['household_id'], ['households.id']),
        sa.ForeignKeyConstraint(['household_id','membership_id'], ['memberships.household_id','memberships.id']),
        sa.UniqueConstraint('household_id','id', name='uq_cook_availability_household_id'),
        sa.UniqueConstraint('household_id','membership_id', name='uq_cook_availability_member'),
        sa.UniqueConstraint('household_id','guest_key', name='uq_cook_availability_guest'),
        sa.CheckConstraint('(membership_id IS NOT NULL) <> (guest_key IS NOT NULL)', name='cook_one_identity'))
    op.create_table('recipe_workflows', *records(),
        sa.Column('recipe_version_id', sa.Uuid(), nullable=False),
        sa.Column('batch_servings', sa.Numeric(14,4), nullable=False),
        sa.Column('reviewed', sa.Boolean(), nullable=False),
        sa.Column('rule_source', sa.Text(), nullable=False),
        sa.Column('cuisines', JSONB(), nullable=False),
        sa.Column('allergens', JSONB(), nullable=False),
        sa.Column('allergens_reviewed', sa.Boolean(), nullable=False),
        sa.Column('steps', JSONB(), nullable=False),
        sa.ForeignKeyConstraint(['household_id','recipe_version_id'], ['recipe_versions.household_id','recipe_versions.id']),
        sa.UniqueConstraint('household_id','id', name='uq_recipe_workflow_household_id'),
        sa.UniqueConstraint('household_id','recipe_version_id', name='uq_recipe_workflow_version'),
        sa.CheckConstraint('batch_servings > 0', name='workflow_positive_batch_servings'))
    op.create_table('workflow_resources', *records(),
        sa.Column('workflow_id', sa.Uuid(), nullable=False),
        sa.Column('resource_id', sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(['household_id','workflow_id'], ['recipe_workflows.household_id','recipe_workflows.id']),
        sa.ForeignKeyConstraint(['household_id','resource_id'], ['kitchen_resources.household_id','kitchen_resources.id']),
        sa.UniqueConstraint('household_id','workflow_id','resource_id', name='uq_workflow_resource'))
    op.create_table('plan_timing', *records(),
        sa.Column('plan_id', sa.Uuid(), nullable=False),
        sa.Column('plan_revision', sa.Integer(), nullable=False),
        sa.Column('settings', JSONB(), nullable=False),
        sa.ForeignKeyConstraint(['household_id','plan_id'], ['plans.household_id','plans.id']),
        sa.UniqueConstraint('household_id','plan_id', name='uq_plan_timing_plan'),
        sa.CheckConstraint('plan_revision > 0', name='timing_positive_plan_revision'))


def downgrade():
    for name in ('plan_timing','workflow_resources','recipe_workflows','cook_availability','kitchen_resources'):
        op.drop_table(name)

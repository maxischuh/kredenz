"""Audit finished-food transitions without restoring physically consumed food."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
revision = '0017'
down_revision = '0016'
branch_labels = None
depends_on = None


def upgrade():
    op.drop_constraint('operation_kind_target','operations',type_='check')
    op.create_check_constraint('operation_kind_target','operations',"(kind = 'shopping_check' AND item_id IS NOT NULL) OR (kind IN ('cooking_batch','meal_consumption','meal_outcome','food_update') AND item_id IS NULL)")
    op.create_table('food_changes',sa.Column('id',sa.Uuid(),primary_key=True),
        sa.Column('revision',sa.Integer(),server_default='1',nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('household_id',sa.Uuid(),nullable=False),sa.Column('food_id',sa.Uuid(),nullable=False),
        sa.Column('actor_membership_id',sa.Uuid(),nullable=False),sa.Column('food_revision',sa.Integer(),nullable=False),sa.Column('action',sa.String(),nullable=False),sa.Column('reason',sa.String(),nullable=False),
        sa.Column('before_snapshot',JSONB(),nullable=False),sa.Column('after_snapshot',JSONB(),nullable=False),
        sa.ForeignKeyConstraint(['household_id','food_id'],['finished_food.household_id','finished_food.id']),
        sa.ForeignKeyConstraint(['household_id','actor_membership_id'],['memberships.household_id','memberships.id']),
        sa.UniqueConstraint('household_id','food_id','food_revision',name='uq_food_change_revision'),
        sa.CheckConstraint('food_revision > 0',name='food_change_positive_revision'),
        sa.CheckConstraint("action IN ('storage','quarantine','release','discard')",name='food_change_valid_action'))


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM food_changes) OR EXISTS (SELECT 1 FROM operations WHERE kind = 'food_update')")):
        raise RuntimeError('Finished-food history exists; use a verified pre-upgrade backup for recovery.')
    op.drop_table('food_changes')
    op.drop_constraint('operation_kind_target','operations',type_='check')
    op.create_check_constraint('operation_kind_target','operations',"(kind = 'shopping_check' AND item_id IS NOT NULL) OR (kind IN ('cooking_batch','meal_consumption','meal_outcome') AND item_id IS NULL)")

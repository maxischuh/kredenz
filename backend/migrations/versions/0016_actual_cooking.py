"""Record actual batches, immutable input use and logical-meal consumption."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
revision = '0016'
down_revision = '0015'
branch_labels = None
depends_on = None


def records():
    return [sa.Column('id',sa.Uuid(),primary_key=True),sa.Column('revision',sa.Integer(),server_default='1',nullable=False),
            sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),sa.Column('household_id',sa.Uuid(),nullable=False)]


def ref(column,table):
    return sa.ForeignKeyConstraint(['household_id',column],[f'{table}.household_id',f'{table}.id'])


def upgrade():
    op.add_column('operations',sa.Column('kind',sa.String(30),nullable=False,server_default='shopping_check'))
    op.alter_column('operations','item_id',nullable=True)
    op.create_foreign_key(None,'operations','households',['household_id'],['id'])
    op.create_check_constraint('operation_kind_target','operations',"(kind = 'shopping_check' AND item_id IS NOT NULL) OR (kind IN ('cooking_batch','meal_consumption','meal_outcome') AND item_id IS NULL)")
    op.add_column('lots',sa.Column('transferred_quantity',sa.Numeric(14,4),nullable=True))
    op.execute('UPDATE lots SET transferred_quantity = quantity WHERE shopping_item_id IS NOT NULL')
    op.create_check_constraint('lot_transfer_audit','lots','(shopping_item_id IS NULL AND transferred_quantity IS NULL) OR (shopping_item_id IS NOT NULL AND transferred_quantity IS NOT NULL AND transferred_quantity >= 0)')
    op.create_table('cooking_batches',*records(),
        sa.Column('actor_membership_id',sa.Uuid(),nullable=False),
        sa.Column('production_id',sa.Uuid(),nullable=True),sa.Column('component_version_id',sa.Uuid(),nullable=True),
        sa.Column('actual_quantity',sa.Numeric(14,4),nullable=False),sa.Column('unit',sa.String(),nullable=False),
        sa.Column('prepared_at',sa.DateTime(timezone=True),nullable=False),sa.Column('completed_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('input_snapshot',JSONB(),nullable=False),ref('actor_membership_id','memberships'),ref('production_id','productions'),ref('component_version_id','component_versions'),
        sa.UniqueConstraint('household_id','id',name='uq_cooking_batch_household'),
        sa.CheckConstraint('(production_id IS NOT NULL) <> (component_version_id IS NOT NULL)',name='cooking_batch_one_identity'),
        sa.CheckConstraint('actual_quantity >= 0 AND prepared_at <= completed_at',name='cooking_batch_valid_actual'))
    op.create_table('cooking_inputs',*records(),sa.Column('batch_id',sa.Uuid(),nullable=False),sa.Column('lot_id',sa.Uuid(),nullable=False),sa.Column('quantity',sa.Numeric(14,4),nullable=False),
        ref('batch_id','cooking_batches'),ref('lot_id','lots'),sa.UniqueConstraint('household_id','batch_id','lot_id',name='uq_cooking_input_lot'),sa.CheckConstraint('quantity > 0',name='cooking_input_positive'))
    op.create_table('finished_food',*records(),sa.Column('batch_id',sa.Uuid(),nullable=False),sa.Column('production_id',sa.Uuid(),nullable=False),
        sa.Column('quantity',sa.Numeric(14,4),nullable=False),sa.Column('status',sa.String(),nullable=False),sa.Column('history',JSONB(),nullable=False),
        ref('batch_id','cooking_batches'),ref('production_id','productions'),sa.UniqueConstraint('household_id','id',name='uq_finished_food_household'),sa.UniqueConstraint('household_id','batch_id',name='uq_finished_food_batch'),
        sa.CheckConstraint('quantity >= 0',name='finished_food_nonnegative'),sa.CheckConstraint("status IN ('available','consumed','discarded','quarantined')",name='finished_food_status'))
    op.create_table('meal_outcomes',*records(),sa.Column('event_id',sa.Uuid(),nullable=False),sa.Column('closed',sa.Boolean(),nullable=False),ref('event_id','meal_events'),sa.UniqueConstraint('household_id','event_id',name='uq_meal_outcome_event'))
    op.create_table('meal_consumption',*records(),sa.Column('event_id',sa.Uuid(),nullable=False),sa.Column('food_id',sa.Uuid(),nullable=False),sa.Column('actor_membership_id',sa.Uuid(),nullable=False),
        sa.Column('quantity',sa.Numeric(14,4),nullable=False),sa.Column('at',sa.DateTime(timezone=True),nullable=False),sa.Column('snapshot',JSONB(),nullable=False),
        ref('event_id','meal_events'),ref('food_id','finished_food'),ref('actor_membership_id','memberships'),sa.CheckConstraint('quantity > 0',name='meal_consumption_positive'))


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM cooking_batches) OR EXISTS (SELECT 1 FROM meal_outcomes) OR EXISTS (SELECT 1 FROM operations WHERE kind <> 'shopping_check')")):
        raise RuntimeError('Actual cooking history exists; use a verified pre-upgrade backup for recovery.')
    for table in ('meal_consumption','meal_outcomes','finished_food','cooking_inputs','cooking_batches'):
        op.drop_table(table)
    op.drop_constraint('lot_transfer_audit','lots',type_='check')
    op.drop_column('lots','transferred_quantity')
    op.drop_constraint('operation_kind_target','operations',type_='check')
    op.drop_constraint('operations_household_id_fkey','operations',type_='foreignkey')
    # Non-shopping operation history cannot be converted into a shopping target.
    # Downgrade refuses data loss; restore a verified pre-upgrade backup instead.
    op.alter_column('operations','item_id',nullable=False)
    op.drop_column('operations','kind')

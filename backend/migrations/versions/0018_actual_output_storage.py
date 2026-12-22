"""Pin canonical physical outputs and explicitly reviewed occupied storage."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
revision = '0018'
down_revision = '0017'
branch_labels = None
depends_on = None


def upgrade():
    op.drop_constraint('operation_kind_target','operations',type_='check')
    op.create_check_constraint('operation_kind_target','operations',"(kind = 'shopping_check' AND item_id IS NOT NULL) OR (kind IN ('cooking_batch','meal_consumption','meal_outcome','food_update','output_placement') AND item_id IS NULL)")
    op.add_column('cooking_batches',sa.Column('output_food_id',sa.Uuid(),nullable=True))
    op.add_column('cooking_batches',sa.Column('output_lot_id',sa.Uuid(),nullable=True))
    op.create_foreign_key('fk_cooking_batch_output_food','cooking_batches','finished_food',['household_id','output_food_id'],['household_id','id'])
    op.create_foreign_key('fk_cooking_batch_output_lot','cooking_batches','lots',['household_id','output_lot_id'],['household_id','id'])
    op.create_unique_constraint('uq_cooking_batch_output_food','cooking_batches',['household_id','output_food_id'])
    op.create_unique_constraint('uq_cooking_batch_output_lot','cooking_batches',['household_id','output_lot_id'])
    op.create_check_constraint('cooking_batch_output_kind','cooking_batches','(output_food_id IS NULL OR (production_id IS NOT NULL AND output_lot_id IS NULL)) AND (output_lot_id IS NULL OR (component_version_id IS NOT NULL AND output_food_id IS NULL))')
    # The immutable operation result is authoritative. Never infer output identity
    # from a caller-editable provenance string, names or quantities.
    op.execute("""UPDATE cooking_batches b SET output_food_id = NULLIF(o.result->>'food_id','')::uuid,
        output_lot_id = NULLIF(o.result->>'lot_id','')::uuid FROM operations o
        WHERE o.kind = 'cooking_batch' AND o.household_id = b.household_id AND o.result->>'id' = b.id::text""")
    op.create_table('output_placements',sa.Column('id',sa.Uuid(),primary_key=True),
        sa.Column('revision',sa.Integer(),server_default='1',nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('household_id',sa.Uuid(),nullable=False),sa.Column('batch_id',sa.Uuid(),nullable=False),
        sa.Column('storage_id',sa.Uuid(),nullable=True),sa.Column('space_quantity',sa.Numeric(14,4),nullable=True),
        sa.Column('unit',sa.String(),nullable=True),sa.Column('state',sa.String(),nullable=True),
        sa.Column('since',sa.DateTime(timezone=True),nullable=False),sa.Column('reviewed_quantity',sa.Numeric(14,4),nullable=False),
        sa.Column('quantity_mode',sa.String(),nullable=False),sa.Column('not_required_confirmed',sa.Boolean(),nullable=False),
        sa.Column('reviewed',sa.Boolean(),nullable=False),sa.Column('rule_source',sa.String(),nullable=False),
        sa.ForeignKeyConstraint(['household_id','batch_id'],['cooking_batches.household_id','cooking_batches.id']),
        sa.ForeignKeyConstraint(['household_id','storage_id'],['kitchen_storage.household_id','kitchen_storage.id']),
        sa.UniqueConstraint('household_id','id',name='uq_output_placement_household'),
        sa.UniqueConstraint('household_id','batch_id',name='uq_output_placement_batch'),
        sa.CheckConstraint('reviewed_quantity > 0 AND (space_quantity IS NULL OR space_quantity > 0)',name='output_placement_positive'),
        sa.CheckConstraint("quantity_mode IN ('fixed','linear_remaining')",name='output_placement_mode'),
        sa.CheckConstraint("state IS NULL OR state IN ('ambient','chilled','frozen')",name='output_placement_state'),
        sa.CheckConstraint('(storage_id IS NULL) = (space_quantity IS NULL) AND (space_quantity IS NULL) = (unit IS NULL) AND (unit IS NULL) = (state IS NULL)',name='output_placement_complete_location'),
        sa.CheckConstraint('NOT not_required_confirmed OR storage_id IS NULL',name='output_placement_exemption'))
    op.create_table('placement_changes',sa.Column('id',sa.Uuid(),primary_key=True),
        sa.Column('revision',sa.Integer(),server_default='1',nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('household_id',sa.Uuid(),nullable=False),sa.Column('placement_id',sa.Uuid(),nullable=False),
        sa.Column('actor_membership_id',sa.Uuid(),nullable=False),sa.Column('placement_revision',sa.Integer(),nullable=False),
        sa.Column('before_snapshot',JSONB(),nullable=True),sa.Column('after_snapshot',JSONB(),nullable=False),
        sa.ForeignKeyConstraint(['household_id','placement_id'],['output_placements.household_id','output_placements.id']),
        sa.ForeignKeyConstraint(['household_id','actor_membership_id'],['memberships.household_id','memberships.id']),
        sa.UniqueConstraint('household_id','placement_id','placement_revision',name='uq_placement_change_revision'),
        sa.CheckConstraint('placement_revision > 0',name='placement_change_positive_revision'))
    # Old free-space numbers may already exclude this now-tracked physical food.
    # Preserve values but require review of the new inclusive tracked-food budget.
    op.execute("""UPDATE kitchen_storage s SET confirmed = false, revision = revision + 1
        WHERE EXISTS (SELECT 1 FROM cooking_batches b LEFT JOIN finished_food f ON f.id = b.output_food_id
            LEFT JOIN lots l ON l.id = b.output_lot_id WHERE b.household_id = s.household_id
            AND ((f.quantity > 0 AND f.status IN ('available','quarantined'))
              OR (l.quantity > 0 AND l.status IN ('available','quarantined'))))""")


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM output_placements) OR EXISTS (SELECT 1 FROM operations WHERE kind = 'output_placement')")):
        raise RuntimeError('Actual storage review exists; use a verified pre-upgrade backup for recovery.')
    op.drop_table('placement_changes')
    op.drop_table('output_placements')
    op.drop_constraint('cooking_batch_output_kind','cooking_batches',type_='check')
    for suffix in ('food','lot'):
        op.drop_constraint('uq_cooking_batch_output_'+suffix,'cooking_batches',type_='unique')
        op.drop_constraint('fk_cooking_batch_output_'+suffix,'cooking_batches',type_='foreignkey')
        op.drop_column('cooking_batches','output_'+suffix+'_id')

    op.drop_constraint('operation_kind_target','operations',type_='check')
    op.create_check_constraint('operation_kind_target','operations',"(kind = 'shopping_check' AND item_id IS NOT NULL) OR (kind IN ('cooking_batch','meal_consumption','meal_outcome','food_update') AND item_id IS NULL)")

"""Retry-safe manual shopping items created without a connection."""
from alembic import op
revision = '0029'
down_revision = '0028'
branch_labels = None
depends_on = None

OTHER = "(kind IN ('cooking_batch','meal_consumption','meal_outcome','food_update','output_placement') AND item_id IS NULL)"


def replace(shopping):
    op.drop_constraint('operation_kind_target', 'operations', type_='check')
    op.create_check_constraint('operation_kind_target', 'operations', f'({shopping} AND item_id IS NOT NULL) OR {OTHER}')


def upgrade():
    replace("kind IN ('shopping_check','shopping_manual')")


def downgrade():
    # The items stay; only their retry records do not fit the older constraint.
    op.execute("DELETE FROM operations WHERE kind = 'shopping_manual'")
    replace("kind = 'shopping_check'")

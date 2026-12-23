"""Cards know their dish type and order, weeks can need side dishes, and a demo household can exist."""
from alembic import op
import sqlalchemy as sa
revision = '0027'
down_revision = '0026'
branch_labels = None
depends_on = None

COUNTS = 'mains BETWEEN 0 AND 7 AND breakfasts BETWEEN 0 AND 7 AND snacks BETWEEN 0 AND 7 AND desserts BETWEEN 0 AND 7'


def upgrade():
    op.add_column('week_needs', sa.Column('sides', sa.Integer(), server_default='0', nullable=False))
    op.drop_constraint('week_needs_counts', 'week_needs')
    op.create_check_constraint('week_needs_counts', 'week_needs', COUNTS+' AND sides BETWEEN 0 AND 7')
    op.add_column('round_recipes', sa.Column('dish_type', sa.String(10)))
    op.add_column('round_recipes', sa.Column('position', sa.Integer()))
    # Earlier votes had no types. A stored type counts; everything else was offered as a main dish.
    op.execute("""
        UPDATE round_recipes AS card SET position = numbered.position, dish_type = coalesce(numbered.dish_type, 'main') FROM (
            SELECT item.id, row_number() OVER (PARTITION BY item.round_id ORDER BY item.id) - 1 AS position,
                   coalesce((SELECT kind FROM jsonb_array_elements_text(facts.dish_types) WITH ORDINALITY AS types(kind, place)
                             WHERE kind IN ('main', 'side', 'breakfast', 'snack', 'dessert') ORDER BY place LIMIT 1), facts.dish_types->>0) AS dish_type
            FROM round_recipes AS item LEFT JOIN recipe_facts AS facts ON facts.household_id = item.household_id AND facts.recipe_id = item.recipe_id
        ) AS numbered WHERE numbered.id = card.id""")
    op.alter_column('round_recipes', 'dish_type', nullable=False)
    op.alter_column('round_recipes', 'position', nullable=False)
    op.add_column('households', sa.Column('demo', sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column('users', sa.Column('demo', sa.String(10)))
    op.create_index('uq_household_demo', 'households', ['demo'], unique=True, postgresql_where=sa.text('demo'))
    op.create_unique_constraint('users_demo_key', 'users', ['demo'])
    op.create_check_constraint('user_demo_role', 'users', "demo IN ('person', 'partner')")


def downgrade():
    op.drop_constraint('user_demo_role', 'users')
    op.drop_constraint('users_demo_key', 'users')
    op.drop_index('uq_household_demo', 'households')
    op.drop_column('users', 'demo')
    op.drop_column('households', 'demo')
    op.drop_column('round_recipes', 'position')
    op.drop_column('round_recipes', 'dish_type')
    op.drop_constraint('week_needs_counts', 'week_needs')
    op.create_check_constraint('week_needs_counts', 'week_needs', COUNTS)
    op.drop_column('week_needs', 'sides')

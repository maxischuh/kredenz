"""A person can choose the cuisine of a recipe, and a round knows which dishes someone asked for."""
from alembic import op
import sqlalchemy as sa
revision = '0028'
down_revision = '0027'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('recipe_facts', sa.Column('own_cuisine', sa.String(20)))
    op.create_check_constraint('recipe_facts_own_cuisine', 'recipe_facts',
        "own_cuisine IN ('asian', 'indian', 'middle_eastern', 'mediterranean', 'italian', 'european', 'mexican', 'american', 'none')")
    op.add_column('round_recipes', sa.Column('wished', sa.Boolean(), server_default=sa.false(), nullable=False))


def downgrade():
    op.drop_column('round_recipes', 'wished')
    op.drop_constraint('recipe_facts_own_cuisine', 'recipe_facts')
    op.drop_column('recipe_facts', 'own_cuisine')

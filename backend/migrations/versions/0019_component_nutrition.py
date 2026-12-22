"""Pin component input nutrition profiles/edible masses and reviewed nutrient retention."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
revision = '0019'
down_revision = '0018'
branch_labels = None
depends_on = None


def upgrade():
    # Existing component versions keep unknown nutrition: no profile, mass or retention is inferred.
    op.add_column('component_versions', sa.Column('nutrient_retention', JSONB(), server_default='{}', nullable=False))
    op.add_column('component_inputs', sa.Column('profile_id', sa.Uuid(), nullable=True))
    op.add_column('component_inputs', sa.Column('edible_g', sa.Numeric(14, 4), nullable=True))
    op.create_foreign_key('fk_component_input_profile', 'component_inputs', 'nutrient_profiles',
                          ['household_id', 'ingredient_id', 'profile_id'], ['household_id', 'ingredient_id', 'id'])
    op.create_check_constraint('component_input_nutrition_pin', 'component_inputs',
                               '(profile_id IS NULL OR ingredient_id IS NOT NULL) AND (edible_g IS NULL OR edible_g >= 0)')


def downgrade():
    op.drop_constraint('component_input_nutrition_pin', 'component_inputs', type_='check')
    op.drop_constraint('fk_component_input_profile', 'component_inputs', type_='foreignkey')
    op.drop_column('component_inputs', 'edible_g')
    op.drop_column('component_inputs', 'profile_id')
    op.drop_column('component_versions', 'nutrient_retention')

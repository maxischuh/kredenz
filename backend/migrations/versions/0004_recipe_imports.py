"""Household-scoped imports, immutable recipe versions and private media."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


def record():
    return [sa.Column('id',sa.Uuid(),primary_key=True),
            sa.Column('revision',sa.Integer(),nullable=False,server_default='1'),
            sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False)]


def upgrade():
    op.create_table('imports', *record(),
        sa.Column('household_id',sa.Uuid(),sa.ForeignKey('households.id'),nullable=False),
        sa.Column('actor_id',sa.Uuid(),sa.ForeignKey('users.id'),nullable=False),
        sa.Column('file_digest',sa.String(64),nullable=False),
        sa.Column('started_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('completed_at',sa.DateTime(timezone=True)),
        sa.Column('status',sa.String(20),nullable=False),sa.Column('counts',JSONB(),nullable=False),
        sa.UniqueConstraint('household_id','id',name='uq_import_household_id'),
        sa.CheckConstraint("status IN ('running','completed','partial','failed')",name='import_status'))
    op.create_table('import_items', *record(),
        sa.Column('household_id',sa.Uuid(),nullable=False),sa.Column('import_id',sa.Uuid(),nullable=False),
        sa.Column('entry_index',sa.Integer(),nullable=False),sa.Column('source_key',sa.Text()),
        sa.Column('result',sa.String(20),nullable=False),sa.Column('error_code',sa.String(100)),
        sa.Column('warnings',JSONB(),nullable=False),
        sa.ForeignKeyConstraint(['household_id','import_id'],['imports.household_id','imports.id']),
        sa.UniqueConstraint('import_id','entry_index',name='uq_import_entry'),
        sa.CheckConstraint("result IN ('created','updated','unchanged','failed') AND entry_index > 0",name='import_item_result'))
    op.create_table('recipes', *record(),
        sa.Column('household_id',sa.Uuid(),sa.ForeignKey('households.id'),nullable=False),
        sa.Column('source',sa.String(20),nullable=False),sa.Column('source_key',sa.Text(),nullable=False),
        sa.Column('current_version_id',sa.Uuid()),sa.Column('archived_at',sa.DateTime(timezone=True)),
        sa.UniqueConstraint('household_id','id',name='uq_recipes_household_id'),
        sa.UniqueConstraint('household_id','source','source_key',name='uq_recipe_source'))
    op.create_table('recipe_versions', *record(),
        sa.Column('household_id',sa.Uuid(),nullable=False),sa.Column('recipe_id',sa.Uuid(),nullable=False),
        sa.Column('digest',sa.String(64),nullable=False),sa.Column('raw_ref',sa.Text(),nullable=False),
        sa.Column('title',sa.Text(),nullable=False),sa.Column('servings',sa.Numeric(14,4)),
        sa.Column('prep_min',sa.Integer()),sa.Column('cook_min',sa.Integer()),sa.Column('total_min',sa.Integer()),
        sa.Column('description',sa.Text()),sa.Column('categories',JSONB(),nullable=False),
        sa.Column('ingredients_raw',sa.Text()),sa.Column('instructions_raw',sa.Text()),
        sa.Column('nutrition_raw',sa.Text()),sa.Column('source_url',sa.Text()),sa.Column('warnings',JSONB(),nullable=False),
        sa.ForeignKeyConstraint(['household_id','recipe_id'],['recipes.household_id','recipes.id']),
        sa.UniqueConstraint('household_id','id',name='uq_version_household_id'),
        sa.UniqueConstraint('household_id','recipe_id','id',name='uq_version_recipe_id'),
        sa.UniqueConstraint('household_id','recipe_id','digest',name='uq_recipe_digest'),
        sa.CheckConstraint('servings IS NULL OR servings > 0',name='version_positive_servings'),
        sa.CheckConstraint('(prep_min IS NULL OR prep_min >= 0) AND (cook_min IS NULL OR cook_min >= 0) AND (total_min IS NULL OR total_min >= 0)',name='version_valid_times'))
    op.create_table('recipe_overrides', *record(),
        sa.Column('household_id',sa.Uuid(),nullable=False),sa.Column('recipe_id',sa.Uuid(),nullable=False),
        sa.Column('field',sa.String(100),nullable=False),sa.Column('value_json',JSONB(),nullable=False),
        sa.Column('based_on_version_id',sa.Uuid(),nullable=False),sa.Column('needs_review',sa.Boolean(),nullable=False),
        sa.ForeignKeyConstraint(['household_id','recipe_id'],['recipes.household_id','recipes.id']),
        sa.ForeignKeyConstraint(['household_id','recipe_id','based_on_version_id'],['recipe_versions.household_id','recipe_versions.recipe_id','recipe_versions.id']),
        sa.UniqueConstraint('household_id','recipe_id','field',name='uq_recipe_override'))
    op.create_table('media', *record(),
        sa.Column('household_id',sa.Uuid(),nullable=False),sa.Column('version_id',sa.Uuid(),nullable=False),
        sa.Column('position',sa.Integer(),nullable=False),sa.Column('mime',sa.String(100),nullable=False),
        sa.Column('storage_key',sa.Text(),nullable=False),sa.Column('thumbnail_key',sa.Text(),nullable=False),
        sa.Column('byte_size',sa.Integer(),nullable=False),
        sa.ForeignKeyConstraint(['household_id','version_id'],['recipe_versions.household_id','recipe_versions.id']),
        sa.UniqueConstraint('household_id','version_id','position',name='uq_media_position'),
        sa.UniqueConstraint('household_id','id',name='uq_media_household_id'),
        sa.CheckConstraint('position >= 0 AND byte_size > 0',name='media_valid_size'))
    op.create_foreign_key('fk_recipe_current_version','recipes','recipe_versions',
                          ['household_id','id','current_version_id'],['household_id','recipe_id','id'])


def downgrade():
    op.drop_constraint('fk_recipe_current_version','recipes',type_='foreignkey')
    for table in ['media','recipe_overrides','recipe_versions','recipes','import_items','imports']:
        op.drop_table(table)

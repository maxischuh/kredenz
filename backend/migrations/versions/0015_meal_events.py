"""Preserve logical meal identity across future immutable plan revisions."""
from alembic import op
import sqlalchemy as sa

revision = '0015'
down_revision = '0014'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('meal_events',
        sa.Column('id',sa.Uuid(),primary_key=True),
        sa.Column('revision',sa.Integer(),server_default='1',nullable=False),
        sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('household_id',sa.Uuid(),nullable=False),
        sa.ForeignKeyConstraint(['household_id'],['households.id']),
        sa.UniqueConstraint('household_id','id',name='uq_meal_event_household_id'))
    op.add_column('meals',sa.Column('event_id',sa.Uuid(),nullable=True))
    # Existing rows keep their original need identity. Do not guess links
    # between pre-feature historical clones from names, dates or portions.
    op.execute('INSERT INTO meal_events (id, revision, updated_at, household_id) SELECT id, 1, updated_at, household_id FROM meals')
    op.execute('UPDATE meals SET event_id = id')
    op.alter_column('meals','event_id',nullable=False)
    op.create_foreign_key('fk_meal_event_household','meals','meal_events',['household_id','event_id'],['household_id','id'])
    op.create_unique_constraint('uq_plan_meal_event','meals',['household_id','plan_id','event_id'])


def downgrade():
    op.drop_constraint('uq_plan_meal_event','meals',type_='unique')
    op.drop_constraint('fk_meal_event_household','meals',type_='foreignkey')
    op.drop_column('meals','event_id')
    op.drop_table('meal_events')

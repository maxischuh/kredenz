"""Who bought a shopping item, and a color of their own for everyone in a household."""
from alembic import op
import sqlalchemy as sa
revision = '0030'
down_revision = '0029'
branch_labels = None
depends_on = None

COLORS = ('orange', 'blue', 'green', 'purple', 'red', 'teal', 'pink', 'gray')


def upgrade():
    op.add_column('shopping_items', sa.Column('purchased_by', sa.Uuid(), nullable=True))
    op.create_foreign_key('fk_shopping_item_buyer', 'shopping_items', 'users', ['purchased_by'], ['id'])
    # The latest recorded tick says who bought what is checked now.
    op.execute("""UPDATE shopping_items item SET purchased_by = latest.actor_id
        FROM (SELECT DISTINCT ON (item_id) item_id, actor_id, result FROM operations
              WHERE kind = 'shopping_check' ORDER BY item_id, (result->>'revision')::int DESC, updated_at DESC) latest
        WHERE latest.item_id = item.id AND item.checked AND item.purchased_qty > 0 AND (latest.result->>'checked')::boolean""")
    distinct_colors(op.get_bind())


def distinct_colors(db):
    """Longest members keep their color; later ones with the same color get the next free one."""
    members = db.execute(sa.text('SELECT household_id, user_id FROM memberships WHERE left_at IS NULL ORDER BY joined_at, id')).all()
    colors = dict(db.execute(sa.text('SELECT user_id, color FROM user_avatars')).all())
    homes, order = {}, []
    for household, user in members:
        homes.setdefault(user, set()).add(household)
        if user not in order:
            order.append(user)
    settled = {}
    for user in order:
        taken = {settled[other] for other in settled if homes[other] & homes[user]}
        color = colors.get(user, 'orange')
        free = [value for value in COLORS if value not in taken]
        settled[user] = free[0] if color in taken and free else color
        if settled[user] != color:
            db.execute(sa.text("""INSERT INTO user_avatars (id, user_id, color, updated_at) VALUES (gen_random_uuid(), :user, :color, now())
                ON CONFLICT (user_id) DO UPDATE SET color = :color, revision = user_avatars.revision + 1, updated_at = now()"""), {'user': user, 'color': settled[user]})


def downgrade():
    # Colors stay as they are; every one of them is valid in the older version.
    op.drop_constraint('fk_shopping_item_buyer', 'shopping_items', type_='foreignkey')
    op.drop_column('shopping_items', 'purchased_by')

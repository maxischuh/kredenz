"""explicit components inventory and shopping"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None


def upgrade():
    op.create_unique_constraint('uq_recipe_ingredient_version_id', 'recipe_ingredients', ['household_id', 'recipe_version_id', 'id'])
    op.create_table('components',
    sa.Column('household_id', sa.Uuid(), nullable=False),
    sa.Column('name', sa.Text(), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('revision', sa.Integer(), server_default='1', nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['household_id'], ['households.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('household_id', 'id', name='uq_component_household_id')
    )
    op.create_table('stores',
    sa.Column('household_id', sa.Uuid(), nullable=False),
    sa.Column('name', sa.Text(), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('revision', sa.Integer(), server_default='1', nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['household_id'], ['households.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('household_id', 'id', name='uq_store_household_id')
    )
    op.create_table('shopping_lists',
    sa.Column('household_id', sa.Uuid(), nullable=False),
    sa.Column('store_id', sa.Uuid(), nullable=True),
    sa.ForeignKeyConstraint(['household_id', 'store_id'], ['stores.household_id', 'stores.id'], name='fk_shopping_list_store'),
    sa.Column('input_digest', sa.String(length=64), nullable=False),
    sa.Column('conflicts', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('component_summary', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('production_ids', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('revision', sa.Integer(), server_default='1', nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['household_id'], ['households.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('household_id', 'id', name='uq_shopping_list_household_id'),
    sa.UniqueConstraint('household_id', name='uq_shopping_list_household')
    )
    op.create_table('component_versions',
    sa.Column('household_id', sa.Uuid(), nullable=False),
    sa.Column('component_id', sa.Uuid(), nullable=False),
    sa.Column('output_quantity', sa.Numeric(precision=14, scale=4), nullable=False),
    sa.Column('unit', sa.String(length=20), nullable=False),
    sa.Column('preparation_variant', sa.String(length=200), nullable=False),
    sa.Column('allergens', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('reuse_confirmed', sa.Boolean(), nullable=False),
    sa.Column('storage_notes', sa.Text(), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('revision', sa.Integer(), server_default='1', nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint('output_quantity > 0', name='component_positive_yield'),
    sa.ForeignKeyConstraint(['household_id', 'component_id'], ['components.household_id', 'components.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('household_id', 'id', name='uq_component_version_household_id')
    )
    op.create_index('ix_component_version_household_component', 'component_versions', ['household_id', 'component_id'], unique=False)
    op.create_table('ingredient_conversions',
    sa.Column('household_id', sa.Uuid(), nullable=False),
    sa.Column('ingredient_id', sa.Uuid(), nullable=False),
    sa.Column('source_qty', sa.Numeric(precision=14, scale=4), nullable=False),
    sa.Column('source_unit', sa.String(length=20), nullable=False),
    sa.Column('target_qty', sa.Numeric(precision=14, scale=4), nullable=False),
    sa.Column('target_unit', sa.String(length=20), nullable=False),
    sa.Column('confirmed', sa.Boolean(), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('revision', sa.Integer(), server_default='1', nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint('source_qty > 0 AND target_qty > 0 AND source_unit <> target_unit', name='conversion_valid_ratio'),
    sa.ForeignKeyConstraint(['household_id', 'ingredient_id'], ['ingredients.household_id', 'ingredients.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('household_id', 'ingredient_id', name='uq_ingredient_conversion')
    )
    op.create_table('sections',
    sa.Column('household_id', sa.Uuid(), nullable=False),
    sa.Column('store_id', sa.Uuid(), nullable=False),
    sa.Column('code', sa.String(length=60), nullable=False),
    sa.Column('label', sa.Text(), nullable=True),
    sa.Column('sort_order', sa.Integer(), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('revision', sa.Integer(), server_default='1', nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint('sort_order >= 0', name='section_nonnegative_order'),
    sa.ForeignKeyConstraint(['household_id', 'store_id'], ['stores.household_id', 'stores.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('household_id', 'store_id', 'code', name='uq_section_store_code'),
    sa.UniqueConstraint('household_id', 'store_id', 'id', name='uq_section_store_id')
    )
    op.create_table('shopping_items',
    sa.Column('household_id', sa.Uuid(), nullable=False),
    sa.Column('list_id', sa.Uuid(), nullable=False),
    sa.Column('ingredient_id', sa.Uuid(), nullable=True),
    sa.Column('identity_key', sa.String(length=200), nullable=False),
    sa.Column('label', sa.Text(), nullable=False),
    sa.Column('state', sa.String(length=80), nullable=False),
    sa.Column('unit', sa.String(length=20), nullable=False),
    sa.Column('category', sa.String(length=50), nullable=False),
    sa.Column('required_qty', sa.Numeric(), nullable=False),
    sa.Column('purchase_qty', sa.Numeric(), nullable=False),
    sa.Column('purchased_qty', sa.Numeric(), nullable=False),
    sa.Column('stock_qty', sa.Numeric(), nullable=False),
    sa.Column('checked', sa.Boolean(), nullable=False),
    sa.Column('manual', sa.Boolean(), nullable=False),
    sa.Column('active', sa.Boolean(), nullable=False),
    sa.Column('production_ids', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('recipe_ids', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('revision', sa.Integer(), server_default='1', nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint('manual OR ingredient_id IS NOT NULL', name='shopping_generated_identity'),
    sa.CheckConstraint('required_qty >= 0 AND purchase_qty >= 0 AND purchased_qty >= 0 AND stock_qty >= 0', name='shopping_nonnegative_quantities'),
    sa.ForeignKeyConstraint(['household_id', 'ingredient_id'], ['ingredients.household_id', 'ingredients.id'], ),
    sa.ForeignKeyConstraint(['household_id', 'list_id'], ['shopping_lists.household_id', 'shopping_lists.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('household_id', 'id', name='uq_shopping_item_household_id'),
    sa.UniqueConstraint('household_id', 'list_id', 'identity_key', name='uq_shopping_item_identity')
    )
    op.create_index('ix_shopping_item_household_list', 'shopping_items', ['household_id', 'list_id'], unique=False)
    op.create_table('component_inputs',
    sa.Column('household_id', sa.Uuid(), nullable=False),
    sa.Column('component_version_id', sa.Uuid(), nullable=False),
    sa.Column('ingredient_id', sa.Uuid(), nullable=True),
    sa.Column('raw_line', sa.Text(), nullable=False),
    sa.Column('purchase_qty', sa.Numeric(precision=14, scale=4), nullable=True),
    sa.Column('edible_qty', sa.Numeric(precision=14, scale=4), nullable=True),
    sa.Column('unit', sa.String(length=20), nullable=True),
    sa.Column('confirmed', sa.Boolean(), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('revision', sa.Integer(), server_default='1', nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint('(purchase_qty IS NULL OR purchase_qty >= 0) AND (edible_qty IS NULL OR edible_qty >= 0)', name='component_input_nonnegative'),
    sa.CheckConstraint('(purchase_qty IS NULL) = (unit IS NULL)', name='component_input_unit_pair'),
    sa.CheckConstraint('NOT confirmed OR (ingredient_id IS NOT NULL AND purchase_qty IS NOT NULL)', name='component_input_confirmation'),
    sa.ForeignKeyConstraint(['household_id', 'component_version_id'], ['component_versions.household_id', 'component_versions.id'], ),
    sa.ForeignKeyConstraint(['household_id', 'ingredient_id'], ['ingredients.household_id', 'ingredients.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_component_input_household_version', 'component_inputs', ['household_id', 'component_version_id'], unique=False)
    op.create_table('lots',
    sa.Column('household_id', sa.Uuid(), nullable=False),
    sa.Column('ingredient_id', sa.Uuid(), nullable=True),
    sa.Column('component_version_id', sa.Uuid(), nullable=True),
    sa.Column('shopping_item_id', sa.Uuid(), nullable=True),
    sa.Column('quantity', sa.Numeric(precision=14, scale=4), nullable=False),
    sa.Column('unit', sa.String(length=20), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('location', sa.Text(), nullable=False),
    sa.Column('provenance', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('available_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('prepared_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('opened_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('cooled_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('frozen_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('thawed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('use_by', sa.DateTime(timezone=True), nullable=True),
    sa.Column('best_before', sa.DateTime(timezone=True), nullable=True),
    sa.Column('deadline_policy', sa.String(length=20), nullable=False),
    sa.Column('rule_source', sa.Text(), nullable=False),
    sa.Column('storage_confirmed', sa.Boolean(), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('revision', sa.Integer(), server_default='1', nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("deadline_policy IN ('unknown','exclusive','not_required') AND ((deadline_policy = 'exclusive') = (use_by IS NOT NULL))", name='lot_valid_deadline'),
    sa.CheckConstraint("status IN ('available','consumed','discarded','quarantined')", name='lot_valid_status'),
    sa.CheckConstraint('(ingredient_id IS NOT NULL) <> (component_version_id IS NOT NULL)', name='lot_one_identity'),
    sa.CheckConstraint('quantity >= 0', name='lot_nonnegative_quantity'),
    sa.ForeignKeyConstraint(['household_id', 'component_version_id'], ['component_versions.household_id', 'component_versions.id'], ),
    sa.ForeignKeyConstraint(['household_id', 'ingredient_id'], ['ingredients.household_id', 'ingredients.id'], ),
    sa.ForeignKeyConstraint(['household_id', 'shopping_item_id'], ['shopping_items.household_id', 'shopping_items.id'], ),
    sa.ForeignKeyConstraint(['household_id'], ['households.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('household_id', 'id', name='uq_lot_household_id')
    )
    op.create_index('ix_lot_household_status', 'lots', ['household_id', 'status'], unique=False)
    op.create_table('product_locations',
    sa.Column('household_id', sa.Uuid(), nullable=False),
    sa.Column('store_id', sa.Uuid(), nullable=False),
    sa.Column('ingredient_id', sa.Uuid(), nullable=False),
    sa.Column('section_id', sa.Uuid(), nullable=True),
    sa.Column('package_qty', sa.Numeric(precision=14, scale=4), nullable=True),
    sa.Column('package_unit', sa.String(length=20), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('revision', sa.Integer(), server_default='1', nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint('(package_qty IS NULL) = (package_unit IS NULL) AND (package_qty IS NULL OR package_qty > 0)', name='product_valid_package'),
    sa.ForeignKeyConstraint(['household_id', 'ingredient_id'], ['ingredients.household_id', 'ingredients.id'], ),
    sa.ForeignKeyConstraint(['household_id', 'store_id', 'section_id'], ['sections.household_id', 'sections.store_id', 'sections.id'], ),
    sa.ForeignKeyConstraint(['household_id', 'store_id'], ['stores.household_id', 'stores.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('household_id', 'store_id', 'ingredient_id', name='uq_product_location')
    )
    op.create_table('allocations',
    sa.Column('household_id', sa.Uuid(), nullable=False),
    sa.Column('lot_id', sa.Uuid(), nullable=False),
    sa.Column('production_id', sa.Uuid(), nullable=False),
    sa.Column('need_key', sa.Text(), nullable=False),
    sa.Column('quantity', sa.Numeric(), nullable=False),
    sa.Column('active', sa.Boolean(), nullable=False),
    sa.Column('manual', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('revision', sa.Integer(), server_default='1', nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint('quantity > 0', name='allocation_positive_quantity'),
    sa.ForeignKeyConstraint(['household_id', 'lot_id'], ['lots.household_id', 'lots.id'], ),
    sa.ForeignKeyConstraint(['household_id', 'production_id'], ['productions.household_id', 'productions.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('household_id', 'lot_id', 'need_key', name='uq_allocation_lot_need')
    )
    op.create_index('ix_allocation_household_active', 'allocations', ['household_id', 'active'], unique=False)
    op.create_table('recipe_components',
    sa.Column('household_id', sa.Uuid(), nullable=False),
    sa.Column('recipe_version_id', sa.Uuid(), nullable=False),
    sa.Column('source_line_id', sa.Uuid(), nullable=False),
    sa.Column('component_version_id', sa.Uuid(), nullable=False),
    sa.Column('output_quantity', sa.Numeric(precision=14, scale=4), nullable=False),
    sa.Column('unit', sa.String(length=20), nullable=False),
    sa.Column('confirmed', sa.Boolean(), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('revision', sa.Integer(), server_default='1', nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint('output_quantity > 0', name='recipe_component_positive_output'),
    sa.ForeignKeyConstraint(['household_id', 'component_version_id'], ['component_versions.household_id', 'component_versions.id'], ),
    sa.ForeignKeyConstraint(['household_id', 'recipe_version_id', 'source_line_id'], ['recipe_ingredients.household_id', 'recipe_ingredients.recipe_version_id', 'recipe_ingredients.id'], ),
    sa.ForeignKeyConstraint(['household_id', 'recipe_version_id'], ['recipe_versions.household_id', 'recipe_versions.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('household_id', 'source_line_id', name='uq_recipe_component_line')
    )
    op.create_index('ix_recipe_component_household_version', 'recipe_components', ['household_id', 'recipe_version_id'], unique=False)
    op.add_column('recipe_ingredients', sa.Column('purchase_confirmed', sa.Boolean(), server_default='false', nullable=False))
    op.execute("UPDATE recipe_ingredients AS r SET purchase_confirmed = true FROM ingredients AS i WHERE r.household_id = i.household_id AND r.ingredient_id = i.id AND r.confirmed AND r.purchase_qty IS NOT NULL AND r.purchase_unit IS NOT NULL AND btrim(r.purchase_unit) <> '' AND r.purchase_unit = btrim(r.purchase_unit) AND i.state <> 'unknown'")
    # Lock the physical lot even for direct SQL writers: concurrent reservations
    # cannot both consume the same remaining stock outside the HTTP household lock.
    op.execute("""
        CREATE FUNCTION check_allocation_capacity() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE stock numeric; assigned numeric;
        BEGIN
            SELECT quantity INTO stock FROM lots WHERE household_id = NEW.household_id AND id = NEW.lot_id FOR UPDATE;
            IF NOT FOUND THEN RETURN NEW; END IF;
            SELECT COALESCE(SUM(quantity), 0) INTO assigned FROM allocations
                WHERE household_id = NEW.household_id AND lot_id = NEW.lot_id AND active AND id <> NEW.id;
            IF NEW.active THEN assigned := assigned + NEW.quantity; END IF;
            IF assigned > stock THEN
                RAISE EXCEPTION USING ERRCODE = '23514', CONSTRAINT = 'allocation_stock_capacity', MESSAGE = 'Active reservations exceed stock.';
            END IF;
            RETURN NEW;
        END $$;
        CREATE TRIGGER allocation_capacity BEFORE INSERT OR UPDATE ON allocations FOR EACH ROW EXECUTE FUNCTION check_allocation_capacity();
        CREATE FUNCTION check_reserved_lot() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE assigned numeric;
        BEGIN
            SELECT COALESCE(SUM(quantity), 0) INTO assigned FROM allocations
                WHERE household_id = NEW.household_id AND lot_id = NEW.id AND active;
            IF assigned > NEW.quantity OR (assigned > 0 AND NEW.unit <> OLD.unit) THEN
                RAISE EXCEPTION USING ERRCODE = '23514', CONSTRAINT = 'lot_reserved_capacity', MESSAGE = 'The lot has active reservations.';
            END IF;
            RETURN NEW;
        END $$;
        CREATE TRIGGER reserved_lot BEFORE UPDATE ON lots FOR EACH ROW EXECUTE FUNCTION check_reserved_lot();
    """)


def downgrade():
    op.execute('DROP TRIGGER reserved_lot ON lots; DROP FUNCTION check_reserved_lot(); DROP TRIGGER allocation_capacity ON allocations; DROP FUNCTION check_allocation_capacity();')
    op.drop_column('recipe_ingredients', 'purchase_confirmed')
    op.drop_index('ix_recipe_component_household_version', table_name='recipe_components')
    op.drop_table('recipe_components')
    op.drop_constraint('uq_recipe_ingredient_version_id', 'recipe_ingredients', type_='unique')
    op.drop_index('ix_allocation_household_active', table_name='allocations')
    op.drop_table('allocations')
    op.drop_table('product_locations')
    op.drop_index('ix_lot_household_status', table_name='lots')
    op.drop_table('lots')
    op.drop_index('ix_component_input_household_version', table_name='component_inputs')
    op.drop_table('component_inputs')
    op.drop_index('ix_shopping_item_household_list', table_name='shopping_items')
    op.drop_table('shopping_items')
    op.drop_table('sections')
    op.drop_table('ingredient_conversions')
    op.drop_index('ix_component_version_household_component', table_name='component_versions')
    op.drop_table('component_versions')
    op.drop_table('shopping_lists')
    op.drop_table('stores')
    op.drop_table('components')

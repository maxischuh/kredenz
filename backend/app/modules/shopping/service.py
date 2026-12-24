"""Consolidated revisioned lists; reads never mutate reservations or purchases."""
from decimal import Decimal, localcontext
from uuid import UUID, uuid4

from sqlalchemy import select

from app.core.errors import fail
from app.modules.inventory.models import Allocation
from app.modules.inventory.quantities import InventoryConflict, Quantity, decimal_context
from app.modules.inventory.service import revision, scoped, touch
from app.modules.nutrition.models import Ingredient
from app.modules.plans.service import get_plan
from app.modules.recipes.nutrition import decimal_string as ds

from . import engine
from .calculations import DEFAULT_SECTIONS, round_purchase
from .models import ProductLocation, Section, ShoppingItem, ShoppingList, Store
from .schemas import ProductLocationView, SectionView, ShoppingConflict, ShoppingItemView, ShoppingSection, ShoppingView, StoreView


def store_view(db, row):
    sections = db.scalars(select(Section).where(Section.household_id == row.household_id, Section.store_id == row.id).order_by(Section.sort_order, Section.id)).all()
    products = db.scalars(select(ProductLocation).where(ProductLocation.household_id == row.household_id, ProductLocation.store_id == row.id).order_by(ProductLocation.ingredient_id)).all()
    return StoreView(id=row.id, revision=row.revision, name=row.name,
                     sections=[SectionView.model_validate(section, from_attributes=True) for section in sections],
                     products=[ProductLocationView(ingredient_id=product.ingredient_id, revision=product.revision, section_id=product.section_id,
                               package_qty=ds(product.package_qty), package_unit=product.package_unit) for product in products])


def stores(db, household_id):
    return [store_view(db, row) for row in db.scalars(select(Store).where(Store.household_id == household_id).order_by(Store.name, Store.id))]


def create_store(db, household_id, body, now):
    row = Store(household_id=household_id, name=body.name, updated_at=now)
    db.add(row)
    db.flush()
    for index, code in enumerate(DEFAULT_SECTIONS):
        db.add(Section(household_id=household_id, store_id=row.id, code=code, sort_order=index, updated_at=now))
    db.flush()
    return store_view(db, row)


def save_store(db, household_id, id, body, now):
    row = scoped(db, Store, household_id, id)
    revision(row, body.expected_revision)
    existing = {section.id: section for section in db.scalars(select(Section).where(Section.household_id == household_id, Section.store_id == id))}
    supplied = [section.id for section in body.sections if section.id]
    if set(supplied)-set(existing):
        fail(404, 'NOT_FOUND', 'The store section was not found.')
    if len(set(supplied)) != len(supplied) or set(supplied) != set(existing):
        fail(422, 'INVALID_STORE_SECTIONS', 'Retain every existing section exactly once; append named custom sections as needed.')
    for index, section in enumerate(body.sections):
        if section.id:
            record = existing[section.id]
            if record.code not in DEFAULT_SECTIONS and section.label is None:
                fail(422, 'INVALID_STORE_SECTIONS', 'Custom sections require a name.')
            record.label, record.sort_order = section.label, index
            touch(record, now)
        else:
            if section.label is None:
                fail(422, 'INVALID_STORE_SECTIONS', 'New sections require a name.')
            db.add(Section(household_id=household_id, store_id=id, code='custom-'+str(uuid4()), label=section.label, sort_order=index, updated_at=now))
    row.name = body.name
    touch(row, now)
    db.flush()
    return store_view(db, row)


def save_product(db, household_id, store_id, ingredient_id, body, now):
    scoped(db, Store, household_id, store_id)
    scoped(db, Ingredient, household_id, ingredient_id)
    if body.section_id:
        section = db.scalar(select(Section).where(Section.household_id == household_id, Section.store_id == store_id, Section.id == body.section_id))
        if section is None:
            fail(404, 'NOT_FOUND', 'The store section was not found.')
    row = db.scalar(select(ProductLocation).where(ProductLocation.household_id == household_id, ProductLocation.store_id == store_id, ProductLocation.ingredient_id == ingredient_id))
    revision(row, body.expected_revision)
    fields = dict(section_id=body.section_id, package_qty=Decimal(body.package_qty) if body.package_qty else None, package_unit=body.package_unit)
    if row is None:
        row = ProductLocation(household_id=household_id, store_id=store_id, ingredient_id=ingredient_id, updated_at=now, **fields)
        db.add(row)
    else:
        for field, value in fields.items():
            setattr(row, field, value)
        touch(row, now)
    db.flush()
    return ProductLocationView(ingredient_id=ingredient_id, revision=row.revision, section_id=row.section_id,
                               package_qty=ds(row.package_qty), package_unit=row.package_unit)


def get_list(db, household_id, now=None):
    row = db.scalar(select(ShoppingList).where(ShoppingList.household_id == household_id))
    if row is None and now is not None:
        row = ShoppingList(household_id=household_id, input_digest='', updated_at=now)
        db.add(row)
        db.flush()
    return row


def approved_plan(db, household_id, plan_id):
    row = get_plan(db, household_id, plan_id)
    if row.state != 'confirmed':
        fail(409, 'SHOPPING_REQUIRES_CONFIRMED_PLAN', 'Confirm the weekly selection before generating shopping demand.')
    return row


def item_view(item, package=None, conversion=None):
    with localcontext() as context:
        context.prec = 40
        outstanding = max(Decimal(0), item.required_qty-item.purchased_qty)
        purchase = round_purchase(Quantity(outstanding, item.unit), package, conversion)
        total_purchase = item.purchased_qty+purchase.purchase.value
        # Packages describe the whole amount, so buying them does not change the number.
        packages = round_purchase(Quantity(total_purchase, item.unit), package, conversion).packages
        return ShoppingItemView(id=item.id, revision=item.revision, ingredient_id=item.ingredient_id, label=item.label,
                               state=item.state, unit=item.unit, category=item.category, gross_qty=ds(item.required_qty+item.stock_qty),
                               stock_qty=ds(item.stock_qty), required_qty=ds(item.required_qty), purchase_qty=ds(total_purchase),
                               purchased_qty=ds(item.purchased_qty), outstanding_qty=ds(outstanding), leftover_qty=ds(max(Decimal(0), total_purchase-item.required_qty)),
                               packages=packages, checked=item.checked, manual=item.manual,
                               purchased_by=item.purchased_by if item.checked and item.purchased_qty else None,
                               production_ids=item.production_ids, recipe_ids=item.recipe_ids)


def purchase_options(db, household_id, store_id):
    section_views = ([SectionView(id=None, code=code, label=None, sort_order=index) for index, code in enumerate(DEFAULT_SECTIONS)]
                     if store_id is None else store_view(db, scoped(db, Store, household_id, store_id)).sections)
    products = {row.ingredient_id: row for row in db.scalars(select(ProductLocation).where(ProductLocation.household_id == household_id,
                                                         ProductLocation.store_id == store_id))} if store_id else {}
    return section_views, products, engine.conversions_for(db, household_id)


def view(db, household, plan_id, store_id=None):
    plan = approved_plan(db, household.id, plan_id)
    row = get_list(db, household.id)
    selected = store_id if store_id is not None else row.store_id if row else None
    sections, products, conversions = purchase_options(db, household.id, selected)
    buckets = {section.code: [] for section in sections}
    by_id = {section.id: section.code for section in sections}
    conflicts = [ShoppingConflict.model_validate(item) for item in row.conflicts] if row else []
    if row:
        for item in db.scalars(select(ShoppingItem).where(ShoppingItem.household_id == household.id, ShoppingItem.list_id == row.id, ShoppingItem.active.is_(True)).order_by(ShoppingItem.id)):
            location = products.get(item.ingredient_id)
            package = Quantity(location.package_qty, location.package_unit) if location and location.package_qty is not None else None
            key = engine.stock.StockKey('ingredient', str(item.ingredient_id), item.state) if item.ingredient_id else None
            try:
                result = item_view(item, package, conversions.get(key))
            except InventoryConflict as exc:
                if not any(conflict.code == exc.code and conflict.source_id == str(item.id) for conflict in conflicts):
                    conflicts.append(ShoppingConflict(code=exc.code, source_id=str(item.id)))
                result = item_view(item)
            code = by_id.get(location.section_id) if location and location.section_id else None
            code = code or (item.category if item.category in buckets else 'miscellaneous')
            buckets[code].append(result)
    return ShoppingView(list_id=row.id if row else None, revision=row.revision if row else 0, plan_id=plan.id, plan_revision=plan.revision,
                        store_id=selected, stale=row is None or row.input_digest != engine.input_digest(db, household) or row.store_id != selected,
                        sections=[ShoppingSection(id=section.id, code=section.code, label=section.label, items=buckets[section.code]) for section in sections],
                        conflicts=conflicts, components=row.component_summary if row else [])


@decimal_context
def recalculate(db, household, plan_id, body, now):
    plan = approved_plan(db, household.id, plan_id)
    revision(plan, body.expected_revision)
    row = get_list(db, household.id)
    revision(row, body.expected_list_revision)
    sections, products, conversions = purchase_options(db, household.id, body.store_id)
    digest = engine.input_digest(db, household)
    if row and row.input_digest == digest and row.store_id == body.store_id:
        return view(db, household, plan_id)
    calculated = engine.calculate(db, household)
    new_list = row is None
    row = row or get_list(db, household.id, now)
    existing = {item.identity_key: item for item in db.scalars(select(ShoppingItem).where(ShoppingItem.household_id == household.id, ShoppingItem.list_id == row.id))}
    present, conflicts = set(), list(calculated.conflicts)
    for group in calculated.groups:
        ingredient = db.get(Ingredient, UUID(group.key.identity))
        key = f'{ingredient.id}:{group.required.unit}'
        present.add(key)
        item = existing.get(key)
        fresh = item is None
        if fresh:
            item = ShoppingItem(id=uuid4(), revision=1, manual=False, household_id=household.id, list_id=row.id, ingredient_id=ingredient.id, identity_key=key,
                                label=ingredient.canonical_name, state=ingredient.state, unit=group.required.unit,
                                required_qty=Decimal(0), purchase_qty=Decimal(0), purchased_qty=Decimal(0), stock_qty=Decimal(0),
                                production_ids=[], recipe_ids=[], updated_at=now)
            db.add(item)
        fields = dict(label=ingredient.canonical_name, category=ingredient.category, state=ingredient.state,
                      required_qty=group.required.value, stock_qty=calculated.gross[(group.key, group.required.unit)]-group.required.value,
                      active=True, production_ids=list(group.production_ids), recipe_ids=list(group.recipe_ids),
                      checked=item.purchased_qty >= group.required.value)
        for field, value in fields.items():
            setattr(item, field, value)
        location = products.get(ingredient.id)
        package = Quantity(location.package_qty, location.package_unit) if location and location.package_qty is not None else None
        try:
            item.purchase_qty = Decimal(item_view(item, package, conversions.get(group.key)).purchase_qty)
        except InventoryConflict as exc:
            conflicts.append(ShoppingConflict(code=exc.code, source_id=str(item.id)))
            item.purchase_qty = max(item.required_qty, item.purchased_qty)
        if not fresh:
            touch(item, now)
    for key, item in existing.items():
        if not item.manual and key not in present:
            if item.purchased_qty:
                conflicts.append(ShoppingConflict(code='SHOPPING_RETAINED_PURCHASE', source_id=str(item.id), params={'quantity': ds(item.purchased_qty), 'unit': item.unit, 'label': item.label, 'ingredient_id': str(item.ingredient_id)}))
            item.active = False
            item.required_qty, item.stock_qty = Decimal(0), Decimal(0)
            item.checked = True
            touch(item, now)
    persist_allocations(db, household.id, calculated, now)
    row.input_digest, row.store_id = digest, body.store_id
    row.conflicts = [conflict.model_dump(mode='json') for conflict in conflicts]
    row.component_summary = [component.model_dump(mode='json') for component in calculated.components]
    row.production_ids = list(calculated.production_ids)
    if not new_list:
        touch(row, now)
    db.flush()
    row.input_digest = engine.input_digest(db, household)
    db.flush()
    return view(db, household, plan_id)


def create_manual(db, household_id, body, now):
    new_list = get_list(db, household_id) is None
    row = get_list(db, household_id, now)
    quantity = Quantity(Decimal(body.quantity), body.unit).normalized()
    item = ShoppingItem(household_id=household_id, list_id=row.id, identity_key='manual:'+str(uuid4()),
                        label=body.label, state='as_sold', category=body.category, unit=quantity.unit,
                        required_qty=quantity.value, purchase_qty=quantity.value, purchased_qty=Decimal(0), stock_qty=Decimal(0),
                        manual=True, checked=False, production_ids=[], recipe_ids=[], updated_at=now)
    db.add(item)
    if not new_list:
        touch(row, now)
    db.flush()
    return item_view(item)


def patch_manual(db, household_id, id, body, now):
    item = scoped(db, ShoppingItem, household_id, id)
    revision(item, body.expected_revision)
    if not item.manual:
        fail(409, 'SHOPPING_GENERATED_ITEM', 'Correct recipe purchases or stock before recalculating a generated item.')
    quantity = Quantity(Decimal(body.quantity), body.unit).normalized()
    if quantity.unit != item.unit and item.purchased_qty:
        fail(409, 'ITEM_UNIT_CONFLICT', 'Resolve the recorded purchase before changing its unit dimension.')
    item.label, item.category, item.unit = body.label, body.category, quantity.unit
    item.required_qty = quantity.value
    item.purchase_qty = max(item.required_qty, item.purchased_qty)
    item.checked = item.purchased_qty >= item.required_qty
    touch(item, now)
    touch(db.get(ShoppingList, item.list_id), now)
    db.flush()
    return item_view(item)


def archive_manual(db, household_id, id, expected_revision, now):
    item = scoped(db, ShoppingItem, household_id, id)
    revision(item, expected_revision)
    if not item.manual:
        fail(409, 'SHOPPING_GENERATED_ITEM', 'Generated items follow confirmed production demand.')
    item.active = False
    touch(item, now)
    touch(db.get(ShoppingList, item.list_id), now)


def persist_allocations(db, household_id, calculated, now):
    # Release this consolidated calculation's old reservations before rebuilding.
    # The lot-capacity trigger also checks direct SQL and concurrent writers.
    old_allocations = {(allocation.lot_id, allocation.need_key): allocation for allocation in db.scalars(select(Allocation).where(Allocation.household_id == household_id))}
    for allocation in old_allocations.values():
        if allocation.active and not allocation.manual:
            allocation.active = False
            touch(allocation, now)
    db.flush()
    for assignment in calculated.allocations:
        key = (UUID(assignment.lot_id), assignment.need_id)
        allocation = old_allocations.get(key)
        if allocation and allocation.active and allocation.manual:
            continue
        if allocation is None:
            allocation = Allocation(household_id=household_id, lot_id=key[0], production_id=UUID(assignment.production_id), need_key=key[1],
                                    quantity=assignment.lot_quantity.value, active=True, updated_at=now)
            db.add(allocation)
        else:
            allocation.quantity, allocation.active = assignment.lot_quantity.value, True
            allocation.manual = False
            allocation.updated_at = now
    db.flush()

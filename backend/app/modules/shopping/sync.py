"""Transactional desired-state edits with actor-scoped immutable retry results."""
import hashlib
import json
from decimal import Decimal

from sqlalchemy import select

from app.core.errors import fail
from app.modules.accounts.models import User
from app.modules.inventory.quantities import Quantity, decimal_context
from app.modules.inventory.service import scoped, touch

from . import engine, service
from .models import Operation, ProductLocation, ShoppingItem, ShoppingList
from .schemas import ShoppingItemView


def previous_result(db, actor_id, body, kind, content):
    """Return a stored result for an exact retry, plus the digest of this request."""
    # The router already holds the household lock and has checked membership.
    # Serialize this actor across households too: operation IDs are actor-wide.
    db.scalar(select(User).where(User.id == actor_id).with_for_update())
    digest = hashlib.sha256(json.dumps({**content, **body.model_dump(mode='json')},
                                       sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    previous = db.scalar(select(Operation).where(Operation.actor_id == actor_id,
                         Operation.client_operation_id == body.client_operation_id))
    if previous and (previous.kind != kind or previous.request_digest != digest):
        fail(409, 'OPERATION_ID_REUSED', 'Use a new operation ID for different request content.')
    return ShoppingItemView.model_validate(previous.result) if previous else None, digest


def create_manual(db, household_id, actor_id, body, now):
    if body.client_operation_id is None:
        return service.create_manual(db, household_id, body, now)
    previous, digest = previous_result(db, actor_id, body, 'shopping_manual', {'household_id': str(household_id)})
    if previous:
        return previous
    result = service.create_manual(db, household_id, body, now)
    db.add(Operation(actor_id=actor_id, household_id=household_id, item_id=result.id, kind='shopping_manual',
                     client_operation_id=body.client_operation_id, request_digest=digest,
                     result=result.model_dump(mode='json'), updated_at=now))
    db.flush()
    return result


@decimal_context
def check_item(db, household, actor_id, item_id, body, now):
    previous, digest = previous_result(db, actor_id, body, 'shopping_check',
                                       {'household_id': str(household.id), 'item_id': str(item_id)})
    if previous:
        return previous

    item = scoped(db, ShoppingItem, household.id, item_id)
    if not item.active:
        fail(409, 'SHOPPING_ITEM_REMOVED', 'This item was removed; refresh and review the current list.')
    if body.expected_revision != item.revision and item.checked != body.checked:
        fail(409, 'REVISION_CONFLICT', 'Refresh the item and review the conflicting change.',
             params={'current_revision': item.revision})
    row = db.get(ShoppingList, item.list_id)
    product = db.scalar(select(ProductLocation).where(ProductLocation.household_id == household.id,
                        ProductLocation.store_id == row.store_id, ProductLocation.ingredient_id == item.ingredient_id)) if row.store_id and item.ingredient_id else None
    package = Quantity(product.package_qty, product.package_unit) if product and product.package_qty is not None else None
    conversion = engine.conversions_for(db, household.id).get(engine.stock.StockKey('ingredient', str(item.ingredient_id), item.state)) if item.ingredient_id else None
    changed = item.checked != body.checked
    if changed:
        if item.required_qty == 0:
            fail(409, 'SHOPPING_NO_PURCHASE_REQUIRED', 'Stock already covers this demand; no purchase can be unchecked.')
        if not item.manual and row.input_digest != engine.input_digest(db, household):
            fail(409, 'SHOPPING_STALE', 'Review changed production inputs and recalculate before recording a purchase.')
        try:
            target = service.item_view(item, package, conversion).purchase_qty
        except engine.stock.InventoryConflict as exc:
            fail(409, exc.code, 'Review the purchase package unit before recording a purchase.')
        # Checking records the displayed rounded target. Unchecking explicitly
        # removes remaining purchase credit; transferred physical stock is separate.
        item.purchased_qty = Decimal(target) if body.checked else Decimal(0)
        item.checked = body.checked
        item.purchased_by = actor_id if body.checked else None
        touch(item, now)
        touch(row, now)
    try:
        result = service.item_view(item, package, conversion)
    except engine.stock.InventoryConflict:
        result = service.item_view(item)
    if changed:
        item.purchase_qty = Decimal(result.purchase_qty)
    db.add(Operation(actor_id=actor_id, household_id=household.id, item_id=item.id,
                     client_operation_id=body.client_operation_id, request_digest=digest,
                     result=result.model_dump(mode='json'), updated_at=now))
    db.flush()
    return result

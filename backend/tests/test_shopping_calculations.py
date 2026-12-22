"""Synthetic reference cases for shopping; no recipe or inventory fixtures from users."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D, localcontext

import pytest

from app.modules.inventory.allocation import Lot, Need, Reservation, StockKey, allocate
from app.modules.inventory.quantities import Conversion, InventoryConflict, Quantity, convert
from app.modules.shopping.calculations import (
    DEFAULT_SECTIONS, ComponentBatch, ComponentInput, RetainedItem, expand_components,
    group_needs, reconcile, round_purchase, route_groups,
)

MONDAY = datetime(2027, 1, 4, tzinfo=timezone.utc)
PEPPER = StockKey('ingredient', 'pepper', 'raw')
TOMATO = StockKey('ingredient', 'tomato', 'raw')
SAUCE = StockKey('component', 'sauce-v1', 'cooked-diced-unseasoned')


def qty(value, unit='g'):
    return Quantity(D(value), unit)


def need(id, amount, *, key=PEPPER, unit='g', day=0, production=None):
    return Need(id, production or id, key, qty(amount, unit), MONDAY+timedelta(days=day),
                MONDAY+timedelta(days=day+1), ('recipe-'+id,))


def lot(id, amount, *, key=PEPPER, unit='g', **kwargs):
    return Lot(id, key, qty(amount, unit), MONDAY-timedelta(days=1),
               deadline_policy='not_required', storage_confirmed=True, **kwargs)


def sauce_batch():
    return ComponentBatch('batch-1', SAUCE.identity, SAUCE.state, qty('1000'),
                          (need('monday', '600', key=SAUCE), need('tuesday', '400', key=SAUCE, day=1)),
                          (ComponentInput('tomato-line', TOMATO, qty('1200'), True, '1.2 kg tomatoes'),), True)


def test_sauce_is_expanded_once_after_prepared_component_deduction():
    batch = sauce_batch()
    full = expand_components([batch], [])
    assert full.residual_batches[batch.id] == qty('1000')
    grouped = group_needs(full.ingredients)
    assert len(grouped) == 1
    assert grouped[0].required == qty('1200')
    assert grouped[0].production_ids == ('monday', 'tuesday')
    # Only Tuesday's stock is available; it cannot be assigned backwards to Monday.
    prepared = replace(lot('prepared', '200', key=SAUCE), available_at=MONDAY+timedelta(days=1))
    reduced = expand_components([batch], [prepared])
    assert reduced.residual_batches[batch.id] == qty('800')
    assert group_needs(reduced.ingredients)[0].required == qty('960')
    assert [(a.lot_id, a.need_id, a.assigned.value) for a in reduced.allocations.allocations] == [('prepared', 'tuesday', D(200))]
    assert reduced.allocations.rejected['monday'] == (('prepared', 'LOT_NOT_READY'),)


def test_existing_tuesday_reservation_is_credited_before_any_automatic_allocation():
    result = expand_components([sauce_batch()], [lot('prepared', '200', key=SAUCE)], [Reservation('prepared', 'tuesday', D(200))])
    assert result.allocations.allocations[0].need_id == 'tuesday'
    assert result.allocations.remaining['monday'] == qty('600')
    assert result.allocations.remaining['tuesday'] == qty('200')
    assert group_needs(result.ingredients)[0].required == qty('960')
    with pytest.raises(InventoryConflict, match='RESERVATION_EXCEEDS_DEMAND'):
        expand_components([sauce_batch()], [lot('prepared', '500', key=SAUCE)], [Reservation('prepared', 'tuesday', D(500))])


def test_component_stock_cannot_be_subtracted_twice_across_explicit_batches():
    first = replace(sauce_batch(), needs=(need('a', '600', key=SAUCE),))
    second = replace(first, id='batch-2', needs=(need('b', '400', key=SAUCE, day=1),))
    result = expand_components([first, second], [lot('prepared', '200', key=SAUCE)])
    assert sum(a.lot_quantity.value for a in result.allocations.allocations) == 200
    assert group_needs(result.ingredients)[0].required.value == 960


def test_shared_component_inputs_must_be_available_before_the_single_batch_starts():
    expanded = expand_components([sauce_batch()], [])
    assert {need.needed_at for need in expanded.ingredients} == {MONDAY}
    assert {need.consumption_end for need in expanded.ingredients} == {MONDAY+timedelta(days=2)}
    future_tomatoes = replace(lot('future', '1200', key=TOMATO), available_at=MONDAY+timedelta(days=1))
    allocated = allocate(expanded.ingredients, [future_tomatoes])
    assert not allocated.allocations
    assert sum(quantity.value for quantity in allocated.remaining.values()) == 1200


def test_component_versions_and_variants_do_not_share_stock():
    other = StockKey('component', 'sauce-v2', SAUCE.state)
    result = expand_components([sauce_batch()], [lot('different-version', '1000', key=other)])
    assert result.allocations.allocations == ()
    assert group_needs(result.ingredients)[0].required == qty('1200')
    with pytest.raises(InventoryConflict, match='COMPONENT_REUSE_UNCONFIRMED'):
        replace(sauce_batch(), reuse_confirmed=False)
    with pytest.raises(InventoryConflict, match='COMPONENT_VERSION_CONFLICT'):
        replace(sauce_batch(), preparation_variant='pureed')


def test_unconfirmed_component_input_stays_unresolved_instead_of_becoming_zero():
    batch = sauce_batch()
    batch = replace(batch, inputs=(replace(batch.inputs[0], confirmed=False),))
    result = expand_components([batch], [])
    assert not result.ingredients
    assert len(result.unresolved) == 2
    assert {u.code for u in result.unresolved} == {'COMPONENT_INPUT_UNRESOLVED'}
    assert {u.raw_line for u in result.unresolved} == {'1.2 kg tomatoes'}
    # A fully covered component does not need new inputs.
    assert not expand_components([batch], [lot('prepared', '1000', key=SAUCE)]).unresolved


def test_reviewed_zero_purchase_does_not_create_an_empty_shopping_item():
    batch = sauce_batch()
    batch = replace(batch, inputs=(replace(batch.inputs[0], purchase=qty('0')),))
    result = expand_components([batch], [])
    assert not result.ingredients and not result.unresolved


def test_pepper_net_packages_and_leftover():
    needs = [need('a', '300'), need('b', '200'), need('c', '250')]
    assert group_needs(needs)[0].required == qty('750')
    allocation = allocate(needs, [lot('on-hand', '150')])
    remaining = [replace(n, quantity=allocation.remaining[n.id]) for n in needs]
    grouped = group_needs(remaining)
    assert grouped[0].required == qty('600')
    result = round_purchase(grouped[0].required, qty('500'))
    assert result.net == qty('600')
    assert result.packages == 2
    assert result.purchase == qty('1000')
    assert result.leftover == qty('400')
    assert round_purchase(qty('600')).purchase == qty('600')
    assert round_purchase(qty('0'), qty('500')).packages == 0


def test_metric_normalization_and_unresolved_count_are_separate():
    needs = [need('a', '1', unit='l'), need('b', '250', unit='ml'), need('c', '2', unit='piece')]
    groups = group_needs(needs)
    assert [(g.required.value, g.required.unit) for g in groups] == [(D(1250), 'ml'), (D(2), 'piece')]
    assert convert(qty('2', 'piece'), 'g') is None
    assert convert(qty('2', 'piece'), 'g', Conversion(qty('1', 'piece'), qty('125'), False)) is None
    conversion = Conversion(qty('1', 'piece'), qty('125'), True)
    assert convert(qty('2', 'piece'), 'kg', conversion) == qty('.25', 'kg')
    groups = group_needs([need('count', '2', unit='piece'), need('weight', '250')], {PEPPER: conversion})
    assert groups[0].required == qty('500')
    assert len(groups) == 1
    # Confirmation is per ingredient/state, never shared with another food.
    assert len(group_needs([need('count', '2', unit='piece'), need('weight', '250')], {TOMATO: conversion})) == 2


def test_raw_cooked_dry_and_drained_states_remain_separate():
    states = ('raw', 'cooked', 'dry', 'drained')
    needs = [need(state, '10', key=StockKey('ingredient', 'beans', state)) for state in states]
    assert len(group_needs(needs)) == 4
    result = allocate(needs, [lot('raw-only', '40', key=StockKey('ingredient', 'beans', 'raw'))])
    assert result.remaining['raw'] == qty('0')
    assert all(result.remaining[state] == qty('10') for state in states if state != 'raw')


def test_earliest_usable_expiry_and_stable_ties():
    needs = [need('tomorrow', '60', day=1), need('today', '90')]
    later = replace(lot('late', '100'), use_by=MONDAY+timedelta(days=3), deadline_policy='exclusive')
    earlier = replace(lot('early', '100'), use_by=MONDAY+timedelta(days=1), deadline_policy='exclusive')
    result = allocate(needs, [later, earlier])
    assert [(a.need_id, a.lot_id, a.assigned.value) for a in result.allocations] == [('today', 'early', D(90)), ('tomorrow', 'late', D(60))]
    assert result.rejected['tomorrow'] == (('early', 'LOT_EXPIRES_BEFORE_CONSUMPTION'),)
    assert allocate(needs[::-1], [earlier, later]) == result


@pytest.mark.parametrize(('change', 'reason'), [
    ({'status': 'discarded'}, 'LOT_UNAVAILABLE'),
    ({'status': 'consumed'}, 'LOT_UNAVAILABLE'),
    ({'status': 'quarantined'}, 'LOT_UNAVAILABLE'),
    ({'storage_confirmed': False}, 'LOT_STORAGE_UNCONFIRMED'),
    ({'deadline_policy': 'unknown'}, 'LOT_DEADLINE_UNKNOWN'),
    ({'available_at': MONDAY+timedelta(seconds=1)}, 'LOT_NOT_READY'),
    ({'deadline_policy': 'exclusive', 'use_by': MONDAY+timedelta(hours=12)}, 'LOT_EXPIRES_BEFORE_CONSUMPTION'),
    ({'quantity': qty('2', 'piece')}, 'LOT_UNIT_UNRESOLVED'),
])
def test_invalid_lots_are_visible_and_never_deducted(change, reason):
    result = allocate([need('a', '100')], [replace(lot('invalid', '100'), **change)])
    assert not result.allocations
    assert result.remaining['a'] == qty('100')
    assert result.rejected == {'a': (('invalid', reason),)}


def test_best_before_is_not_silently_an_exclusive_expiry_or_a_safety_confirmation():
    stock = replace(lot('stock', '100'), deadline_policy='unknown', best_before=MONDAY-timedelta(days=1))
    result = allocate([need('a', '100')], [stock])
    assert result.remaining['a'] == qty('100')
    assert result.rejected['a'][0][1] == 'LOT_DEADLINE_UNKNOWN'


def test_reservations_other_calculations_are_retained_and_cannot_exceed_stock():
    stock = lot('stock', '100')
    result = allocate([need('a', '100')], [stock], [Reservation('stock', 'other-production', D(70))])
    assert result.remaining['a'] == qty('70')
    assert result.allocations[0].lot_quantity == qty('30')
    with pytest.raises(InventoryConflict, match='STOCK_OVERALLOCATED'):
        allocate([need('a', '100')], [stock], [Reservation('stock', 'other', D(101))])


def test_stock_arithmetic_does_not_inherit_a_callers_low_decimal_precision():
    with localcontext() as context:
        context.prec = 6
        result = allocate([need('a', '150.0001')], [lot('stock', '150.0001')], [Reservation('stock', 'other', D('50'))])
    assert result.allocations[0].lot_quantity == qty('100.0001')
    assert result.remaining['a'] == qty('50')


def test_confirmed_conversion_tracks_reservation_in_original_lot_unit():
    conversion = Conversion(qty('1', 'piece'), qty('125'), True)
    result = allocate([need('a', '200')], [lot('counted', '2', unit='piece')], conversions={PEPPER: conversion})
    assert result.allocations[0].lot_quantity == qty('1.6', 'piece')
    assert result.remaining['a'] == qty('0')
    assert round_purchase(qty('200'), qty('1', 'piece'), conversion).purchase == qty('250')
    with pytest.raises(InventoryConflict, match='PACKAGE_UNIT_UNRESOLVED'):
        round_purchase(qty('200'), qty('1', 'piece'))


def test_manual_items_and_purchased_quantities_survive_replanning():
    manual = RetainedItem('manual', qty('2', 'piece'), qty('0', 'piece'), manual=True)
    assert reconcile(manual, None) == manual
    bought = RetainedItem('generated', qty('500'), qty('500'))
    assert bought.checked
    smaller = reconcile(bought, qty('300'))
    assert smaller.checked and smaller.purchased == qty('500')
    increased = reconcile(bought, qty('750'))
    assert not increased.checked and increased.outstanding == qty('250')
    removed = reconcile(bought, None)
    assert not removed.active and removed.purchased == qty('500')
    restored = reconcile(removed, qty('600'))
    assert restored.active and restored.outstanding == qty('100')


def test_default_route_ids_are_locale_independent_with_frozen_last_and_overrides_first():
    needs = [need('peppers', '300'), need('tomatoes', '200', key=TOMATO)]
    groups = group_needs(needs)
    route = route_groups(groups, {PEPPER: 'frozen', TOMATO: 'unknown'})
    assert tuple(route) == DEFAULT_SECTIONS
    assert tuple(route)[-1] == 'frozen'
    assert route['frozen'][0].key == PEPPER
    assert route['miscellaneous'][0].key == TOMATO
    override = route_groups(groups, {PEPPER: 'frozen'}, {PEPPER: 'produce'})
    assert override['produce'][0].key == PEPPER
    assert not override['frozen']
    custom = ('custom-aisle', 'miscellaneous', 'produce', 'frozen')
    assert tuple(route_groups(groups, {}, {PEPPER: 'custom-aisle'}, custom)) == custom


@pytest.mark.parametrize('bad', ['-1', 'NaN', 'Infinity', '-Infinity'])
def test_invalid_quantities_reject_before_calculation(bad):
    with pytest.raises(InventoryConflict, match='INVALID_QUANTITY'):
        qty(bad)


def test_duplicate_ids_cannot_double_expand_or_allocate():
    with pytest.raises(InventoryConflict, match='DUPLICATE_STOCK_INPUT'):
        allocate([need('a', '10'), need('a', '10')], [])
    with pytest.raises(InventoryConflict, match='DUPLICATE_STOCK_INPUT'):
        group_needs([need('a', '10'), need('a', '10')])
    with pytest.raises(InventoryConflict, match='DUPLICATE_COMPONENT_BATCH'):
        expand_components([sauce_batch(), sauce_batch()], [])


@pytest.mark.parametrize('count', [3, 6, 18, 49])
def test_component_shares_preserve_total_at_package_boundary(count):
    batch = replace(sauce_batch(), output=qty(str(count)),
                    needs=tuple(need(str(i), '1', key=SAUCE) for i in range(count)),
                    inputs=(ComponentInput('line', TOMATO, qty('1200'), True, 'Synthetic tomatoes'),))
    full = expand_components([batch], [])
    assert group_needs(full.ingredients)[0].required == qty('1200')
    assert round_purchase(group_needs(full.ingredients)[0].required, qty('1200')).packages == 1
    # Per-production provenance and stock reservations remain independently usable.
    assert len(full.ingredients) == count
    assert {row.production_id for row in full.ingredients} == {str(i) for i in range(count)}


def test_production_shares_multiply_before_dividing_and_retain_total():
    from app.modules.inventory.quantities import scaled_shares
    with localcontext() as context:
        context.prec = 40
        assert scaled_shares(D(1200), (D(1),), D(3)) == (D(400),)
        shares = scaled_shares(D(1), (D(1),)*18, D(18))
        assert sum(shares) == 1
        assert all(share > 0 for share in shares)

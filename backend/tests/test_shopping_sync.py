"""Synthetic PostgreSQL acceptance for idempotent shopping desired states."""
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.shopping.models import Operation, ShoppingItem
from test_accounts import client
from test_imports import imports_api
from test_shopping_api import prepare, ingredient, map_lines, plan_for, recalc, all_items


def manual(a, root):
    response = a.post(root+'/shopping-items/manual', json={'label': 'Synthetic extra', 'quantity': '2', 'unit': 'count'})
    assert response.status_code == 201, response.text
    return response.json()


def check(a, root, item, checked=True, *, operation=None, revision=None):
    body = {'client_operation_id': str(operation or uuid4()),
            'expected_revision': item['revision'] if revision is None else revision, 'checked': checked}
    response = a.patch(root+'/shopping-items/'+item['id'], json=body)
    return response, body


def test_exact_replay_returns_original_result_before_revision_checks(imports_api):
    _, engine, ids, _, a = imports_api
    root = f'/api/v1/households/{ids["x"]}'
    item = manual(a, root)
    first, body = check(a, root, item)
    assert first.status_code == 200, first.text
    assert first.json()['revision'] == item['revision']+1
    assert first.json()['purchased_qty'] == '2'
    undone, _ = check(a, root, first.json(), False)
    assert undone.status_code == 200 and not undone.json()['checked']
    assert a.patch(root+'/shopping-items/'+item['id'], json=body).json() == first.json()
    reused = a.patch(root+'/shopping-items/'+item['id'], json={**body, 'checked': False})
    assert reused.status_code == 409 and reused.json()['error']['code'] == 'OPERATION_ID_REUSED'
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Operation)) == 2


def test_stale_identical_outcome_is_accepted_but_conflicting_edit_is_not(imports_api):
    _, _, ids, _, a = imports_api
    root = f'/api/v1/households/{ids["x"]}'
    original = manual(a, root)
    current, _ = check(a, root, original)
    same, same_body = check(a, root, original)
    assert same.status_code == 200 and same.json() == current.json()
    assert a.patch(root+'/shopping-items/'+original['id'], json=same_body).json() == same.json()
    conflict, _ = check(a, root, original, False)
    assert conflict.status_code == 409 and conflict.json()['error']['code'] == 'REVISION_CONFLICT'
    # A different item is independent of this conflict.
    other = manual(a, root)
    assert check(a, root, other)[0].status_code == 200


def test_concurrent_retries_change_revision_once_and_actor_ids_are_independent(imports_api):
    _, engine, ids, app, a = imports_api
    root = f'/api/v1/households/{ids["x"]}'
    item = manual(a, root)
    operation = str(uuid4())
    body = {'client_operation_id': operation, 'expected_revision': item['revision'], 'checked': True}
    duplicate = client(app, 'a')
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda api: api.patch(root+'/shopping-items/'+item['id'], json=body), [a, duplicate]))
    assert all(result.status_code == 200 for result in results)
    assert results[0].json() == results[1].json()
    assert results[0].json()['revision'] == item['revision']+1
    b = client(app, 'b')
    assert b.patch(root+'/shopping-items/'+item['id'], json=body).status_code == 200
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Operation)) == 2


def test_private_history_still_requires_membership_and_origin_csrf(imports_api):
    _, _, ids, app, a = imports_api
    root = f'/api/v1/households/{ids["x"]}'
    item = manual(a, root)
    first, body = check(a, root, item)
    assert first.status_code == 200
    c = client(app, 'c')
    assert c.patch(root+'/shopping-items/'+item['id'], json=body).status_code == 404
    assert a.patch(root+'/shopping-items/'+item['id'], json=body, headers={'origin': 'https://other.invalid'}).status_code == 403
    assert a.patch(root+'/shopping-items/'+item['id'], json=body, headers={'x-csrf-token': ''}).status_code == 403
    b = client(app, 'b')
    own = b.patch(root+'/shopping-items/'+item['id'], json={**body, 'client_operation_id': str(uuid4())})
    assert own.status_code == 200
    membership = next(member for member in a.get(root+'/members').json() if member['login'] == 'synthetic-b')
    assert a.delete(root.replace('/households/', '/admin/households/')+'/members/'+membership['membership_id']).status_code == 204
    assert b.patch(root+'/shopping-items/'+item['id'], json=body).status_code == 404


def test_checked_package_credit_and_explicit_undo_recalculate_remaining_target(imports_api):
    _, _, _, _, a = imports_api
    root, _, purchases = prepare(imports_api, '600 g synthetic input')
    food = ingredient(a, root)
    map_lines(a, root, purchases, food['id'], ['600'])
    store = a.post(root+'/stores', json={'name': 'Synthetic store'}).json()
    assert a.put(root+f'/stores/{store["id"]}/products/{food["id"]}', json={
        'expected_revision': 0, 'package_qty': '500', 'package_unit': 'g'}).status_code == 200
    path, _ = plan_for(a, root, purchases)
    first_list = recalc(a, path, store=store['id'])
    item = all_items(first_list)[0]
    bought, _ = check(a, root, item)
    assert bought.status_code == 200, bought.text
    assert bought.json()['purchased_qty'] == '1000' and bought.json()['outstanding_qty'] == '0'
    # The line reads the same before and after the tick.
    assert (bought.json()['purchase_qty'], bought.json()['packages']) == (item['purchase_qty'], item['packages']) == ('1000', 2)
    assert all_items(a.get(path+'/shopping').json())[0]['packages'] == 2
    undone, _ = check(a, root, bought.json(), False)
    assert undone.status_code == 200 and undone.json()['purchased_qty'] == '0'
    assert undone.json()['purchase_qty'] == '1000' and undone.json()['packages'] == 2
    # Changed production inputs cannot silently buy from an obsolete list.
    detail = a.get(root+'/recipes/'+purchases['recipe_id']).json()
    assert a.patch(root+'/recipes/'+purchases['recipe_id'], json={
        'expected_revision': detail['revision'], 'overrides': {'servings': '2'}}).status_code == 200
    stale, _ = check(a, root, undone.json())
    assert stale.status_code == 409 and stale.json()['error']['code'] == 'SHOPPING_STALE'


def test_rejects_non_boolean_checked_and_removed_items(imports_api):
    _, _, ids, _, a = imports_api
    root = f'/api/v1/households/{ids["x"]}'
    item = manual(a, root)
    body = {'client_operation_id': str(uuid4()), 'expected_revision': item['revision'], 'checked': 'true'}
    assert a.patch(root+'/shopping-items/'+item['id'], json=body).status_code == 422
    assert a.delete(root+'/shopping-items/'+item['id']+'/manual?expected_revision=1').status_code == 204
    removed, _ = check(a, root, item)
    assert removed.status_code == 409 and removed.json()['error']['code'] == 'SHOPPING_ITEM_REMOVED'


def test_operation_id_cannot_be_reused_for_another_item(imports_api):
    _, _, ids, _, a = imports_api
    root = f'/api/v1/households/{ids["x"]}'
    first, second = manual(a, root), manual(a, root)
    result, body = check(a, root, first)
    assert result.status_code == 200
    changed = a.patch(root+'/shopping-items/'+second['id'], json=body)
    assert changed.status_code == 409 and changed.json()['error']['code'] == 'OPERATION_ID_REUSED'


def test_stock_covered_demand_cannot_be_unchecked_as_a_purchase(imports_api):
    from test_shopping_api import add_stock
    _, _, _, _, a = imports_api
    root, _, purchases = prepare(imports_api, '100 g synthetic input')
    food = ingredient(a, root)
    map_lines(a, root, purchases, food['id'], ['100'])
    add_stock(a, root, food['id'], amount='100')
    path, _ = plan_for(a, root, purchases)
    item = all_items(recalc(a, path))[0]
    assert item['checked'] and item['required_qty'] == '0'
    result, _ = check(a, root, item, False)
    assert result.status_code == 409 and result.json()['error']['code'] == 'SHOPPING_NO_PURCHASE_REQUIRED'


def test_manual_item_retry_returns_the_first_item_instead_of_adding_it_twice(imports_api):
    _, engine, ids, app, a = imports_api
    root = f'/api/v1/households/{ids["x"]}'
    path = root+'/shopping-items/manual'
    body = {'client_operation_id': str(uuid4()), 'label': 'Synthetic offline extra', 'quantity': '1.5', 'unit': 'kg', 'category': 'produce'}
    first = a.post(path, json=body)
    assert first.status_code == 201, first.text
    assert first.json()['required_qty'] == '1500'
    checked, _ = check(a, root, first.json())
    assert checked.status_code == 200
    # An uncertain retry stays the original answer even after later edits.
    retried = a.post(path, json=body)
    assert retried.status_code == 201 and retried.json() == first.json()
    reused = a.post(path, json={**body, 'quantity': '2'})
    assert reused.status_code == 409 and reused.json()['error']['code'] == 'OPERATION_ID_REUSED'
    crossed, _ = check(a, root, first.json(), operation=body['client_operation_id'])
    assert crossed.status_code == 409 and crossed.json()['error']['code'] == 'OPERATION_ID_REUSED'
    duplicate = client(app, 'a')
    concurrent = {**body, 'client_operation_id': str(uuid4()), 'label': 'Synthetic concurrent extra'}
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda api: api.post(path, json=concurrent), [a, duplicate]))
    assert [result.status_code for result in results] == [201, 201] and results[0].json() == results[1].json()
    with Session(engine) as db:
        labels = db.scalars(select(ShoppingItem.label).order_by(ShoppingItem.label)).all()
        assert labels == ['Synthetic concurrent extra', 'Synthetic offline extra']
    assert client(app, 'c').post(path, json=body).status_code == 404


def test_the_list_says_who_bought_an_item(imports_api):
    _, _, ids, app, a = imports_api
    root, b = f'/api/v1/households/{ids["x"]}', client(app, 'b')
    item = manual(a, root)
    assert item['purchased_by'] is None
    bought, _ = check(b, root, item)
    assert bought.json()['purchased_by'] == str(ids['b'])
    # Ticking what is already bought changes neither the item nor its buyer.
    again, _ = check(a, root, bought.json())
    assert again.json()['purchased_by'] == str(ids['b'])
    undone, _ = check(a, root, again.json(), False)
    assert undone.json()['purchased_by'] is None
    assert check(a, root, undone.json())[0].json()['purchased_by'] == str(ids['a'])


def test_the_migration_finds_earlier_buyers(imports_api):
    from sqlalchemy import text
    from importlib import import_module
    _, engine, ids, app, a = imports_api
    root, b = f'/api/v1/households/{ids["x"]}', client(app, 'b')
    kept, undone = manual(a, root), manual(a, root)
    check(b, root, kept)
    check(b, root, check(b, root, undone)[0].json(), False)
    source = open(import_module('pathlib').Path(__file__).parents[1]/'migrations/versions/0030_buyers_and_distinct_colors.py').read()
    statement = source.split('op.execute("""')[1].split('""")')[0]
    with engine.begin() as connection:
        connection.execute(text('UPDATE shopping_items SET purchased_by = NULL'))
        connection.exec_driver_sql(statement)
        rows = dict(connection.execute(text('SELECT id, purchased_by FROM shopping_items')).all())
    assert {str(key): value for key, value in rows.items()} == {kept['id']: ids['b'], undone['id']: None}

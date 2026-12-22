"""Reviewed component workflows schedule residual component preparation once for all consumers."""
from copy import deepcopy
from decimal import Decimal as D
from math import ceil
from datetime import datetime, timezone

from test_accounts import client
from test_actual_cooking import batch, completed  # noqa: F401
from test_cooking_release import ready
from test_imports import imports_api  # noqa: F401
from test_inventory import component
from test_shopping_api import recalc


def workflow(**fields):
    body = {'expected_revision': 0, 'reviewed': True, 'rule_source': 'Synthetic reviewed component preparation', 'prepared_step': 'simmer',
            'deadline_policy': 'exclusive', 'use_by_minutes': 2880, 'storage_not_required_confirmed': True,
            'steps': [{'key': 'prep', 'label': 'Synthetic prepare sauce', 'kind': 'active', 'duration_minutes': 30, 'active_cooks': 1},
                      {'key': 'simmer', 'label': 'Synthetic simmer sauce', 'kind': 'passive', 'duration_minutes': 20, 'active_cooks': 0, 'predecessors': ['prep']}]}
    body.update(fields)
    return body


def shortfall(imports_api):
    """A recipe line replaced by a component whose stock is one gram short."""
    _, _, _, app, a = imports_api
    root, plan, _, _, stock = ready(imports_api)
    app.state.clock = lambda: datetime(2027, 1, 3, 15, tzinfo=timezone.utc)
    a = client(app, 'a')
    definition = component(a, root, stock['ingredient_id'])
    recipe_id = next(card['id'] for card in a.get(root+'/recipes').json()['items'] if card['title'] == plan['meals'][0]['title'])
    line = a.get(root+'/recipes/'+recipe_id+'/purchases').json()['lines'][0]
    assert a.put(root+'/recipe-ingredients/'+line['id']+'/purchase', json={'expected_revision': line['revision'],
        'component_version_id': definition['id'], 'quantity': '100', 'unit': 'g', 'confirmed': True}).status_code == 200
    version = plan['meals'][0]['recipe_version_id']
    profile = a.get(root+'/recipe-versions/'+version+'/workflow').json()
    review = {key: value for key, value in profile.items() if key not in ('revision', 'recipe_version_id', 'needs_review')}
    review['expected_revision'] = profile['revision']
    assert a.put(root+'/recipe-versions/'+version+'/workflow', json=review).status_code == 200
    # Preparation must also be possible before the recipe's own production window.
    assert a.post(root+'/kitchen/cooks', json={'guest_key': 'synthetic-helper', 'name': 'Synthetic helper', 'windows': [
        {'start': '2027-01-03T16:00:00Z', 'end': '2027-01-03T18:00:00Z'}]}).status_code == 201
    return root, plan, definition, a


def reasons(view):
    return {(row['code'], row['reason']) for row in view['conflicts']}


def test_unreviewed_component_blocks_and_a_reviewed_workflow_is_scheduled_before_every_consumer(imports_api):
    root, plan, definition, a = shortfall(imports_api)
    path = root+'/plans/'+plan['id']
    url = root+f'/component-versions/{definition["id"]}/workflow'
    assert a.get(url).json() is None
    blocked = a.get(path+'/schedule').json()
    assert not blocked['can_approve'] and ('NEEDS_REVIEW', 'COMPONENT_WORKFLOW_UNREVIEWED') in reasons(blocked)
    saved = a.put(url, json=workflow())
    assert saved.status_code == 200, saved.text
    assert saved.json()['needs_review'] is False and saved.json()['output_quantity'] == definition['output_quantity']
    assert a.get(url).json() == saved.json()
    residual = D(recalc(a, path)['components'][0]['residual_qty'])
    assert residual > 0  # no component lot exists, so the whole requirement needs preparation
    scheduled = a.get(path+'/schedule').json()
    steps = [row for row in scheduled['steps'] if row['component_version_id'] == definition['id']]
    batches = ceil(residual/D(definition['output_quantity']))  # whole reviewed batches, never a partial recipe
    assert len(steps) == 2*batches and all(row['production_id'] is None for row in steps)
    assert {row['label'] for row in steps} == {'Synthetic prepare sauce', 'Synthetic simmer sauce'}
    prepared = max(row['end'] for row in steps)
    consumers = [row for row in scheduled['steps'] if row['production_id']]
    assert consumers and all(row['start'] >= prepared for row in consumers)
    assert scheduled['can_approve'], scheduled['conflicts']
    assert a.get(path+'/schedule').json() == scheduled


def test_shelf_life_storage_review_and_stale_or_foreign_requests_are_explicit(imports_api):
    root, plan, definition, a = shortfall(imports_api)
    path = root+'/plans/'+plan['id']
    url = root+f'/component-versions/{definition["id"]}/workflow'
    short = a.put(url, json=workflow(use_by_minutes=60))
    assert short.status_code == 200
    expired = a.get(path+'/schedule').json()
    assert not expired['can_approve'] and ('EXPIRY', 'CONSUMPTION') in reasons(expired)
    long = a.put(url, json=workflow(expected_revision=1, use_by_minutes=2880, storage_not_required_confirmed=False))
    assert long.status_code == 200
    unreviewed = a.get(path+'/schedule').json()
    assert not unreviewed['can_approve'] and ('NEEDS_REVIEW', 'COMPONENT_STORAGE_UNREVIEWED') in reasons(unreviewed)
    assert unreviewed['input_digest'] != expired['input_digest']
    open_ended = a.put(url, json=workflow(expected_revision=2, deadline_policy='not_required', use_by_minutes=None))
    assert open_ended.status_code == 200 and a.get(path+'/schedule').json()['input_digest'] != unreviewed['input_digest']
    assert a.put(url, json=workflow(expected_revision=1)).status_code == 409
    cycle = deepcopy(workflow(expected_revision=3))
    cycle['steps'][0]['predecessors'] = ['simmer']
    assert a.put(url, json=cycle).status_code == 422
    assert a.put(url, json=workflow(expected_revision=3, prepared_step='absent')).status_code == 422
    assert a.put(url, json=workflow(expected_revision=3, use_by_minutes=None)).status_code == 422
    other = client(imports_api[3], 'c')
    foreign = f'/api/v1/households/{imports_api[2]["y"]}/component-versions/{definition["id"]}/workflow'
    assert other.get(foreign).status_code == 404 and other.put(foreign, json=workflow()).status_code == 404

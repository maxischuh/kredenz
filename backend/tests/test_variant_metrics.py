"""Real variant metric inputs: opted-in targets, reviewed cuisines and reviewed labor only."""
from datetime import date, datetime, timezone
from decimal import Decimal as D
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.nutrition.models import NutrientProfile, RecipeIngredient
from app.modules.planner import metrics as m
from app.modules.planner.scoring import PersonDay
from test_accounts import NOW, client
from test_imports import imports_api  # noqa: F401
from test_planner_api import setup, variants


def meal(day, production, slot='dinner', *diners):
    return m.PlannedMeal(date.fromisoformat(day), slot, production, tuple(diners) or (('a', D(1)),))


def test_person_days_use_only_opted_in_members_and_manual_meals_are_incomplete():
    meals = [meal('2027-01-04', 'p1', 'lunch', ('a', D(1)), ('b', D(2))), meal('2027-01-04', 'p2', 'dinner', ('a', D(1)))]
    serving = {'r': {'protein_g': D(10), 'fibre_g': None}}
    days = m.person_days(meals, {'p1': 'r', 'p2': 'r'}, serving, {'a': m.Target(D(40), None)})
    assert days == (PersonDay(D(20), None, D(40), None, True),)  # b never opted in; fibre has no target
    unknown = m.person_days(meals, {'p1': 'r', 'p2': 'manual'}, serving, {'a': m.Target(D(40), None)})
    assert unknown[0].complete is False and unknown[0].protein is None
    needs_fibre = m.person_days(meals, {'p1': 'r', 'p2': 'r'}, serving, {'a': m.Target(D(40), D(25))})
    assert needs_fibre[0].complete is False
    assert m.person_days(meals, {'p1': 'r', 'p2': 'r'}, serving, {}) == ()
    assert m.person_days(meals, {'p1': 'r', 'p2': 'r'}, serving, {'a': m.Target(None, None)}) == ()


def test_variety_counts_distinct_reviewed_cuisines_over_dinners_only():
    meals = [meal('2027-01-04', 'p1'), meal('2027-01-05', 'p2'), meal('2027-01-05', 'p3', 'lunch')]
    selected = {'p1': 'r1', 'p2': 'r2', 'p3': 'unreviewed'}
    assert m.variety_inputs(meals, selected, {'r1': ('Thai',), 'r2': ('thai', 'Indian')}) == (2, 2)
    assert m.variety_inputs(meals, selected, {'r1': ('Thai',), 'r2': None}) is None
    assert m.variety_inputs([meal('2027-01-04', 'p3', 'lunch')], selected, {}) is None


def test_active_minutes_use_batches_of_planned_demand_and_unknown_workflows_block_the_metric():
    meals = [meal('2027-01-04', 'p1', 'dinner', ('a', D(1)), (None, D('.5')))]
    assert m.active_person_minutes(meals, {'p1': 'r'}, {'r': (D(1), 30)}) == 60
    assert m.active_person_minutes(meals, {'p1': 'r'}, {'r': (D(2), 30)}) == 30
    assert m.active_person_minutes(meals, {'p1': 'r'}, {}) is None


def test_available_minutes_clip_to_the_week_and_require_real_windows():
    start, end = datetime(2027, 1, 4, tzinfo=timezone.utc), datetime(2027, 1, 11, tzinfo=timezone.utc)
    cook = [(datetime(2027, 1, 3, 23, tzinfo=timezone.utc), datetime(2027, 1, 4, 2, tzinfo=timezone.utc)),
            (datetime(2027, 1, 10, 23, tzinfo=timezone.utc), datetime(2027, 1, 11, 5, tzinfo=timezone.utc))]
    assert m.available_person_minutes([cook], start, end) == 180
    assert m.available_person_minutes([], start, end) is None


def pin_recipes(engine, ids, recipes, edible):
    with Session(engine) as db, db.begin():
        for recipe, grams in zip(recipes, edible):
            line = db.scalar(select(RecipeIngredient).where(RecipeIngredient.household_id == ids['x'], RecipeIngredient.recipe_version_id == recipe['version']))
            profile = NutrientProfile(household_id=ids['x'], ingredient_id=line.ingredient_id, source='custom', source_version='v'+str(grams),
                                      source_label='Synthetic', basis_g=D(100), kcal=D(100), protein_g=D(10), confirmed=True, updated_at=NOW)
            db.add(profile)
            db.flush()
            line.profile_id, line.edible_g, line.confirmed = profile.id, D(grams), True
            line.revision += 1


def workflow(cuisine, minutes):
    return {'expected_revision': 0, 'batch_servings': '1', 'reviewed': True, 'rule_source': 'Synthetic reviewed workflow', 'cuisines': [cuisine],
            'allergens': [], 'allergens_reviewed': False,
            'steps': [{'key': 'cook', 'label': 'Cook', 'kind': 'active', 'duration_minutes': minutes, 'predecessors': [], 'resources': [], 'active_cooks': 1}]}


def metrics_by_choice(result):
    return {tuple(meal['recipe_version_id'] for meal in row['meals']): row['metrics'] for row in result['alternatives']}


def test_variants_bind_shared_targets_cuisines_and_reviewed_labor_without_leaking_private_targets(imports_api):
    _, engine, ids, _, a = imports_api
    root, plan, recipes, _, b = setup(imports_api)
    pin_recipes(engine, ids, recipes, (100, 300))  # 10 g and 30 g protein per recipe serving
    target = root+'/nutrition-targets/me'
    unshared = variants(a, root, plan)
    assert all(row['metrics']['nutrition'] is None for row in unshared['alternatives'])
    assert all(row['metric_reasons']['nutrition'] == 'SHARED_TARGETS_NOT_SHARED' for row in unshared['alternatives'])
    # A different member's private target is never read, even when the diner has none.
    assert b.patch(target, json={'expected_revision': 0, 'protein_g': '20', 'share_with_planner': True}).status_code == 200
    still = variants(a, root, plan)
    assert all(row['metrics']['nutrition'] is None for row in still['alternatives'])
    saved = a.patch(target, json={'expected_revision': 0, 'protein_g': '20', 'share_with_planner': True})
    assert saved.status_code == 200 and saved.json()['share_with_planner'] is True
    assert a.patch(target, json={'expected_revision': 1, 'protein_g': '20'}).json()['share_with_planner'] is True  # omitted keeps consent
    shared = variants(a, root, plan, modes=['balanced'])
    again = metrics_by_choice(shared)
    # 10 g of 20 g -> 50; 30 g of 20 g is capped -> 100; a mixed week averages to 75.
    assert {row['metrics']['nutrition'] for row in shared['alternatives']} <= {'50', '75', '100'}
    assert all('protein_g' not in str(row) and '"20"' not in str(row) for row in shared['alternatives'])
    assert again
    assert a.patch(target, json={'expected_revision': 2, 'protein_g': '20', 'share_with_planner': False}).status_code == 200
    revoked = variants(a, root, plan)
    assert all(row['metrics']['nutrition'] is None for row in revoked['alternatives'])
    # Reviewed cuisines and labor, plus a week-long cook window, bind variety and time.
    for recipe, cuisine, minutes in zip(recipes, ('thai', 'italian'), (30, 60)):
        assert a.put(root+'/recipe-versions/'+recipe['version']+'/workflow', json=workflow(cuisine, minutes)).status_code == 200
    cook = a.post(root+'/kitchen/cooks', json={'membership_id': str(ids['ax']), 'name': 'Synthetic cook', 'windows': [
        {'start': '2027-01-04T08:00:00+00:00', 'end': '2027-01-04T18:00:00+00:00'}]})
    assert cook.status_code == 201, cook.text
    full = variants(a, root, plan, modes=['balanced', 'quick', 'diverse'])
    by_choice = metrics_by_choice(full)
    first, second = recipes[0]['version'], recipes[1]['version']
    # Two 1.5-serving productions need two 1-serving batches each; 600 available minutes.
    expected = {(first, first): ('50', '80'), (second, second): ('100', '60'), (first, second): ('100', '70'), (second, first): ('100', '70')}
    assert by_choice
    for choice, metrics in by_choice.items():
        assert (metrics['variety'], metrics['time']) == expected[choice], choice
    assert all({'variety', 'time'} <= set(row['included_metrics']) for row in full['alternatives'])


def component_use(version='c', quantity=D(600), output=D(1000), shared=True, operations=3):
    return m.ComponentUse(version, quantity, output, shared, operations)


def test_reuse_saves_whole_component_batches_only_when_confirmed_for_sharing():
    meals = [meal('2027-01-04', 'p1', 'dinner', ('a', D(1))), meal('2027-01-05', 'p2', 'dinner', ('a', D(1)))]
    selected = {'p1': 'r', 'p2': 's'}
    # 600 g + 400 g fit one 1000 g batch instead of two: three of six operations are saved.
    recipes = {'r': m.RecipeFacts(D(1), (component_use(quantity=D(600)),), ()), 's': m.RecipeFacts(D(1), (component_use(quantity=D(400)),), ())}
    assert m.reuse_inputs(meals, selected, recipes) == (3, 6)
    unconfirmed = {key: m.RecipeFacts(D(1), (component_use(quantity=row.components[0].quantity, shared=False),), ()) for key, row in recipes.items()}
    assert m.reuse_inputs(meals, selected, unconfirmed) == (0, 6)
    # Demand scales with planned servings over the base servings and rounds up per batch.
    scaled = {'r': m.RecipeFacts(D(2), (component_use(quantity=D(3000)),), ()), 's': recipes['s']}
    assert m.reuse_inputs(meals, selected, scaled) == (3, 9)  # 1500 g and 400 g: three batches apart, two together
    # An unreviewed recipe, a manual meal-only plan and a plan without components claim nothing.
    assert m.reuse_inputs(meals, selected, {'r': recipes['r'], 's': None}) is None
    assert m.reuse_inputs(meals, {'p1': 'r', 'p2': 'manual:x'}, recipes) == (0, 3)
    assert m.reuse_inputs(meals, selected, {'r': m.RecipeFacts(D(1), (), ()), 's': m.RecipeFacts(D(1), (), ())}) is None


def test_waste_counts_perishable_grams_used_within_the_reviewed_shelf_life_of_one_purchase():
    meals = [meal('2027-01-04', 'p1'), meal('2027-01-06', 'p2'), meal('2027-01-08', 'p3')]
    selected = {'p1': 'r', 'p2': 'r', 'p3': 'r'}
    fresh = m.PerishableUse('herb', D(100), 4)
    staple = m.PerishableUse('rice', None, None)  # reviewed non-perishable: needs no grams
    recipes = {'r': m.RecipeFacts(D(1), (), (fresh, staple))}
    # Uses on day 0, 2 and 4: only the first two fall inside a four-day shelf life.
    assert m.waste_inputs(meals, selected, recipes) == (D(200), D(300))
    assert round(scoring_waste(*m.waste_inputs(meals, selected, recipes)), 6) == D('66.666667')
    assert m.waste_inputs(meals, selected, {'r': m.RecipeFacts(D(2), (), (m.PerishableUse('herb', D(100), 5),))}) == (D(150), D(150))
    # Unknown grams of a perishable, unreviewed recipes and manual meals make the metric unknown.
    assert m.waste_inputs(meals, selected, {'r': m.RecipeFacts(D(1), (), (m.PerishableUse('herb', None, 4),))}) is None
    assert m.waste_inputs(meals, selected, {'r': None}) is None
    assert m.waste_inputs(meals, {**selected, 'p3': 'manual:x'}, recipes) is None
    assert m.waste_inputs(meals, selected, {'r': m.RecipeFacts(D(1), (), (staple,))}) is None


def scoring_waste(used, purchased):
    from app.modules.planner import scoring
    return scoring.waste(used, purchased)


def food_id(a, root, recipes):
    return a.get(root+'/recipes/'+recipes[0]['id']+'/purchases').json()['lines'][0]['ingredient_id']


def test_perishability_is_a_reviewed_revisioned_household_fact(imports_api):
    _, _, ids, app, a = imports_api
    root, plan, recipes, _, _ = setup(imports_api)
    url = root+'/ingredients/'+food_id(a, root, recipes)+'/perishability'
    assert a.get(url).json() is None
    body = {'expected_revision': 0, 'perishable': True, 'shelf_life_days': 3, 'rule_source': 'Synthetic reviewed household rule'}
    saved = a.put(url, json=body)
    assert saved.status_code == 200 and saved.json() == {'revision': 1, 'perishable': True, 'shelf_life_days': 3, 'rule_source': 'Synthetic reviewed household rule'}
    assert a.put(url, json=body).status_code == 409  # stale revision
    assert a.put(url, json={**body, 'expected_revision': 1, 'shelf_life_days': None}).status_code == 422
    assert a.put(url, json={**body, 'expected_revision': 1, 'perishable': False}).status_code == 422
    assert a.put(url, json={**body, 'expected_revision': 1, 'rule_source': '  '}).status_code == 422
    assert a.put(url, json={**body, 'expected_revision': 1, 'shelf_life_days': 0}).status_code == 422
    kept = a.put(url, json={'expected_revision': 1, 'perishable': False, 'rule_source': 'Synthetic reviewed dry staple'})
    assert kept.status_code == 200 and kept.json()['shelf_life_days'] is None and kept.json()['revision'] == 2
    other = client(app, 'c')
    foreign = f'/api/v1/households/{ids["y"]}/ingredients/{food_id(a, root, recipes)}/perishability'
    assert other.get(foreign).status_code == 404 and other.put(foreign, json=body).status_code == 404


def test_waste_binds_reviewed_shelf_life_to_planned_grams_and_omits_unreviewed_ingredients(imports_api):
    _, _, _, _, a = imports_api
    root, plan, recipes, _, _ = setup(imports_api)
    url = root+'/ingredients/'+food_id(a, root, recipes)+'/perishability'
    unknown = variants(a, root, plan)
    assert all(row['metrics']['waste'] is None and row['metric_reasons']['waste'] == 'PERISHABLE_FACTS_UNKNOWN' for row in unknown['alternatives'])
    assert a.put(url, json={'expected_revision': 0, 'perishable': True, 'shelf_life_days': 1, 'rule_source': 'Synthetic one day'}).status_code == 200
    short = metrics_by_choice(variants(a, root, plan, modes=['balanced', 'quick', 'diverse']))
    first, second = recipes[0]['version'], recipes[1]['version']
    # Purchased on Monday, a one-day life leaves only Monday's grams in time.
    # 100 g and 200 g per base serving at 1.5 servings per production.
    assert {choice: row['waste'] for choice, row in short.items()}.keys() == short.keys()
    expected = {(first, first): D(50), (second, second): D(50), (first, second): D(150)/D(450)*100, (second, first): D(300)/D(450)*100}
    for choice, row in short.items():
        assert round(D(row['waste']), 6) == round(expected[choice], 6), choice
    assert a.put(url, json={'expected_revision': 1, 'perishable': True, 'shelf_life_days': 2, 'rule_source': 'Synthetic two days'}).status_code == 200
    assert {row['waste'] for row in metrics_by_choice(variants(a, root, plan)).values()} == {'100'}
    assert a.put(url, json={'expected_revision': 2, 'perishable': False, 'rule_source': 'Synthetic dry staple'}).status_code == 200
    staple = variants(a, root, plan)
    assert all(row['metrics']['waste'] is None for row in staple['alternatives'])  # nothing perishable to waste


def test_reuse_counts_saved_component_batches_from_reviewed_component_workflows(imports_api):
    from test_inventory import component
    _, _, _, _, a = imports_api
    root, plan, recipes, _, _ = setup(imports_api)
    definition = component(a, root, food_id(a, root, recipes), reuse_confirmed=True)
    for recipe in recipes:
        line = a.get(root+'/recipes/'+recipe['id']+'/purchases').json()['lines'][0]
        assert a.put(root+'/recipe-ingredients/'+line['id']+'/purchase', json={'expected_revision': line['revision'],
            'component_version_id': definition['id'], 'quantity': '300', 'unit': 'g', 'confirmed': True}).status_code == 200
    blocked = variants(a, root, plan)
    assert all(row['metrics']['reuse'] is None and row['metric_reasons']['reuse'] == 'REUSE_FACTS_UNKNOWN' for row in blocked['alternatives'])
    steps = [{'key': 'prep', 'label': 'Synthetic prepare', 'kind': 'active', 'duration_minutes': 10, 'active_cooks': 1},
             {'key': 'simmer', 'label': 'Synthetic simmer', 'kind': 'passive', 'duration_minutes': 20, 'active_cooks': 0, 'predecessors': ['prep']}]
    reviewed = {'expected_revision': 0, 'reviewed': True, 'rule_source': 'Synthetic reviewed', 'prepared_step': 'simmer', 'deadline_policy': 'not_required',
                'storage_not_required_confirmed': True, 'steps': steps}
    assert a.put(root+f'/component-versions/{definition["id"]}/workflow', json=reviewed).status_code == 200
    # Each production needs 450 g of a 1000 g batch; combined they need one batch instead of two.
    shared = variants(a, root, plan)
    assert {row['metrics']['reuse'] for row in shared['alternatives']} == {'50'}
    assert all('reuse' in row['included_metrics'] for row in shared['alternatives'])

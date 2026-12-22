"""Logical consumption identity survives immutable weekly snapshot changes."""
from datetime import date
from decimal import Decimal as D
from uuid import UUID,uuid4
import pytest
from sqlalchemy import select,func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.modules.plans.models import MealEvent,Plan,PlannedMeal,Production
from app.modules.inventory.models import Allocation
from test_accounts import NOW
from test_imports import imports_api
from test_planner_api import setup
from test_shopping_api import add_stock


def confirmed(imports_api):
    _,_,_,_,a = imports_api
    root,plan,_,_,_ = setup(imports_api)
    response = a.post(root+'/plans/'+plan['id']+'/confirm',json={'expected_revision':plan['revision']})
    assert response.status_code == 200,response.text
    return root,response.json()


def test_clone_keeps_event_identity_and_a_new_meal_never_guesses_a_reused_event(imports_api):
    _,engine,_,_,a = imports_api
    root,original = confirmed(imports_api)
    path = root+'/plans/'+original['id']
    cloned = a.patch(path,json={'expected_revision':original['revision'],'locks':{original['meals'][0]['id']:True}})
    assert cloned.status_code == 200,cloned.text
    draft = cloned.json()
    assert draft['id'] != original['id']
    assert {row['event_id'] for row in draft['meals']} == {row['event_id'] for row in original['meals']}
    assert {row['id'] for row in draft['meals']}.isdisjoint(row['id'] for row in original['meals'])
    removed = next(row for row in draft['meals'] if not row['locked'])
    response = a.patch(root+'/plans/'+draft['id'],json={'expected_revision':draft['revision'],'removed_meal_ids':[removed['id']]})
    assert response.status_code == 200
    draft = response.json()
    response = a.patch(root+'/plans/'+draft['id'],json={'expected_revision':draft['revision'],'meals':[{
        'local_date':removed['local_date'],'slot':removed['slot'],'production_key':'new-logical-event',
        'manual_title':'Synthetic new event','diners':[{'guest_key':'synthetic-new-guest','portions':'0.625'}]}]})
    assert response.status_code == 200,response.text
    added = next(row for row in response.json()['meals'] if row['manual_title'])
    assert added['event_id'] not in {row['event_id'] for row in original['meals']}
    spoofed = a.post(root+'/plans',json={'week_start':original['week_start'],'meals':[{'local_date':removed['local_date'],
        'slot':removed['slot'],'production_key':'spoof','manual_title':'Synthetic spoof attempt','event_id':removed['event_id'],
        'diners':[{'guest_key':'synthetic-new-guest','portions':'0.625'}]}]})
    assert spoofed.status_code == 422
    with Session(engine) as db:
        assert db.get(MealEvent,UUID(removed['event_id'])) is not None
        assert db.scalar(select(func.count()).select_from(MealEvent)) == 3
    assert a.get(path).json() == original


def test_fixed_stock_need_survives_confirmed_clone_without_reassignment(imports_api):
    _,engine,_,_,a = imports_api
    root,original = confirmed(imports_api)
    food = a.get(root+'/ingredients').json()[0]
    stock = add_stock(a,root,food['id'],'1000')
    response = a.post(root+'/lots/'+stock['id']+'/reservations',json={'expected_revision':stock['revision'],
        'production_id':original['meals'][0]['production_id'],'quantity':'100'})
    assert response.status_code == 200,response.text
    with Session(engine) as db:
        fixed = db.scalar(select(Allocation).where(Allocation.manual.is_(True)))
        identity = fixed.id,fixed.need_key,fixed.quantity
    cloned = a.patch(root+'/plans/'+original['id'],json={'expected_revision':original['revision'],'locks':{original['meals'][0]['id']:True}}).json()
    response = a.post(root+'/plans/'+cloned['id']+'/confirm',json={'expected_revision':cloned['revision']})
    assert response.status_code == 200,response.text
    current = response.json()
    shopping = a.get(root+'/plans/'+current['id']+'/shopping').json()
    assert 'RESERVATION_DEMAND_CHANGED' not in {row['code'] for row in shopping['conflicts']}
    with Session(engine) as db:
        fixed = db.get(Allocation,identity[0])
        assert fixed.active and fixed.manual and (fixed.id,fixed.need_key,fixed.quantity) == identity
    assert {row['event_id'] for row in current['meals']} == {row['event_id'] for row in original['meals']}


def test_meal_event_foreign_keys_and_duplicate_event_constraint_are_real(imports_api):
    _,engine,ids,_,a = imports_api
    root,plan = confirmed(imports_api)
    source = plan['meals'][0]
    with Session(engine) as db,db.begin():
        other_plan = Plan(id=uuid4(),household_id=ids['y'],week_start=date(2027,1,4),updated_at=NOW)
        other_production = Production(id=uuid4(),household_id=ids['y'],manual_title='Synthetic other production',yield_portions=D(1),updated_at=NOW)
        db.add_all([other_plan,other_production]);db.flush()
        other_ids = other_plan.id,other_production.id
    invalid = PlannedMeal(household_id=ids['y'],plan_id=other_ids[0],production_id=other_ids[1],event_id=UUID(source['event_id']),
                          local_date=date(2027,1,4),slot='dinner',manual_title='Synthetic other production',updated_at=NOW)
    with pytest.raises(IntegrityError) as error,Session(engine) as db,db.begin():
        db.add(invalid);db.flush()
    assert error.value.orig.diag.constraint_name == 'fk_meal_event_household'
    duplicate = PlannedMeal(household_id=ids['x'],plan_id=UUID(plan['id']),production_id=UUID(source['production_id']),
                           recipe_version_id=UUID(source['recipe_version_id']),event_id=UUID(source['event_id']),
                           local_date=date(2027,1,4),slot='another-slot',updated_at=NOW)
    with pytest.raises(IntegrityError) as error,Session(engine) as db,db.begin():
        db.add(duplicate);db.flush()
    assert error.value.orig.diag.constraint_name == 'uq_plan_meal_event'


def test_legacy_meals_backfill_without_changing_existing_fixed_need_keys(imports_api):
    import os
    from pathlib import Path
    import subprocess
    import sys
    from conftest import migrate
    settings,engine,ids,_,a = imports_api
    root,plan = confirmed(imports_api)
    meal = plan['meals'][0]
    purchase = next(a.get(root+'/recipes/'+card['id']+'/purchases').json() for card in a.get(root+'/recipes').json()['items']
                    if card['title'] == meal['title'])
    line = purchase['lines'][0]
    stock = add_stock(a,root,line['ingredient_id'],'1000')
    environment = {'PATH':os.defpath,'POSTGRES_HOST':settings.host,'POSTGRES_PORT':str(settings.port),
                   'POSTGRES_USER':settings.user,'POSTGRES_DB':settings.db,'POSTGRES_PASSWORD':'synthetic'}
    subprocess.run([sys.executable,'-m','alembic','downgrade','0014'],cwd=Path(__file__).resolve().parents[1],
                   env=environment,check=True,capture_output=True)
    key = meal['production_id']+':'+meal['id']+':'+line['id']
    allocation_id = uuid4()
    with Session(engine) as db,db.begin():
        db.add(Allocation(id=allocation_id,household_id=ids['x'],lot_id=UUID(stock['id']),production_id=UUID(meal['production_id']),
                          need_key=key,quantity=D(100),active=True,manual=True,updated_at=NOW))
    migrate(settings)
    current = a.get(root+'/plans/'+plan['id']).json()
    assert all(row['event_id'] == row['id'] for row in current['meals'])
    shopping = a.get(root+'/plans/'+plan['id']+'/shopping').json()
    assert 'RESERVATION_DEMAND_CHANGED' not in {row['code'] for row in shopping['conflicts']}
    with Session(engine) as db:
        row = db.get(Allocation,allocation_id)
        assert row.active and row.manual and row.need_key == key and row.quantity == 100
        assert db.scalar(select(func.count()).select_from(MealEvent)) == len(current['meals'])

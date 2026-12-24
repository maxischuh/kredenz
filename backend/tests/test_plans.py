import json
from datetime import date
from uuid import UUID,uuid4
from decimal import Decimal
from sqlalchemy import select,func
from sqlalchemy.orm import Session
from app.modules.recipes.models import RecipeVersion
from app.modules.plans.models import Plan,PlannedMeal,MealDiner,Production,MealEvent
from test_imports import imports_api,upload
from test_import_parser import FIXTURE
from test_accounts import client


def setup_plan(imports_api):
    _,engine,ids,_,a=imports_api
    upload(a,ids['x'],FIXTURE.read_bytes())
    with Session(engine) as db:
        vid=str(db.scalar(select(RecipeVersion.id)))
    prefix=f'/api/v1/households/{ids["x"]}/plans'
    dinner={'local_date':'2027-01-04','slot':'dinner','production_key':'mon','recipe_version_id':vid,'locked':False,
        'diners':[{'membership_id':str(ids['ax']),'portions':'1'},{'guest_key':'visitor-1','portions':'0.5'}]}
    lunch={**dinner,'local_date':'2027-01-05','slot':'lunch','diners':[{'membership_id':str(ids['ax']),'portions':'1'}]}
    return prefix,vid,dinner,lunch


def test_contract_scale_revision_conflict_and_confirmed_changes_create_draft(imports_api):
    _,engine,ids,app,a=imports_api
    prefix,vid,dinner,lunch=setup_plan(imports_api)
    created=a.post(prefix,json={'week_start':'2027-01-04','meals':[dinner,lunch]})
    assert created.status_code==201,created.text
    plan=created.json();path=prefix+'/'+plan['id']
    assert len(plan['productions'])==1
    assert plan['total_servings']=='2.5'
    assert plan['daily_servings']=={'2027-01-04':'1.5','2027-01-05':'1'}
    production=plan['productions'][0]
    assert production['servings']=='2.5' and production['scale_factor']=='0.625'
    assert production['voter_ids']==[] and production['match_status']=='manual'
    confirmed=a.post(path+'/confirm',json={'expected_revision':plan['revision']})
    assert confirmed.status_code==200,confirmed.text
    fixed=confirmed.json();assert fixed['state']=='confirmed'
    stale=a.patch(path,json={'expected_revision':plan['revision'],'locks':{plan['meals'][0]['id']:True}})
    assert stale.status_code==409
    assert a.get(path).json()==fixed
    changed=a.patch(path,json={'expected_revision':fixed['revision'],'locks':{fixed['meals'][0]['id']:True}})
    assert changed.status_code==200,changed.text
    draft=changed.json();assert draft['id']!=fixed['id'] and draft['state']=='draft'
    assert draft['based_on_plan_id']==fixed['id']
    assert a.get(path).json()==fixed
    assert draft['meals'][0]['locked'] is True
    locked_path=prefix+'/'+draft['id']
    removing=a.patch(locked_path,json={'expected_revision':draft['revision'],'removed_meal_ids':[draft['meals'][0]['id']]})
    assert removing.status_code==409 and removing.json()['error']['code']=='LOCK_CONFLICT'
    assert a.get(locked_path).json()==draft
    replacement=a.post(locked_path+'/confirm',json={'expected_revision':draft['revision']})
    assert replacement.status_code==200,replacement.text
    assert a.get(path).json()['state']=='superseded'
    assert a.get(path).json()['productions']==fixed['productions']
    c=client(app,'c')
    for response in [c.get(path),c.patch(path,json={'expected_revision':1,'locks':{str(uuid4()):True}}),c.post(path+'/confirm',json={'expected_revision':1})]:
        assert response.status_code==404
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Plan).where(Plan.state=='confirmed'))==1


def test_cross_week_carryover_has_one_permanent_production(imports_api):
    _,engine,ids,_,a=imports_api
    prefix,vid,dinner,lunch=setup_plan(imports_api)
    sunday={**dinner,'local_date':'2027-01-03','diners':[{'membership_id':str(ids['ax']),'portions':'1'},{'membership_id':str(ids['bx']),'portions':'1'}]}
    first=a.post(prefix,json={'week_start':'2026-12-28','meals':[sunday]}).json()
    assert a.post(prefix+'/'+first['id']+'/confirm',json={'expected_revision':first['revision']}).status_code==200
    production_id=first['productions'][0]['production_id']
    monday={**lunch,'local_date':'2027-01-04','production_id':production_id}
    del monday['production_key']
    second=a.post(prefix,json={'week_start':'2027-01-04','meals':[monday]})
    assert second.status_code==201,second.text
    following=second.json();batch=following['productions'][0]
    assert batch['production_id']==production_id and batch['servings']=='3'
    assert batch['existing_servings']=='2' and batch['demand_delta']=='1'
    assert batch['scale_factor']=='0.75'
    batches=a.get(f'/api/v1/households/{ids["x"]}/productions').json()
    assert len(batches)==1 and batches[0]['id']==production_id
    assert batches[0]['first_consumption']=='2027-01-03'
    assert a.post(prefix+'/'+following['id']+'/confirm',json={'expected_revision':following['revision']}).status_code==200
    assert a.get(prefix+'/'+first['id']).json()['productions'][0]['servings']=='2'
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Production))==1
        assert db.get(Production,UUID(production_id)).yield_portions==3


def test_invalid_inputs_are_atomic_and_guests_manual_meals_are_supported(imports_api):
    _,engine,ids,_,a=imports_api
    prefix,vid,dinner,lunch=setup_plan(imports_api)
    for changes in [{'diners':[{'membership_id':str(ids['ax']),'guest_key':'g','portions':'1'}]},
                    {'diners':[{'guest_key':'g','portions':'0'}]}, {'diners':[{'guest_key':'g','portions':1}]},
                    {'diners':[{'guest_key':'g','portions':'1.00001'}]}, {'local_date':'2027-01-11'},
                    {'recipe_version_id':str(uuid4())}, {'diners':[{'membership_id':str(uuid4()),'portions':'1'}]}]:
        response=a.post(prefix,json={'week_start':'2027-01-04','meals':[{**dinner,**changes}]})
        assert response.status_code in (404,422),response.text
    mismatched={**lunch,'manual_title':'Manual source','recipe_version_id':None}
    assert a.post(prefix,json={'week_start':'2027-01-04','meals':[dinner,mismatched]}).status_code==422
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Plan))==0
        assert db.scalar(select(func.count()).select_from(Production))==0
    manual={**dinner,'recipe_version_id':None,'manual_title':'Eigenes Abendessen','diners':[{'guest_key':'visitor','portions':'1.5'}]}
    value=a.post(prefix,json={'week_start':'2027-01-04','meals':[manual]}).json()
    assert value['meals'][0]['title']=='Eigenes Abendessen'
    assert value['productions'][0]['scale_factor'] is None
    assert value['conflicts'][0]['code']=='MANUAL_MEAL' and value['conflicts'][0]['severity']=='warning'
    assert a.post(prefix+'/'+value['id']+'/confirm',json={'expected_revision':value['revision']}).status_code==200


def test_matching_intersects_round_voters_with_all_production_diners_without_leaking_early_votes(imports_api):
    _,engine,ids,app,a=imports_api
    prefix,vid,dinner,lunch=setup_plan(imports_api)
    recipe_id=a.get(f'/api/v1/households/{ids["x"]}/recipes').json()['items'][0]['id']
    round_path=f'/api/v1/households/{ids["x"]}/rounds'
    round_id=a.post(round_path,json={'week_start':'2027-01-04','membership_ids':[str(ids['ax']),str(ids['bx'])],'recipe_ids':[recipe_id]}).json()['id']
    a.put(round_path+'/'+round_id+'/votes/'+recipe_id,json={'choice':'yes'})
    value=a.post(prefix,json={'week_start':'2027-01-04','round_id':round_id,'meals':[dinner,lunch]}).json()
    path=prefix+'/'+value['id']
    assert value['productions'][0]['match_status']=='pending'
    assert a.post(path+'/confirm',json={'expected_revision':value['revision']}).status_code==409
    b=client(app,'b');b.put(round_path+'/'+round_id+'/votes/'+recipe_id,json={'choice':'no'})
    current=a.get(path).json()
    assert current['productions'][0]['match_status']=='matched'
    assert current['productions'][0]['voter_ids']==[str(ids['ax'])]
    confirmed=a.post(path+'/confirm',json={'expected_revision':current['revision']}).json()
    assert confirmed['state']=='confirmed'
    a.put(round_path+'/'+round_id+'/votes/'+recipe_id,json={'choice':'no'})
    assert a.get(path).json()==confirmed
    clone=a.patch(path,json={'expected_revision':confirmed['revision'],'locks':{confirmed['meals'][0]['id']:True}}).json()
    assert clone['state']=='draft' and clone['productions'][0]['match_status']=='rejected'
    assert any(conflict['code']=='MEAL_VOTE_CONFLICT' for conflict in clone['conflicts'])
    assert a.post(prefix+'/'+clone['id']+'/confirm',json={'expected_revision':clone['revision']}).status_code==409


def test_partial_invalid_patch_rolls_back_and_unknown_yield_blocks_confirmation(imports_api):
    _,engine,ids,_,a=imports_api
    prefix,vid,dinner,lunch=setup_plan(imports_api)
    value=a.post(prefix,json={'week_start':'2027-01-04','meals':[dinner,lunch]}).json()
    path=prefix+'/'+value['id'];meal=value['meals'][0]
    response=a.patch(path,json={'expected_revision':value['revision'],'locks':{meal['id']:True,str(uuid4()):True}})
    assert response.status_code==404
    assert a.get(path).json()==value
    bad={**dinner,'id':meal['id'],'production_key':None,'production_id':meal['production_id'],'recipe_version_id':str(uuid4())}
    response=a.patch(path,json={'expected_revision':value['revision'],'locks':{meal['id']:True},'meals':[bad]})
    assert response.status_code==404
    assert a.get(path).json()==value
    with Session(engine) as db,db.begin():
        db.get(RecipeVersion,UUID(vid)).servings=None
    assert a.get(path).json()['productions'][0]['scale_factor'] is None
    assert a.post(path+'/confirm',json={'expected_revision':value['revision']}).status_code==409
    with Session(engine) as db:
        assert db.get(Plan,UUID(value['id'])).state=='draft'


def test_quantity_error_contract_and_household_database_constraints(imports_api):
    import pytest
    from sqlalchemy.exc import IntegrityError
    from test_accounts import NOW
    _,engine,ids,_,a=imports_api
    prefix,vid,dinner,lunch=setup_plan(imports_api)
    for language in ('de','en'):
        a.patch('/api/v1/me',json={'ui_language':language})
        bad={**dinner,'diners':[{'guest_key':'visitor','portions':'-1'}]}
        response=a.post(prefix,json={'week_start':'2027-01-04','meals':[bad]})
        assert response.status_code==422
        assert response.json()['error']['code']=='INVALID_PORTIONS'
    value=a.post(prefix,json={'week_start':'2027-01-04','meals':[dinner,lunch]}).json()
    assert a.post(prefix+'/'+value['id']+'/confirm',json={'expected_revision':value['revision']}).status_code==200
    meal=value['meals'][0]
    with Session(engine) as db,db.begin():
        other_event=MealEvent(household_id=ids['y'],updated_at=NOW);db.add(other_event);db.flush();other_event_id=other_event.id
    invalid=[
        MealDiner(household_id=ids['y'],meal_id=UUID(meal['id']),membership_id=ids['ax'],portions=Decimal(1),updated_at=NOW),
        MealDiner(household_id=ids['x'],meal_id=UUID(meal['id']),membership_id=ids['bx'],guest_key='both',portions=Decimal(1),updated_at=NOW),
        PlannedMeal(event_id=other_event_id,household_id=ids['y'],plan_id=UUID(value['id']),local_date=date(2027,1,4),slot='dinner',recipe_version_id=UUID(vid),production_id=UUID(meal['production_id']),updated_at=NOW),
        Plan(household_id=ids['y'],based_on_plan_id=UUID(value['id']),week_start=date(2027,1,4),updated_at=NOW),
        Plan(household_id=ids['x'],week_start=date(2027,1,4),state='confirmed',updated_at=NOW),
    ]
    for row in invalid:
        with pytest.raises(IntegrityError),Session(engine) as db,db.begin():
            db.add(row);db.flush()


def test_plan_recipes_keep_the_planned_version_and_stay_private(imports_api):
    _,_,ids,app,a=imports_api
    prefix,vid,dinner,lunch=setup_plan(imports_api)
    manual={**lunch,'production_key':'external','recipe_version_id':None,'manual_title':'Synthetic external meal'}
    plan=a.post(prefix,json={'week_start':'2027-01-04','meals':[dinner,lunch,manual]}).json()
    path=prefix+'/'+plan['id']+'/recipes'
    changed=json.loads(FIXTURE.read_bytes());changed['ingredients']='1 kg Synthetische neue Zutat'
    upload(a,ids['x'],json.dumps(changed).encode())
    response=a.get(path);assert response.status_code==200,response.text
    [recipe]=response.json()
    assert recipe['recipe_version_id']==vid
    assert 'Synthetische neue Zutat' not in json.dumps(recipe['ingredients'],ensure_ascii=False)
    current=a.get(f'/api/v1/households/{ids["x"]}/recipes/{recipe["id"]}').json()
    assert current['recipe_version_id']!=vid and 'Synthetische neue Zutat' in json.dumps(current['ingredients'],ensure_ascii=False)
    assert recipe['instructions']==current['instructions'] and recipe['title']==current['title']
    assert client(app,'c').get(path).status_code==404

import json
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.modules.recipes.models import RecipeVersion
from test_imports import imports_api,upload
from test_import_parser import FIXTURE
from test_accounts import client


def planned_intake(imports_api,manual=False):
    _,engine,ids,_,a=imports_api
    raw=json.loads(FIXTURE.read_bytes());raw['yield']='2 Portionen'
    raw['nutrition']='Pro Portion: 580 kcal, 42 g Protein, 14 g Ballaststoffe'
    upload(a,ids['x'],json.dumps(raw))
    with Session(engine) as db:version=str(db.scalar(select(RecipeVersion.id)))
    base={'local_date':'2027-01-04','production_key':'shared','recipe_version_id':version,'locked':False}
    meals=[{**base,'slot':'lunch','diners':[{'membership_id':str(ids['ax']),'portions':'0.5'},{'guest_key':'visitor','portions':'1'}]},
           {**base,'slot':'dinner','diners':[{'membership_id':str(ids['ax']),'portions':'1.5'}]}]
    if manual:meals.append({'local_date':'2027-01-04','slot':'snack','production_key':'manual','manual_title':'Own snack','diners':[{'membership_id':str(ids['ax']),'portions':'1'}]})
    prefix=f'/api/v1/households/{ids["x"]}'
    plan=a.post(prefix+'/plans',json={'week_start':'2027-01-04','meals':meals}).json()
    return prefix,plan


def test_personal_totals_density_targets_and_empty_days_are_explicit(imports_api):
    _,_,ids,app,a=imports_api
    prefix,plan=planned_intake(imports_api)
    target=a.patch(prefix+'/nutrition-targets/me',json={'expected_revision':0,'protein_g':'80'});assert target.status_code==200
    route=prefix+'/plans/'+plan['id']+'/nutrition/me'
    response=a.get(route);assert response.status_code==200,response.text
    result=response.json();day=result['days'][0]
    assert result['scope']=='planned_intake' and result['planned_days']==1
    assert day['totals']['kcal']=='1160' and day['totals']['protein_g']=='84'
    assert day['totals']['protein_score_display']=='0.72' and day['totals']['fibre_score_display']=='2.41'
    assert day['target_progress']['protein_g']=='1.05'
    assert result['target_progress']['protein_g']=='0.15'
    assert day['coverage']['protein_g']=={'known_meals':2,'total_meals':2,'complete':True}
    assert day['coverage']['fat_g']['complete'] is False
    assert day['status']=='partial'
    assert all(value['status']=='empty' and value['totals']['kcal'] is None for value in result['days'][1:])
    assert result['status']=='partial'
    b=client(app,'b');other=b.get(route).json()
    assert other['status']=='empty' and other['targets']['protein_g'] is None
    assert client(app,'c').get(route).status_code==404


def test_unknown_planned_meal_keeps_partial_amounts_separate_from_complete_totals(imports_api):
    _,_,_,_,a=imports_api
    prefix,plan=planned_intake(imports_api,manual=True)
    result=a.get(prefix+'/plans/'+plan['id']+'/nutrition/me').json()
    day=result['days'][0]
    assert day['totals']['kcal'] is None and day['known_totals']['kcal']=='1160'
    assert day['totals']['protein_score'] is None
    assert day['coverage']['kcal']=={'known_meals':2,'total_meals':3,'complete':False}
    assert 'MANUAL_MEAL' in next(meal for meal in day['meals'] if meal['title']=='Own snack')['warnings']


def test_confirmed_basis_change_is_flagged_instead_of_reinterpreting_past_portions(imports_api):
    _,_,_,_,a=imports_api
    prefix,plan=planned_intake(imports_api)
    assert a.post(prefix+'/plans/'+plan['id']+'/confirm',json={'expected_revision':plan['revision']}).status_code==200
    card=a.get(prefix+'/recipes').json()['items'][0]
    assert a.patch(prefix+'/recipes/'+card['id'],json={'expected_revision':card['revision'],'overrides':{'servings':'4'}}).status_code==200
    result=a.get(prefix+'/plans/'+plan['id']+'/nutrition/me').json()
    assert result['totals']['kcal'] is None
    assert all('NUTRITION_PLAN_BASIS_CHANGED' in meal['warnings'] for meal in result['days'][0]['meals'])

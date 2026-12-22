import json
from uuid import UUID,uuid4
from decimal import Decimal as D
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.modules.recipes.models import Recipe,RecipeVersion
from app.modules.nutrition.models import RecipeIngredient,Ingredient,NutrientProfile
from test_imports import imports_api,upload
from test_import_parser import FIXTURE
from test_accounts import client


def recipe_view(imports_api,mela=None):
    _,engine,ids,_,a=imports_api
    raw=json.loads(FIXTURE.read_bytes());raw['yield']='2 Portionen'
    if mela is not None:raw['nutrition']=mela
    upload(a,ids['x'],json.dumps(raw))
    rid=a.get(f'/api/v1/households/{ids["x"]}/recipes').json()['items'][0]['id']
    path=f'/api/v1/households/{ids["x"]}/recipes/{rid}/nutrition'
    return path,a.get(path).json(),raw


def map_custom(a,ids,line,grams,kcal,protein):
    return a.put(f'/api/v1/households/{ids["x"]}/recipe-ingredients/{line["id"]}',json={
        'expected_revision':line['revision'],'state':'raw','edible_g':grams,'purchase_qty':grams,'purchase_unit':'g','confirmed':True,
        'custom_profile':{'name':'Synthetic food '+str(kcal),'source':'label','source_label':'Synthetic package label','basis_g':'100','kcal':str(kcal),'protein_g':str(protein)}})


def test_mapping_effective_source_resolution_and_household_isolation(imports_api):
    _,engine,ids,app,a=imports_api
    path,initial,raw=recipe_view(imports_api,'Pro Portion: 250 kcal, 20 g Protein')
    assert initial['calculated']['status']=='unknown'
    lines=initial['ingredients']
    assert lines[0]['suggested_edible_g']=='200' and lines[1]['suggested_edible_g'] is None
    first=map_custom(a,ids,lines[0],'200',150,10);assert first.status_code==200,first.text
    second=map_custom(a,ids,lines[1],'100',200,30);assert second.status_code==200,second.text
    mapped=second.json()
    assert mapped['calculated']['kcal']=='250' and mapped['calculated']['protein_g']=='25'
    assert mapped['effective']['protein_score'] is None
    assert mapped['conflicts'][0]['code']=='NUTRITION_SOURCE_CONFLICT'
    assert a.get(path).json()['ingredients'][0]['raw_line']=='200 g rote Linsen'
    saved=a.patch(path,json={'expected_revision':mapped['revision'],'source_choices':{'protein_g':'calculated'},'manual_tags':['high_carbohydrate']})
    assert saved.status_code==200,saved.text
    resolved=saved.json();assert resolved['effective']['protein_g']=='25' and resolved['effective']['protein_score_display']=='1.00'
    assert resolved['manual_tags']==['high_carbohydrate']
    assert a.patch(path,json={'expected_revision':mapped['revision'],'source_choices':{}}).status_code==409
    assert map_custom(a,ids,lines[0],'200',150,10).status_code==409
    c=client(app,'c')
    assert c.get(path).status_code==404
    assert c.put(f'/api/v1/households/{ids["x"]}/recipe-ingredients/{lines[0]["id"]}',json={'expected_revision':1,'confirmed':False}).status_code==404
    assert c.get(f'/api/v1/households/{ids["x"]}/ingredients').status_code==404
    foreign=a.get(f'/api/v1/households/{ids["x"]}/ingredients').json()[0]
    upload(c,ids['y'],FIXTURE.read_bytes())
    crid=c.get(f'/api/v1/households/{ids["y"]}/recipes').json()['items'][0]['id']
    cline=c.get(f'/api/v1/households/{ids["y"]}/recipes/{crid}/nutrition').json()['ingredients'][0]
    response=c.put(f'/api/v1/households/{ids["y"]}/recipe-ingredients/{cline["id"]}',json={'expected_revision':1,'ingredient_id':foreign['id'],'state':'raw','edible_g':'100','confirmed':True})
    assert response.status_code==404
    # A new source version never accepts an old open correction form.
    raw['title']='New source';upload(a,ids['x'],json.dumps(raw))
    old_line=resolved['ingredients'][0]
    response=map_custom(a,ids,old_line,'200',150,10)
    assert response.status_code==409 and response.json()['error']['code']=='SOURCE_VERSION_CHANGED'


def test_personal_targets_independence_and_configurable_density_tags(imports_api):
    _,_,ids,app,a=imports_api
    b=client(app,'b')
    target=f'/api/v1/households/{ids["x"]}/nutrition-targets/me'
    assert a.get(target).json()=={'revision':0,'kcal':None,'protein_g':None,'fibre_g':None,'share_with_planner':False}
    changed=a.patch(target,json={'expected_revision':0,'protein_g':'80.5'})
    assert changed.status_code==200 and changed.json()['protein_g']=='80.5'
    assert b.get(target).json()['protein_g'] is None
    assert a.patch(target,json={'expected_revision':0,'protein_g':'90'}).status_code==409
    invalid=a.patch(target,json={'expected_revision':1,'protein_g':'-1'})
    assert invalid.status_code==422 and invalid.json()['error']['code']=='INVALID_NUTRIENT'
    setting=f'/api/v1/households/{ids["x"]}/nutrition-settings'
    default=a.get(setting).json();assert default['revision']==0
    change={**default,'expected_revision':0,'protein_thresholds':['0.5','0.7','0.9','1.1'],'protein_tags':False};del change['revision']
    assert a.patch(setting,json=change).status_code==200
    assert b.get(setting).json()['protein_tags'] is False
    assert a.patch(setting,json=change).status_code==409
    change.update(expected_revision=1,protein_thresholds=['0.5','0.5','0.9','1.1'])
    assert a.patch(setting,json=change).status_code==422


def test_mapping_requires_explicit_source_state_and_confirmed_mass(imports_api):
    _,engine,ids,_,a=imports_api
    path,initial,_=recipe_view(imports_api)
    line=initial['ingredients'][0];route=f'/api/v1/households/{ids["x"]}/recipe-ingredients/{line["id"]}'
    for change in [{'confirmed':True},{'confirmed':True,'edible_g':'200','state':'raw'},{'confirmed':False,'edible_g':'-1'},
                   {'confirmed':False,'purchase_qty':'1'},{'confirmed':False,'custom_profile':{'name':'Food','source_label':'Label','protein_g':'-1'}}]:
        response=a.put(route,json={'expected_revision':line['revision'],**change})
        assert response.status_code==422,response.text
    assert a.get(path).json()['ingredients'][0]['revision']==line['revision']
    mapped=map_custom(a,ids,line,'200',150,10).json()
    ingredient=mapped['ingredients'][0]['ingredient_id']
    response=a.put(route,json={'expected_revision':mapped['ingredients'][0]['revision'],'ingredient_id':ingredient,'state':'cooked','edible_g':'200','confirmed':True})
    assert response.status_code==422 and response.json()['error']['code']=='INGREDIENT_STATE_CONFLICT'


def test_public_food_lookup_and_private_mapping_are_source_language_independent(imports_api,tmp_path):
    from app.modules.nutrition.importer import import_bls
    from app.modules.nutrition.models import FoodDataset,FoodEntry
    from test_bls import workbooks
    from test_accounts import NOW
    _,engine,ids,app,a=imports_api
    with Session(engine) as db,db.begin():
        import_bls(db,*workbooks(tmp_path),lambda:NOW)
        dataset=db.scalar(select(FoodDataset))
        for suffix in ('2','3'):
            db.add(FoodEntry(dataset_id=dataset.id,source_key='SYNTHETIC-'+suffix,name_de='Andere Testzutat '+suffix,name_en='Another test ingredient '+suffix,provenance={},updated_at=NOW))
    prefix=f'/api/v1/households/{ids["x"]}'
    seen=[];cursor=None
    while True:
        result=a.get(prefix+'/foods',params={'q':'Testzutat','limit':1,**({'cursor':cursor} if cursor else {})})
        assert result.status_code==200
        seen.extend(result.json()['items']);cursor=result.json()['next_cursor']
        if cursor is None:break
    assert len({food['id'] for food in seen})==3
    first=seen[0];assert first['values']['protein_g']=='1.23456'
    assert first['dataset']['version']=='4.0' and first['dataset']['license_url']=='https://creativecommons.org/licenses/by/4.0/'
    assert a.get(prefix+'/foods/'+first['id']).json()==first
    a.patch('/api/v1/me',json={'ui_language':'en'})
    assert a.get(prefix+'/foods',params={'q':'Testzutat'}).json()['items'][0]['id']==first['id']
    assert a.get(prefix+'/foods',params={'q':'test ingredient'}).status_code==200
    assert a.get(prefix+'/foods',params={'cursor':'invalid'}).status_code==422
    c=client(app,'c');assert c.get(prefix+'/foods').status_code==404
    assert c.get(f'/api/v1/households/{ids["y"]}/foods/{first["id"]}').status_code==200
    path,initial,_=recipe_view(imports_api)
    line=initial['ingredients'][0]
    mapped=a.put(prefix+'/recipe-ingredients/'+line['id'],json={'expected_revision':line['revision'],'food_entry_id':first['id'],'state':'raw','edible_g':'200','confirmed':True})
    assert mapped.status_code==200,mapped.text
    body=mapped.json();assert body['attribution'][0]['version']=='4.0'
    assert body['ingredients'][0]['profile_source']=='bls' and body['ingredients'][0]['raw_line']=='200 g rote Linsen'
    assert body['calculated']['protein_g'] is None
    assert body['calculated']['coverage']['protein_g']['known_inputs']==1


def test_reimport_preserves_line_corrections_and_requires_changed_source_review(imports_api):
    _,engine,ids,_,a=imports_api
    path,initial,raw=recipe_view(imports_api)
    assert map_custom(a,ids,initial['ingredients'][0],'200',150,10).status_code==200
    current=map_custom(a,ids,initial['ingredients'][1],'100',200,30).json()
    chosen=a.patch(path,json={'expected_revision':current['revision'],'source_choices':{'protein_g':'calculated'}}).json()
    original_profile=chosen['ingredients'][0]['profile_id']
    raw['title']='Title-only update';assert upload(a,ids['x'],json.dumps(raw)).json()['updated']==1
    retained=a.get(path).json()
    assert retained['ingredients'][0]['profile_id']==original_profile and retained['ingredients'][0]['confirmed'] is True
    assert retained['effective']['protein_score_display']=='1.00'
    raw['ingredients']='300 g rote Linsen\n600 ml Wasser'
    assert upload(a,ids['x'],json.dumps(raw)).json()['updated']==1
    changed=a.get(path).json()
    assert changed['ingredients'][0]['profile_id']==original_profile
    assert changed['ingredients'][0]['edible_g']=='200' and changed['ingredients'][0]['confirmed'] is False
    assert changed['ingredients'][1]['confirmed'] is True
    assert changed['effective']['protein_score'] is None
    assert any(conflict['code']=='NUTRITION_SOURCE_CHANGED' for conflict in changed['conflicts'])


def test_inserted_source_line_does_not_steal_an_unchanged_mapping(imports_api):
    _,_,ids,_,a=imports_api
    path,initial,raw=recipe_view(imports_api)
    old=map_custom(a,ids,initial['ingredients'][0],'200',150,10).json()['ingredients'][0]
    raw['ingredients']='1 g neue Testzutat\n200 g rote Linsen\n600 ml Wasser'
    assert upload(a,ids['x'],json.dumps(raw)).json()['updated']==1
    updated=a.get(path).json()['ingredients']
    assert updated[0]['profile_id'] is None
    assert updated[1]['profile_id']==old['profile_id'] and updated[1]['confirmed'] is True

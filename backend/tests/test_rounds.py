import json
from datetime import date
from uuid import UUID, uuid4
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.modules.rounds.models import Round, RoundMember, RoundRecipe, Vote
from app.modules.recipes.models import Recipe, RecipeVersion
from test_imports import imports_api, upload
from test_import_parser import FIXTURE
from test_accounts import client, NOW


def own(view):
    return {item['recipe']['id']:item['choice'] for item in view['own_choices']}


def start(imports_api,members=None,week='2027-01-04'):
    _,engine,ids,_,a=imports_api
    upload(a,ids['x'],FIXTURE.read_bytes())
    with Session(engine) as db:
        recipe=db.scalar(select(Recipe).where(Recipe.household_id==ids['x']))
        rid=str(recipe.id)
    prefix=f'/api/v1/households/{ids["x"]}/rounds'
    body={'week_start':week,'membership_ids':members if members is not None else [str(ids['ax']),str(ids['bx'])],'recipe_ids':[rid]}
    response=a.post(prefix,json=body)
    assert response.status_code==201,response.text
    return prefix+'/'+response.json()['id'],rid,response.json()


def test_private_votes_idempotency_undo_and_fresh_round(imports_api):
    _,engine,ids,app,a=imports_api
    path,rid,created=start(imports_api)
    b=client(app,'b');c=client(app,'c')
    both=sorted([str(ids['ax']),str(ids['bx'])])
    assert own(created)=={} and created['progress']=={'complete':False,'waiting_for':both}
    assert created['status']=='vote' and created['queue'][0]['recipe']['id']==rid and created['queue'][0]['dish_type']=='main'
    vote_path=path+'/votes/'+rid
    first=a.put(vote_path,json={'choice':'no'})
    again=a.put(vote_path,json={'choice':'no'})
    assert first.status_code==200 and first.json()==again.json()
    assert own(a.get(path).json())=={rid:'no'}
    # Nobody else needs to look at a dish that is already out, and nobody is told why.
    other=b.get(path).json()
    assert own(other)=={} and other['queue']==[] and other['status']=='short' and other['more_available'] is False
    hidden=b.get(path+'/results').json()
    assert hidden['items']==[{'recipe_id':rid,'status':None,'score':None}]
    assert '"no"' not in b.get(path).text and 'rejected' not in b.get(path+'/results').text
    assert c.get(path).status_code==404
    assert c.put(vote_path,json={'choice':'yes'}).status_code==404
    assert TestClient(app).get(path).status_code==401
    assert b.put(path+'/votes/'+str(uuid4()),json={'choice':'yes'}).status_code==404
    assert a.put(vote_path,json={'choice':'invalid'}).status_code==422
    assert a.delete(vote_path).status_code==204
    assert a.delete(vote_path).status_code==204
    assert a.get(path).json()['progress']['waiting_for']==both
    assert a.put(vote_path,json={'choice':'favorite'}).status_code==200
    assert a.get(path).json()['status']=='waiting' and a.get(path).json()['progress']['waiting_for']==[str(ids['bx'])]
    assert b.get(path).json()['groups'][0]['found']==[]
    assert b.put(vote_path,json={'choice':'yes'}).status_code==200
    final=b.get(path+'/results').json()
    assert final['items']==[{'recipe_id':rid,'status':'matched','score':'90'}]
    assert own(b.get(path).json())=={rid:'yes'}
    assert [card['id'] for card in a.get(path).json()['groups'][0]['found']]==[rid]
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Vote))==2
    new,_,fresh=start(imports_api,week='2027-01-11')
    assert own(fresh)=={}
    assert a.get(path.rsplit('/',1)[0]).status_code==200
    assert a.get(new).json()['queue'][0]['recipe']['title']=='Testgericht mit Linsen'


def test_open_membership_stale_changes_closure_and_pinned_versions(imports_api):
    _,engine,ids,app,a=imports_api
    path,rid,created=start(imports_api)
    b=client(app,'b')
    assert a.post(path+'/close',json={'expected_revision':created['revision']}).status_code==409
    a.put(path+'/votes/'+rid,json={'choice':'yes'})
    stale=a.patch(path,json={'expected_revision':1,'membership_ids':[str(ids['ax'])]})
    assert stale.status_code==409
    current=a.get(path).json()
    narrowed=a.patch(path,json={'expected_revision':current['revision'],'membership_ids':[str(ids['ax'])]})
    assert narrowed.status_code==200 and narrowed.json()['progress']['complete'] is True
    assert b.put(path+'/votes/'+rid,json={'choice':'no'}).status_code==403
    revised=a.patch(path,json={'expected_revision':narrowed.json()['revision'],'membership_ids':[str(ids['ax']),str(ids['bx'])]})
    assert revised.json()['progress']['complete'] is False
    assert b.put(path+'/votes/'+rid,json={'choice':'favorite'}).status_code==200
    raw=json.loads(FIXTURE.read_bytes());raw['title']='New title after round creation'
    upload(a,ids['x'],json.dumps(raw))
    assert a.get(path).json()['own_choices'][0]['recipe']['title']=='Testgericht mit Linsen'
    assert a.get(path+'/recipes/'+rid).json()['title']=='Testgericht mit Linsen'
    assert a.get(path+'/recipes/'+str(uuid4())).status_code==404
    revision=a.get(path).json()['revision']
    closed=a.post(path+'/close',json={'expected_revision':revision})
    assert closed.status_code==200 and closed.json()['state']=='closed'
    for response in [a.patch(path,json={'expected_revision':closed.json()['revision'],'membership_ids':[]}),a.put(path+'/votes/'+rid,json={'choice':'no'}),a.delete(path+'/votes/'+rid)]:
        assert response.status_code==409 and response.json()['error']['code']=='ROUND_CLOSED'
    assert a.delete(f'/api/v1/admin/households/{ids["x"]}/members/{ids["bx"]}').status_code==204
    assert a.get(path+'/results').json()['items'][0]['score']=='90'
    assert b.get(path).status_code==404
    assert len(a.get(path).json()['membership_ids'])==2


def test_departure_recomputes_open_round_and_validates_references(imports_api):
    _,engine,ids,app,a=imports_api
    path,rid,created=start(imports_api)
    b=client(app,'b');b.put(path+'/votes/'+rid,json={'choice':'no'})
    a.put(path+'/votes/'+rid,json={'choice':'yes'})
    assert a.get(path+'/results').json()['items'][0]['status']=='rejected'
    a.delete(f'/api/v1/admin/households/{ids["x"]}/members/{ids["bx"]}')
    assert a.get(path+'/results').json()['items'][0]['status']=='matched'
    assert a.get(path).json()['membership_ids']==[str(ids['ax'])]
    rev=a.get(path).json()['revision']
    assert a.patch(path,json={'expected_revision':rev,'membership_ids':[str(ids['bx'])]}).status_code==404
    base=path.rsplit('/',1)[0]
    body={'week_start':'2027-01-11','membership_ids':[],'recipe_ids':[rid]}
    for change in [{'week_start':'2027-01-05'},{'week_start':'2027-01-04T00:00:00Z'},{'week_start':1799020800},{'membership_ids':[str(uuid4())]},{'recipe_ids':[str(uuid4())]},{'recipe_ids':[rid,rid]}]:
        assert a.post(base,json={**body,**change}).status_code in (404,422)
    assert a.post(base,json={**body,'week_start':'2027-01-04'}).status_code==409
    manual=a.post(base,json=body).json()
    assert manual['progress']['complete'] is True and manual['eligible'] is False
    assert a.get(base+'/'+manual['id']+'/results').json()['items'][0]['status']=='manual'
    assert a.put(base+'/'+manual['id']+'/votes/'+rid,json={'choice':'yes'}).status_code==403
    with Session(engine) as db:
        version=db.scalar(select(RecipeVersion).where(RecipeVersion.recipe_id==UUID(rid)))
        vid=version.id
    for model,values in [(RoundMember,dict(round_id=UUID(manual['id']),membership_id=ids['ax'])),(RoundRecipe,dict(round_id=UUID(manual['id']),recipe_id=UUID(rid),version_id=vid,dish_type='main',position=0)),(Vote,dict(round_id=UUID(manual['id']),recipe_id=UUID(rid),membership_id=ids['ax'],choice='yes'))]:
        with pytest.raises(IntegrityError),Session(engine) as db,db.begin():
            db.add(model(household_id=ids['y'],updated_at=NOW,**values));db.flush()


def test_no_partial_recipe_results_and_concurrent_duplicate_put(imports_api):
    from concurrent.futures import ThreadPoolExecutor
    _,engine,ids,app,a=imports_api
    path,rid,_=start(imports_api)
    raw=json.loads(FIXTURE.read_bytes());raw.update(id='another-recipe',title='Second candidate')
    upload(a,ids['x'],json.dumps(raw))
    recipe_ids=[item['id'] for item in a.get(f'/api/v1/households/{ids["x"]}/recipes').json()['items']]
    created=a.post(path.rsplit('/',1)[0],json={'week_start':'2027-01-11','membership_ids':[str(ids['ax']),str(ids['bx'])],'recipe_ids':recipe_ids}).json()
    second=path.rsplit('/',1)[0]+'/'+created['id']
    peers=[client(app,'a'),client(app,'a')]
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses=list(pool.map(lambda peer:peer.put(second+'/votes/'+rid,json={'choice':'no'}),peers))
    assert all(response.status_code==200 for response in responses)
    assert responses[0].json()==responses[1].json()
    b=client(app,'b');assert b.put(second+'/votes/'+rid,json={'choice':'yes'}).status_code==200
    assert a.get(second).json()['progress']['complete'] is False
    assert all(item['status'] is None and item['score'] is None for item in b.get(second+'/results').json()['items'])
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Vote).where(Vote.round_id==UUID(created['id'])))==2

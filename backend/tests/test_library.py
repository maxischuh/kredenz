import base64
from io import BytesIO
import json
from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.recipes.models import Recipe,RecipeVersion,RecipeOverride
from app.modules.recipes.nutrition import source_nutrition
from test_imports import imports_api,upload
from test_import_parser import FIXTURE
from test_accounts import client


def test_library_pagination_original_text_and_serving_override_survive_reimport(imports_api):
    settings,engine,ids,app,a=imports_api
    raw=json.loads(FIXTURE.read_bytes())
    for index in range(3):
        value={**raw,'id':f'list-{index}','title':'Shared title'}
        assert upload(a,ids['x'],json.dumps(value)).json()['created']==1
    path=f'/api/v1/households/{ids["x"]}/recipes'
    collected=[]; cursor=None
    while True:
        response=a.get(path,params={'limit':1,**({'cursor':cursor} if cursor else {})})
        assert response.status_code==200
        body=response.json(); collected.extend(body['items'])
        assert body['total']==3 and len(body['items'])==1
        cursor=body['next_cursor']
        if cursor is None:break
    assert len({item['id'] for item in collected})==3
    assert [item['id'] for item in collected]==sorted(item['id'] for item in collected)
    item=collected[0]; detail_path=path+'/'+item['id']
    detail=a.get(detail_path).json()
    assert detail['ingredients'][0]['lines']==['200 g rote Linsen','600 ml Wasser']
    assert detail['nutrition']['protein_score'] is None
    assert detail['active_min'] is None
    assert detail['thumbnail_url'] is None
    patch={'expected_revision':detail['revision'],'overrides':{'servings':'6'}}
    changed=a.patch(detail_path,json=patch)
    assert changed.status_code==200 and changed.json()['servings']=='6'
    assert a.patch(detail_path,json=patch).status_code==409
    with Session(engine) as db:
        recipe=db.scalar(select(Recipe).where(Recipe.id==item['id']))
        source_key=recipe.source_key
    source={**raw,'id':source_key,'title':'Shared title'}
    assert upload(a,ids['x'],json.dumps(source)).json()['unchanged']==1
    assert a.get(detail_path).json()['servings']=='6'
    source['yield']='8 Portionen'
    assert upload(a,ids['x'],json.dumps(source)).json()['updated']==1
    refreshed=a.get(detail_path).json()
    assert refreshed['servings']=='6' and refreshed['needs_review'] is True
    for value in ['0','-1','1,5','1e2',1,True,'0.00001','1.'+'0'*30+'1']:
        invalid=a.patch(detail_path,json={'expected_revision':refreshed['revision'],'overrides':{'servings':value}})
        assert invalid.status_code==422
        assert invalid.json()['error']['code']=='INVALID_SERVINGS'
    assert a.get(detail_path).json()['revision']==refreshed['revision']
    c=client(app,'c')
    assert c.get(path).status_code==404
    assert c.get(detail_path).status_code==404
    assert c.patch(detail_path,json={'expected_revision':1,'overrides':{'servings':'2'}}).status_code==404
    for bad in ['not-a-cursor',base64.urlsafe_b64encode(b'[123,456]').decode()]:
        assert a.get(path,params={'cursor':bad}).status_code==422
    assert a.get(path,params={'limit':0}).status_code==422
    assert a.get(path,params={'limit':101}).status_code==422


def test_media_is_authorized_and_original_source_is_not_exposed(imports_api):
    settings,engine,ids,app,a=imports_api
    raw=json.loads(FIXTURE.read_bytes())
    image=BytesIO();Image.new('RGB',(16,16),'green').save(image,format='PNG')
    raw['images']=[base64.b64encode(image.getvalue()).decode()]
    raw['link']='javascript:alert(1)';raw['notes']='<script>never execute</script>'
    upload(a,ids['x'],json.dumps(raw))
    path=f'/api/v1/households/{ids["x"]}/recipes'
    listing=a.get(path).json()['items'][0]
    detail=a.get(path+'/'+listing['id']).json()
    assert detail['source_url'] is None and detail['source_label']=='javascript:alert(1)'
    assert detail['notes']=='<script>never execute</script>'
    assert 'raw_ref' not in detail
    media=detail['media'][0]
    response=a.get(media['url'])
    assert response.status_code==200 and response.headers['content-type'].startswith('image/')
    assert response.headers['cache-control']=='no-store'
    assert a.get(media['thumbnail_url']).status_code==200
    c=client(app,'c')
    assert c.get(media['url']).status_code==404
    foreign_url=media['url'].replace(str(ids['x']),str(ids['y']))
    assert c.get(foreign_url).status_code==404


def test_unambiguous_source_nutrients_are_decimal_and_basis_sensitive():
    text='Pro Portion: 580 kcal, 42 g Protein, 14 g Ballaststoffe, 61 g Kohlenhydrate, 20 g Fett'
    view=source_nutrition(text)
    assert view.kcal=='580' and view.protein_g=='42'
    assert view.protein_score.startswith('0.7241') and view.protein_band=='good'
    assert source_nutrition('580 kcal, 42 g Protein').status=='unknown'
    assert source_nutrition(text,yield_changed=True).protein_score is None
    assert source_nutrition(text,yield_changed=True).status=='needs_review'
    assert source_nutrition('per serving: 500 kcal, Protein: 40 g').protein_band=='high'
    assert source_nutrition('per serving: 0 kcal, Protein: 40 g').protein_score is None
    assert source_nutrition('per serving: 500 kcal, Protein: -4 g').status=='needs_review'

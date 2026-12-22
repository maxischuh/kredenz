from io import BytesIO

from fastapi.testclient import TestClient
from PIL import Image
import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.core.database import create_database_engine
from app.main import create_app
from conftest import migrate
from test_accounts import NOW, ORIGIN, client, seed

PATH = '/api/v1/me/avatar'
PICTURE = PATH + '/picture'
DEFAULT = {'color': 'orange', 'picture_id': None}


def image(mode='RGB', size=(60, 30), color='red', format_name='JPEG', **options):
    output = BytesIO()
    Image.new(mode, size, color).save(output, format=format_name, **options)
    return output.getvalue()


def decoded(response):
    assert response.status_code == 200
    assert response.headers['content-type'] == 'image/jpeg'
    assert response.headers['cache-control'] == 'no-store'
    return Image.open(BytesIO(response.content))


@pytest.fixture
def avatar_api(account_db):
    settings, engine = account_db
    seed(engine)
    return create_app(settings, clock=lambda: NOW)


def test_color_is_personal_and_follows_the_user(avatar_api):
    a, b = client(avatar_api, 'a'), client(avatar_api, 'b')
    assert a.get('/api/v1/me').json()['avatar'] == DEFAULT
    assert a.put(PATH, json={'color': 'blue'}).json() == {'color': 'blue', 'picture_id': None}
    assert client(avatar_api, 'a').get('/api/v1/me').json()['avatar']['color'] == 'blue'
    assert b.get('/api/v1/me').json()['avatar'] == DEFAULT
    for body in [{'color': 'neon'}, {'color': None}, {}, {'color': 'red', 'user_id': 'x'}]:
        assert a.put(PATH, json=body).status_code == 422
    assert a.get('/api/v1/me').json()['avatar']['color'] == 'blue'


def test_picture_is_scaled_stripped_replaced_and_removed(avatar_api):
    a, b = client(avatar_api, 'a'), client(avatar_api, 'b')
    a.put(PATH, json={'color': 'pink'})
    assert a.get(PICTURE).status_code == 404
    exif = Image.Exif()
    exif[0x010E] = 'private description'
    first = a.put(PICTURE, content=image(exif=exif)).json()
    assert first['color'] == 'pink' and first['picture_id']
    assert a.get('/api/v1/me').json()['avatar'] == first
    stored = decoded(a.get(PICTURE))
    assert stored.size == (256, 256) and not stored.getexif()
    assert b.get(PICTURE).status_code == 404
    assert b.get('/api/v1/me').json()['avatar'] == DEFAULT
    # Transparent areas become white instead of black.
    second = a.put(PICTURE, content=image('RGBA', color=(0, 0, 0, 0), format_name='PNG')).json()
    assert second['picture_id'] != first['picture_id']
    assert min(decoded(a.get(PICTURE)).getpixel((128, 128))) > 250
    assert a.delete(PICTURE).json() == {'color': 'pink', 'picture_id': None}
    assert a.get(PICTURE).status_code == 404


def test_picture_orientation_is_applied(avatar_api):
    a = client(avatar_api, 'a')
    picture = Image.new('RGB', (100, 100), 'red')
    picture.paste('blue', (0, 0, 100, 50))
    exif = Image.Exif()
    exif[0x0112] = 3  # upside down
    output = BytesIO()
    picture.save(output, format='JPEG', exif=exif)
    assert a.put(PICTURE, content=output.getvalue()).status_code == 200
    red, _, blue = decoded(a.get(PICTURE)).getpixel((128, 20))
    assert red > 200 and blue < 60


def test_unreadable_or_oversized_pictures_keep_the_old_one(account_db):
    settings, engine = account_db
    seed(engine)
    app = create_app(settings.model_copy(update={'max_image_pixels': 10_000}), clock=lambda: NOW)
    a = client(app, 'a')
    before = a.put(PICTURE, content=image()).json()
    for data in [b'', b'not an image', image()[:200], image(format_name='BMP'), image(size=(101, 100))]:
        response = a.put(PICTURE, content=data)
        assert (response.status_code, response.json()['error']['code']) == (422, 'INVALID_PICTURE')
    response = a.put(PICTURE, content=b'x' * (settings.max_json_bytes + 1))
    assert (response.status_code, response.json()['error']['code']) == (413, 'REQUEST_LIMIT')
    assert a.get('/api/v1/me').json()['avatar'] == before


def test_avatar_requires_session_origin_and_csrf(avatar_api):
    anonymous = TestClient(avatar_api, base_url='https://testserver')
    assert anonymous.get(PICTURE).status_code == 401
    a = client(avatar_api, 'a')
    for method, path, body in [('PUT', PATH, {'json': {'color': 'red'}}), ('PUT', PICTURE, {'content': image()}), ('DELETE', PICTURE, {})]:
        assert anonymous.request(method, path, headers=ORIGIN, **body).status_code == 401
        assert a.request(method, path, headers={'x-csrf-token': 'wrong'}, **body).status_code == 403
        assert a.request(method, path, headers={'origin': 'https://other.invalid'}, **body).status_code == 403
    assert a.get('/api/v1/me').json()['avatar'] == DEFAULT


def test_avatar_migration_reverses_and_constrains(pg_settings):
    migrate(pg_settings)
    engine = create_database_engine(pg_settings)
    insert = text('INSERT INTO user_avatars (id,updated_at,user_id,color,picture_id) VALUES (gen_random_uuid(),:now,:user,:color,:picture)')
    try:
        user = seed(engine)['a']
        for color, picture in [('neon', None), ('red', user)]:
            with pytest.raises(IntegrityError), engine.begin() as connection:
                connection.execute(insert, {'now': NOW, 'user': user, 'color': color, 'picture': picture})
        migrate(pg_settings, '0023', 'downgrade')
        migrate(pg_settings)
        with engine.connect() as connection:
            assert connection.scalar(text('SELECT count(*) FROM users')) == 3
    finally:
        engine.dispose()

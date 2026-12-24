"""Fills this week of the demo household on the test server, so the UI tests find a plan and a shopping list.

Start `backend/tests/serve_e2e.py` first. Never point this at a server people use."""
import datetime
import http.cookiejar
import json
import sys
import urllib.request

SERVER = sys.argv[1] if len(sys.argv) > 1 else 'http://127.0.0.1:8001'
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
token = ''


def call(method, path, body=None):
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(SERVER + '/api/v1' + path, data, {'Origin': SERVER, 'Content-Type': 'application/json', 'X-CSRF-Token': token}, method=method)
    with opener.open(request) as response:
        text = response.read()
    return json.loads(text) if text else None


if call('GET', '/admin/demo')['login'] is None:
    call('POST', '/admin/demo', {'language': 'de'})
login = call('GET', '/admin/demo')['login']
call('POST', '/sessions', {'login': login})
me = call('GET', '/me')
token = me['csrf_token']
household = '/households/' + me['households'][0]['id']
today = datetime.date.today()
monday = str(today - datetime.timedelta(today.weekday()))
week = call('GET', f'{household}/rounds/week?week_start={monday}')
if week['plan'] is None:
    vote = week['round'] or call('POST', household + '/rounds', {'week_start': monday})
    path = f'{household}/rounds/{vote["id"]}'
    while vote['queue']:
        call('PUT', f'{path}/votes/{vote["queue"][0]["recipe"]["id"]}', {'choice': 'yes'})
        vote = call('GET', path)
    week['plan'] = call('POST', path + '/plan')['plan']
if week['plan']['state'] == 'draft':
    call('POST', f'{household}/plans/{week["plan"]["id"]}/confirm', {'expected_revision': week['plan']['revision']})
print(f'{login}: the week from {monday} is confirmed.')

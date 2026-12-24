from fastapi.testclient import TestClient

from app.case_management import initialize_case_store
from app.db import connect
from app.main import app


def test_saved_investigations_home_and_list():
    initialize_case_store()
    client = TestClient(app)
    home = client.get('/api/v1/home').json()
    assert home['saved_investigations_count'] == 0
    assert home['recent_investigations'] == []
    url = '/api/v1/workspace/investigations'
    saved = client.post(url, json={'title': 'Latest review', 'notes': 'Private notes', 'snapshot': {'risk': 'Low'}})
    assert saved.status_code == 201
    record = saved.json()
    with connect() as db:
        db.executemany('''INSERT INTO investigations
            (id, tenant_id, owner_user_id, title, created_at, updated_at, retention_until)
            VALUES (?, ?, ?, ?, ?, ?, ?)''', [
            (f'old-{i}', 'default', 'admin-1', 'Older review', '2020-01-01', '2020-01-01', '2099-01-01')
            for i in range(200)
        ] + [
            ('other-owner', 'default', 'other', 'Foreign review', '2020-01-01', '2099-01-01', '2099-01-01'),
            ('other-tenant', 'other', 'admin-1', 'Foreign review', '2020-01-01', '2099-01-01', '2099-01-01'),
        ])
    listing = client.get(url).json()
    assert listing['total'] == 201 and len(listing['items']) == 200
    assert listing['items'][0]['id'] == record['id']
    assert client.get(url, params={'q': 'Foreign'}).json() == {'total': 0, 'items': []}
    assert client.get(url, params={'q': 'Older'}).json()['total'] == 200
    home = client.get('/api/v1/home').json()
    assert home['saved_investigations_count'] == 201
    recent = home['recent_investigations']
    assert len(recent) == 5 and recent[0]['id'] == record['id']
    assert all('notes' not in row and 'snapshot' not in row for row in recent)
    assert client.get(url + '/other-tenant').status_code == 404
    assert client.get(url + '/' + record['id']).json()['snapshot_integrity'] == 'intact'

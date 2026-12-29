import pytest

from app.importer import TEMPLATE, parse_csv


def test_csv_preserves_blanks_and_rejects_invalid_values():
    rows = parse_csv((TEMPLATE + '2025,100,10,,50,-2,200\n').encode())
    assert rows[0]['total_debt'] is None
    assert rows[0]['operating_cash_flow'] == -2
    for data in ('2025,NaN,10,1,2,3,4', '2025,-1,10,1,2,3,4',
                 '2025,100,10,1,2,3,4,5', '2025,100,10,1,2,3,4\n2025,1,2,3,4,5,6'):
        with pytest.raises(ValueError):
            parse_csv((TEMPLATE + data).encode())


def test_create_import_and_replace(signed_in):
    client = signed_in
    demos = client.get('/api/companies').json()
    assert all(c['is_demo'] for c in demos)
    company = client.post('/api/companies', json={'name': 'Test Company', 'symbol': 'TEST', 'sector': 'Test'}).json()
    cid = company['id']
    assert client.post('/api/companies', json={'name': 'Duplicate', 'symbol': 'test', 'sector': 'Test'}).status_code == 409
    url = f'/api/companies/{cid}/import'
    content = (TEMPLATE + '2024,100,10,5,50,12,200\n2025,120,12,6,60,14,240\n').encode()

    def upload(target):
        return client.post(target, files={'file': ('data.csv', content, 'text/csv')})

    assert upload(url).status_code == 200
    assert upload(url).status_code == 409
    assert upload(url + '?replace=true').status_code == 200
    detail = client.get(f'/api/companies/{cid}').json()
    assert detail['history'][-1]['return_on_equity'] == pytest.approx(12 / 55 * 100)
    assert upload(f"/api/companies/{demos[0]['id']}/import").status_code == 400
    assert client.get('/api/template').text == TEMPLATE

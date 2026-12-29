from io import BytesIO

from pypdf import PdfReader

from app.importer import TEMPLATE
from app.research_pdf import format_value


def test_pdf_requires_authentication(client):
    assert client.get('/api/companies/1/research.pdf').status_code == 401


def test_research_pdf_contains_selected_company_and_calculated_history(signed_in):
    client = signed_in
    company = client.post('/api/companies', json={
        'name': 'Test & Company', 'symbol': 'TEST', 'sector': 'Industrials'
    }).json()
    cid = company['id']
    csv = (TEMPLATE + '2024,100,10,5,50,12,200\n2025,120,12,,60,14,240\n').encode()
    assert client.post(f'/api/companies/{cid}/import', files={'file': ('data.csv', csv)}).status_code == 200
    response = client.get(f'/api/companies/{cid}/research.pdf')
    assert response.status_code == 200
    assert response.headers['content-type'] == 'application/pdf'
    assert 'attachment;' in response.headers['content-disposition']
    assert response.headers['cache-control'] == 'no-store'
    reader = PdfReader(BytesIO(response.content))
    text = '\n'.join(page.extract_text() for page in reader.pages)
    for value in ('Test & Company', 'TEST', 'Financial trends', 'Annual history', 'FY 2025',
                  'Revenue growth', '20.0%', 'N/A', 'P/E ratio'):
        assert value in text


def test_empty_and_fictional_reports(signed_in):
    client = signed_in
    demo = client.get('/api/companies').json()[0]
    report = client.get(f"/api/companies/{demo['id']}/research.pdf")
    assert 'Fictional demonstration data' in PdfReader(BytesIO(report.content)).pages[0].extract_text()
    company = client.post('/api/companies', json={
        'name': 'Empty', 'symbol': 'EMPTY', 'sector': 'Test'
    }).json()
    report = client.get(f"/api/companies/{company['id']}/research.pdf")
    assert 'No annual financial data available' in PdfReader(BytesIO(report.content)).pages[0].extract_text()
    assert client.get('/api/companies/999999/research.pdf').status_code == 404


def test_format_missing_and_zero():
    assert format_value(None, 'percent') == 'N/A'
    assert format_value(0, 'amount') == '0'
    assert format_value(1.25, 'multiple') == '1.25x'

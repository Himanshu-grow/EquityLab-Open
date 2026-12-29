"""Operator check for the indexed originals. No credentials, app, DB or public file access."""
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import sys
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.parse import urlsplit

DIRECTORY = Path(__file__).with_name('directory.json')


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def retrieve(source):
    # URLs and digests come only from the versioned directory.
    url = source.get('download', source['source_url'])
    p = urlsplit(url)
    if p.scheme != 'https' or p.netloc not in {
        'raw.githubusercontent.com', 'resources.groww.in', 'www.axis.bank.in', 'itcportal.com'
    }:
        raise ValueError('Unsupported document host')
    is_xml = 'download' in source
    limit = 5_000_000
    with build_opener(NoRedirect).open(Request(url, headers={
        'User-Agent': 'EquityLab-research/1.0'}), timeout=10) as response:
        if response.status != 200:
            raise ValueError('Unexpected document status')
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError('Oversized document')
    if not is_xml and not data.startswith(b'%PDF-'):
        raise ValueError('Missing PDF signature')
    if is_xml and b'\r' not in data and sha256(data).hexdigest() != source['sha256']:
        # Some mirrors check out the original CRLF files as LF. Accept only exact hashes.
        data = data.replace(b'\n', b'\r\n')
    if sha256(data).hexdigest() != source['sha256']:
        raise ValueError('Source digest changed')
    return data


class Health(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(204 if self.path == '/healthz' else 404)
        self.end_headers()


if __name__ == '__main__':
    checked = set()
    failures = 0
    for key, company in json.loads(DIRECTORY.read_text()).items():
        for item in company['sources']:
            if item['sha256'] in checked:
                continue
            checked.add(item['sha256'])
            try:
                data = retrieve(item)
                print('FILING_CHECK', key, item['year'], 'verified', len(data), flush=True)
            except Exception as exc:
                failures += 1
                print('FILING_CHECK', key, item['year'], type(exc).__name__,
                      getattr(exc, 'code', ''), flush=True)
            if '--all' not in sys.argv:
                break
    print('FILING_CHECK complete', len(checked), 'failures', failures, flush=True)
    if '--health' in sys.argv:
        HTTPServer(('0.0.0.0', int(os.environ['PORT'])), Health).serve_forever()
    sys.exit(int(bool(failures)))

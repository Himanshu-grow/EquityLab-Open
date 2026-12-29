"""Read a structured SEC instance only from an explicit link in the filing index."""
from html.parser import HTMLParser
from io import BytesIO
import re

from defusedxml.ElementTree import iterparse

from ..reporting import currencies

X = '{http://www.xbrl.org/2003/instance}'
ISO = 'http://www.xbrl.org/2003/iso4217'


class InstanceLink(HTMLParser):
    def __init__(self, directory):
        super().__init__()
        self.directory = directory
        self.paths = set()

    def handle_starttag(self, tag, attrs):
        path = dict(attrs).get('href') or ''
        if tag == 'a' and re.fullmatch(re.escape(self.directory) + r'[\w.-]+_html?\.xml', path, re.I):
            self.paths.add(path)


def read_instance(raw, cik, end, accession, filed, form, tags):
    """Convert entity-wide annual facts to the same structure as Company Facts."""
    contexts, measures, names, facts = {}, {}, {}, []
    depth = 0
    for event, node in iterparse(BytesIO(raw), events=('start-ns', 'start', 'end'),
                                 forbid_dtd=True, forbid_entities=True, forbid_external=True):
        if event == 'start-ns':
            prefix, uri = node
            if prefix in names and names[prefix] != uri:
                raise ValueError('Ambiguous namespace.')
            names[prefix] = uri
            continue
        if event == 'start':
            depth += 1
            if depth > 80 or (depth == 1 and node.tag != X + 'xbrl'):
                raise ValueError('Unsupported instance structure.')
            continue
        depth -= 1
        if depth != 1:
            continue
        ident = node.get('id')
        if node.tag == X + 'context':
            if not ident or ident in contexts:
                raise ValueError('Ambiguous entity context.')
            contexts[ident] = None
            entity = node.find(X+'entity/'+X+'identifier')
            instant = node.findtext(X+'period/'+X+'instant')
            finish = node.findtext(X+'period/'+X+'endDate')
            start = node.findtext(X+'period/'+X+'startDate')
            if (entity is not None and entity.get('scheme') == 'http://www.sec.gov/CIK'
                    and (entity.text or '').strip().zfill(10) == cik
                    and node.find('.//'+X+'segment') is None and node.find(X+'scenario') is None
                    and ((instant == end and not start and not finish) or (not instant and finish == end and start))):
                contexts[ident] = {'start': start} if start else {}
        elif node.tag == X + 'unit':
            if not ident or ident in measures:
                raise ValueError('Ambiguous currency unit.')
            measures[ident] = None
            prefix, _, code = (node.findtext(X+'measure') or '').strip().partition(':')
            if len(node) == 1 and names.get(prefix) == ISO and code in currencies():
                measures[ident] = code
        else:
            uri, _, tag = node.tag[1:].partition('}')
            if tag in tags and node.text and re.fullmatch(r'-?\d{1,26}(?:\.\d{1,12})?', node.text.strip()):
                if re.fullmatch(r'https?://xbrl\.ifrs\.org/taxonomy/[\d-]+/ifrs-full', uri):
                    taxonomy = 'ifrs-full'
                elif re.fullmatch(r'https?://fasb\.org/us-gaap/[\d-]+', uri):
                    taxonomy = 'us-gaap'
                else:
                    continue
                facts.append((taxonomy, tag, node.get('contextRef'), node.get('unitRef'), node.text.strip()))
        node.clear()
    available = {}
    for taxonomy, tag, ref, unit, raw_value in facts:
        period, code = contexts.get(ref), measures.get(unit)
        if period is None or not code:
            continue
        item = dict(period, form=form, end=end, filed=filed, accn=accession,
                    val=float(raw_value) if '.' in raw_value else int(raw_value))
        available.setdefault(taxonomy, {}).setdefault(tag, {'units': {}})['units'].setdefault(code, []).append(item)
    return available

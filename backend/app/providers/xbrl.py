"""Conservative XBRL / well-formed inline XBRL extraction. No taxonomy is fetched."""
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from io import BytesIO
import re

from defusedxml.ElementTree import iterparse
from defusedxml.common import DefusedXmlException
from xml.etree.ElementTree import ParseError

XBRLI = 'http://www.xbrl.org/2003/instance'
XBRLDI = 'http://xbrl.org/2006/xbrldi'
IX = 'http://www.xbrl.org/2013/inlineXBRL'
ISO = 'http://www.xbrl.org/2003/iso4217'
XSI = 'http://www.w3.org/2001/XMLSchema-instance'
MAX_BYTES = 5_000_000


def split_tag(tag):
    if tag.startswith('{'):
        return tag[1:].split('}', 1)
    return '', tag


def annual(start, end):
    try:
        following = start.replace(year=start.year + 1)
    except ValueError:
        following = start.replace(year=start.year + 1, day=28)
    return following - timedelta(days=1) == end


def parse_date(value):
    try:
        return date.fromisoformat(value)
    except (ValueError, TypeError) as exc:
        raise ValueError('Invalid XBRL date.') from exc


def legacy_annual(root, contexts, symbol, end):
    """Only for digest-pinned, reviewed legacy NSE documents, never uploads.

    The old export labels both durations with quarter dates or omits their
    definitions. Require independent explicit dates on the annual column.
    """
    def label(ref, key):
        vals = {e.text for e in root if e.get('contextRef') == ref and
                split_tag(e.tag)[1] == key and e.text}
        if len(vals) != 1:
            raise ValueError('Ambiguous legacy column metadata.')
        return vals.pop()

    start = parse_date(label('FourD', 'DateOfStartOfReportingPeriod'))
    if (not annual(start, end) or parse_date(label('FourD', 'DateOfEndOfReportingPeriod')) != end
            or label('OneD', 'ReportingQuarter') != 'Yearly'
            or label('OneD', 'Symbol') != symbol
            or label('OneD', 'DateOfStartOfFinancialYear') != start.isoformat()
            or label('OneD', 'DateOfEndOfFinancialYear') != end.isoformat()
            or {ctx['entity'] for ctx in contexts.values()} != {symbol}):
        raise ValueError('Inconsistent legacy annual period or entity.')
    # Missing contexts cannot supply quarter or balance sheet figures.
    excluded = dict(usable=False, start=None, end=None, instant=None,
                    entity=symbol, scheme='', consolidated=False)
    contexts.setdefault('OneD', excluded)
    contexts.setdefault('OneI', excluded)
    contexts['FourD'] = dict(excluded, usable=True, start=start, end=end)


class IndianXBRLProvider:
    key = ''
    namespace_pattern = ''

    def accepts(self, namespace):
        return bool(re.fullmatch(self.namespace_pattern, namespace, re.IGNORECASE))

    def parse(self, content, period_end, symbol, *, issuer=None, legacy=False):
        if not content or len(content) > MAX_BYTES:
            raise ValueError('Upload an XML or XHTML filing of at most 5 MB.')
        end = parse_date(period_end)
        if not 1900 <= end.year <= 2100:
            raise ValueError('Reporting year must be between 1900 and 2100.')
        namespaces, depth, count = {}, 0, 0
        try:
            parser = iterparse(BytesIO(content), events=('start', 'end', 'start-ns'),
                               forbid_dtd=True, forbid_entities=True, forbid_external=True)
            for event, item in parser:
                if event == 'start-ns':
                    prefix, uri = item
                    if prefix in namespaces and namespaces[prefix] != uri:
                        raise ValueError('Rebound XML namespace prefixes are unsupported.')
                    namespaces[prefix] = uri
                elif event == 'start':
                    depth += 1
                    count += 1
                    if depth > 64 or count > 100000:
                        raise ValueError('Filing XML exceeds complexity limits.')
                else:
                    depth -= 1
            root = parser.root
        except (ParseError, DefusedXmlException) as exc:
            raise ValueError('Invalid or unsafe XML. DTDs and entities are prohibited.') from exc
        if root.tag != f'{{{XBRLI}}}xbrl' and not root.tag.endswith('}html'):
            raise ValueError('Expected an XBRL instance or well-formed inline XBRL document.')

        def qname(value):
            if not value or ':' not in value:
                return '', value or ''
            prefix, local = value.split(':', 1)
            return namespaces.get(prefix, ''), local

        contexts, units = {}, {}
        for element in root.iter(f'{{{XBRLI}}}context'):
            ident = element.get('id')
            if not ident or ident in contexts:
                raise ValueError('Missing or duplicate XBRL context ID.')
            entity = element.find(f'{{{XBRLI}}}entity/{{{XBRLI}}}identifier')
            period = element.find(f'{{{XBRLI}}}period')
            if entity is None or period is None:
                raise ValueError('A context is missing its entity or period.')
            start = period.findtext(f'{{{XBRLI}}}startDate')
            finish = period.findtext(f'{{{XBRLI}}}endDate')
            instant = period.findtext(f'{{{XBRLI}}}instant')
            dimensions = list(element.iter(f'{{{XBRLDI}}}explicitMember'))
            typed = list(element.iter(f'{{{XBRLDI}}}typedMember'))
            # Only an explicit consolidated member can be safely used. Segments are excluded.
            consolidated = bool(dimensions) and not typed and all(
                (d.text or '').strip().split(':')[-1] == 'ConsolidatedMember'
                and 'consolidat' in d.get('dimension', '').lower() for d in dimensions)
            segment = element.find(f'{{{XBRLI}}}entity/{{{XBRLI}}}segment')
            scenario = element.find(f'{{{XBRLI}}}scenario')
            dimensional = bool(dimensions or typed or segment is not None or scenario is not None)
            contexts[ident] = {
                'entity': (entity.text or '').strip(), 'scheme': entity.get('scheme', ''),
                'start': parse_date(start) if start else None,
                'end': parse_date(finish) if finish else None,
                'instant': parse_date(instant) if instant else None,
                'usable': not dimensional or consolidated,
                'consolidated': consolidated,
            }
        for element in root.iter(f'{{{XBRLI}}}unit'):
            ident = element.get('id')
            measures = element.findall(f'{{{XBRLI}}}measure')
            if not ident or ident in units:
                raise ValueError('Missing or duplicate XBRL unit ID.')
            units[ident] = len(measures) == 1 and qname((measures[0].text or '').strip()) == (ISO, 'INR')

        if legacy and issuer is not None:
            legacy_annual(root, contexts, symbol, end)
        facts = []
        for element in root.iter():
            ns, local = split_tag(element.tag)
            if ns == IX and local in ('nonFraction', 'nonNumeric'):
                ns, local = qname(element.get('name'))
            elif not self.accepts(ns):
                continue
            if not self.accepts(ns) or not element.get('contextRef'):
                continue
            ctx = contexts.get(element.get('contextRef'))
            if ctx is None:
                raise ValueError('A fact references an unknown context.')
            if element.get(f'{{{XSI}}}nil') in ('true', '1'):
                value = None
            else:
                value = ''.join(element.itertext()).strip()
            facts.append((local, ctx, element, value))

        scope_values = {str(v).strip().lower() for name, _, _, v in facts
                        if name in ('NatureOfReportStandaloneConsolidated',
                                    'NatureOfReportStandaloneOrConsolidated') and v}
        if any('standalone' in v for v in scope_values):
            raise ValueError('Standalone filings are not supported. Supply consolidated statements.')
        if not any('consolidated' in v for v in scope_values) and not any(c['consolidated'] for c in contexts.values()):
            raise ValueError('Cannot establish consolidated scope from this filing.')
        declared_consolidated = any('consolidated' in v for v in scope_values)
        audited = {str(v).strip().lower() for name, _, _, v in facts
                   if name == 'WhetherResultsAreAuditedOrUnaudited' and v}
        if any('unaudited' in v or 'un-audited' in v for v in audited):
            raise ValueError('Unaudited filings are not supported.')
        for ctx in contexts.values():
            ctx['usable'] = ctx['usable'] and (declared_consolidated or ctx['consolidated'])
        symbols = {str(v).strip().upper() for name, _, _, v in facts
                   if name in ('NSESymbol', 'Symbol') and v and str(v).strip().upper() != 'NOTLISTED'}
        symbols.update(c['entity'].upper() for c in contexts.values() if c['scheme'].endswith('/NSESymbol'))
        if symbols and symbols != {symbol.upper()}:
            raise ValueError('The filing symbol does not match the selected company.')

        annual_contexts = [c for c in contexts.values() if c['usable'] and c['start'] and c['end'] == end
                           and annual(c['start'], end)]
        starts = {c['start'] for c in annual_contexts}
        if len(starts) != 1:
            raise ValueError('Expected one unambiguous 12-month reporting period ending on the selected date.')
        start = starts.pop()
        entities = {c['entity'] for c in annual_contexts}
        if len(entities) != 1 or not next(iter(entities)):
            raise ValueError('Reporting entity is missing or ambiguous.')
        entity = next(iter(entities))
        if issuer is not None:
            # March result packages also contain the quarter. Require explicit audit
            # and scope facts on the matching full-year context for automatic imports.
            for tag, required in (('WhetherResultsAreAuditedOrUnaudited', 'audited'),
                                  ('NatureOfReportStandaloneConsolidated', 'consolidated')):
                labels = {v.strip().lower() for name, ctx, _, v in facts
                          if name == tag and v and ctx in annual_contexts}
                if labels != {required}:
                    raise ValueError('Annual audit or consolidation status is missing or ambiguous.')
            for tag, expected in [('ISIN', issuer['isin']), ('ScripCode', issuer['bse'])]:
                codes = {v.strip().upper() for name, _, _, v in facts if name == tag and v}
                if codes and codes != {expected}:
                    raise ValueError(f'Unexpected {tag} for this company.')
            if symbols != {symbol} or entity not in (issuer['bse'], symbol):
                raise ValueError('The annual entity does not match the selected listing.')
        if len(entity) > 160:
            raise ValueError('Reporting entity identifier is too long.')
        warnings, used = [], {}
        if legacy:
            warnings.append('Legacy NSE export. Annual column verified using explicit reporting and fiscal dates.')
        if not audited:
            warnings.append('Audit status was not identified. Verify the audited annual statement.')

        def get(names, instant=False):
            for name in names:
                matches = []
                for tag, ctx, element, raw in facts:
                    if tag != name or not ctx['usable'] or ctx['entity'] != entity:
                        continue
                    if (ctx['instant'] != end if instant else (ctx['start'], ctx['end']) != (start, end)):
                        continue
                    if raw is None:
                        continue
                    if not units.get(element.get('unitRef'), False):
                        raise ValueError(f'{name} does not have a supported INR unit.')
                    matches.append(self.number(element, raw))
                if matches:
                    if len(set(matches)) != 1:
                        raise ValueError(f'Conflicting duplicate facts for {name}.')
                    used[name] = str(matches[0])
                    return matches[0]
            return None

        def balance(total, current, noncurrent):
            value = get(total, True)
            if value is not None:
                return value
            a, b = get(current, True), get(noncurrent, True)
            if a is None or b is None:
                if a is not None or b is not None:
                    warnings.append('Incomplete current/non-current split; total left blank.')
                return None
            return a + b

        revenue = get(('RevenueFromOperations',))
        bank_profit = 'ProfitLossAfterTaxesMinorityInterestAndShareOfProfitLossOfAssociates'
        profit = get(('ProfitOrLossAttributableToOwnersOfParent', 'ProfitLossAttributableToOwnersOfParent',
                      bank_profit))
        if profit is None:
            profit = get(('ProfitLossForPeriod', 'ProfitLossForThePeriod'))
            if profit is not None:
                warnings.append('Profit is group profit, including any non-controlling interests.')
        equity = get(('EquityAttributableToOwnersOfParent',), True)
        if bank_profit in used and equity is None:
            capital, reserves = get(('Capital',), True), get(('ReservesAndSurplus',), True)
            if capital is not None and reserves is not None:
                equity = capital + reserves
            warnings.append('Bank total income is distinct from revenue from operations. '
                            'Bank equity requires both capital and reserves and surplus.')
        borrowings = balance(('Borrowings',), ('BorrowingsCurrent', 'ShortTermBorrowings'),
                             ('BorrowingsNoncurrent', 'LongTermBorrowings'))
        securities = balance(('DebtSecurities',), ('DebtSecuritiesCurrent',), ('DebtSecuritiesNoncurrent',))
        debt = borrowings + securities if borrowings is not None and securities is not None else None
        leases = balance(('LeaseLiabilities',), ('LeaseLiabilitiesCurrent',), ('LeaseLiabilitiesNoncurrent',))
        cash = get(('CashFlowsFromUsedInOperatingActivities', 'NetCashFlowsFromUsedInOperatingActivities',
                    'NetCashGeneratedFromUsedInOperatingActivities'))
        values = dict(revenue=revenue, net_profit=profit, total_debt=debt, lease_liabilities=leases,
                      borrowings=borrowings, debt_securities=securities,
                      shareholders_equity=equity, operating_cash_flow=cash, market_capitalization=None)
        for key, value in values.items():
            if value is None:
                warnings.append(f'{key} not available in the selected filing.')
            elif abs(value) > Decimal('1e15') or (key in ('revenue', 'total_debt', 'lease_liabilities',
                                                          'borrowings', 'debt_securities') and value < 0):
                raise ValueError(f'Invalid {key} value.')
        if all(values[k] is None for k in ('revenue', 'net_profit', 'operating_cash_flow')):
            raise ValueError('No supported annual financial facts found.')
        if not symbols:
            warnings.append('No NSE symbol in the filing. Verify the entity identifier before saving.')
        return {'financial_year': end.year, 'period_start': start.isoformat(), 'period_end': end.isoformat(),
                'entity_identifier': entity, 'values': {k: float(v) if v is not None else None for k, v in values.items()},
                'warnings': warnings, 'facts_used': used}

    @staticmethod
    def number(element, raw):
        if element.get('continuedAt'):
            raise ValueError('Continued numeric facts are unsupported.')
        fmt = element.get('format', '').split(':')[-1].lower()
        if fmt and fmt not in ('num-dot-decimal', 'numdotdecimal', 'num-dot-decimal-in', 'numdotdecimalin'):
            raise ValueError('Unsupported inline numeric transformation.')
        if len(raw) > 80 or not re.fullmatch(r'[+-]?(?:\d+|\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})*,\d{3})(?:\.\d+)?', raw):
            raise ValueError('Unsupported numeric representation.')
        scale = element.get('scale', '0')
        if not re.fullmatch(r'-?\d{1,2}', scale) or abs(int(scale)) > 12:
            raise ValueError('Invalid inline scale.')
        sign = element.get('sign', '')
        if sign not in ('', '-') or (sign == '-' and raw.startswith(('-', '+'))):
            raise ValueError('Invalid inline sign.')
        try:
            value = Decimal(raw.replace(',', '')) * (Decimal(10) ** int(scale))
        except InvalidOperation as exc:
            raise ValueError('Invalid numeric fact.') from exc
        if sign == '-':
            value = -value
        # XBRL monetary values are in INR, regardless of decimals or presentation rounding.
        return value / Decimal(10_000_000)


class NSEProvider(IndianXBRLProvider):
    key = 'NSE'
    # Pre-integrated NSE result documents also use the BSE financial taxonomy.
    namespace_pattern = (r'(?:https?://www\.sebi\.gov\.in|http://www\.bseindia\.com)'
                         r'/xbrl/\d{4}-\d{2}-\d{2}/in-capmkt'
                         r'|https?://www\.bseindia\.com/xbrl/fin/\d{4}-\d{2}-\d{2}/in-bse-fin')


class BSEProvider(IndianXBRLProvider):
    key = 'BSE'
    namespace_pattern = (r'(?:https?://www\.bseindia\.com/xbrl/fin/\d{4}-\d{2}-\d{2}/in-bse-fin'
                         r'|https?://www\.sebi\.gov\.in/xbrl/\d{4}-\d{2}-\d{2}/in-capmkt)')

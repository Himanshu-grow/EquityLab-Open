"""PDF presentation of the same calculated history used by the overview."""
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

import reportlab
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Flowable, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

FONT_DIR = Path(reportlab.__file__).parent / 'fonts'
pdfmetrics.registerFont(TTFont('EquitySans', str(FONT_DIR / 'Vera.ttf')))
pdfmetrics.registerFont(TTFont('EquitySansBold', str(FONT_DIR / 'VeraBd.ttf')))
GREEN = colors.HexColor('#245c46')
INK = colors.HexColor('#20352a')
MUTED = colors.HexColor('#5c7063')
LIGHT = colors.HexColor('#e8f1e8')
LINE = colors.HexColor('#d5e2d6')

EXTRA = [
    ('Operating profit', 'operating_profit', 'amount'), ('Total assets', 'total_assets', 'amount'),
    ('Cash and equivalents', 'cash_and_equivalents', 'amount'), ('Capital expenditure', 'capital_expenditure', 'amount'),
]
METRICS = [
    ('Revenue', 'revenue', 'amount'), ('Net profit', 'net_profit', 'amount'),
    ('Operating cash flow', 'operating_cash_flow', 'amount'),
    ('Total debt', 'total_debt', 'amount'), ('Shareholders equity', 'shareholders_equity', 'amount'),
    ('Lease liabilities', 'lease_liabilities', 'amount'),
    ('Borrowings', 'borrowings', 'amount'), ('Debt securities', 'debt_securities', 'amount'),
    ('Market capitalization', 'market_capitalization', 'amount'),
    ('Net profit margin', 'net_profit_margin', 'percent'), ('Revenue growth', 'revenue_growth', 'percent'),
    ('Profit growth', 'profit_growth', 'percent'), ('Debt / equity', 'debt_to_equity', 'multiple'),
    ('Return on equity', 'return_on_equity', 'percent'), ('P/E ratio', 'pe_ratio', 'multiple'),
]


def format_value(value, kind):
    if value is None:
        return 'N/A'
    if abs(value) >= 1e12:
        result = f'{value:.3g}'
    elif kind == 'percent':
        result = f'{value:,.1f}'
    else:
        result = f'{value:,.2f}'.rstrip('0').rstrip('.')
    return result + ('%' if kind == 'percent' else 'x' if kind == 'multiple' else '')


class Trend(Flowable):
    """A compact bar chart with a zero baseline and gaps for missing figures."""
    def __init__(self, history, key):
        super().__init__()
        self.history = history[-10:]
        self.key = key
        self.width = 480
        self.height = 125

    def draw(self):
        c = self.canv
        values = [row.get(self.key) for row in self.history if row.get(self.key) is not None]
        if not values:
            c.setFont('EquitySans', 9)
            c.setFillColor(MUTED)
            c.drawString(8, 60, 'No data available')
            return
        low, high = min(0, min(values)), max(0, max(values))
        if high == low:
            high = low + 1
        bottom, top, left, right = 25, 108, 65, 470
        y = lambda value: bottom + (value - low) / (high - low) * (top - bottom)
        c.setStrokeColor(LINE)
        c.line(left, bottom, right, bottom)
        c.line(left, top, right, top)
        c.setStrokeColor(MUTED)
        c.line(left, y(0), right, y(0))
        c.setFont('EquitySans', 8)
        c.setFillColor(MUTED)
        for value in (low, high):
            c.drawRightString(left - 6, y(value) - 3, format_value(value, 'amount'))
        step = (right - left) / len(self.history)
        for i, row in enumerate(self.history):
            x = left + step * (i + .5)
            value = row.get(self.key)
            if value is not None:
                c.setFillColor(GREEN)
                c.rect(x - step * .28, min(y(0), y(value)), step * .56, abs(y(value) - y(0)), fill=1, stroke=0)
            c.setFillColor(MUTED)
            c.drawCentredString(x, 10, str(row['financial_year']))


def build_research_pdf(company, history):
    stream = BytesIO()
    doc = SimpleDocTemplate(stream, pagesize=A4, rightMargin=50, leftMargin=50,
                            topMargin=55, bottomMargin=48, title='EquityLab research overview')
    styles = getSampleStyleSheet()
    title = ParagraphStyle('ResearchTitle', fontName='EquitySansBold', fontSize=22, leading=27,
                           textColor=INK, spaceAfter=10)
    heading = ParagraphStyle('ResearchHeading', fontName='EquitySansBold', fontSize=13, leading=17,
                             textColor=GREEN, spaceBefore=12, spaceAfter=7)
    body = ParagraphStyle('ResearchBody', fontName='EquitySans', fontSize=9, leading=14,
                          textColor=MUTED, spaceAfter=6)
    cell = ParagraphStyle('ResearchCell', fontName='EquitySans', fontSize=8, leading=11, textColor=INK)
    numeric = ParagraphStyle('ResearchNumber', parent=cell, alignment=TA_RIGHT)
    para = lambda value, style=cell: Paragraph(escape(str(value)), style)

    def table(rows, widths):
        result = Table(rows, colWidths=widths, repeatRows=1, hAlign='LEFT')
        result.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), LIGHT),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f6f9f5')]),
            ('LINEBELOW', (0, 0), (-1, 0), 1, LINE),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('TOPPADDING', (0, 0), (-1, -1), 6),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ]))
        return result

    story = [para(company['name'], title),
             para(f"{company['symbol']}  |  {company['sector']}", body)]
    if company.get('is_demo'):
        story.append(para('Fictional demonstration data', body))
    code = company.get('currency', 'INR')
    units = 'INR crore' if code == 'INR' else f'{code} millions'
    extras = [m for m in EXTRA if any(row.get(m[1]) is not None for row in history)]
    metrics = METRICS[:2] + extras + METRICS[2:]
    story.append(para(f'Research overview - amounts in {units}', body))
    if not history:
        story.append(para('No annual financial data available.', body))
    else:
        latest = history[-1]
        story.append(para(f"Latest annual results - FY {latest['financial_year']}", heading))
        rows = [[para('Metric'), para('Value', numeric)]]
        rows += [[para(label), para(format_value(latest.get(key), kind), numeric)]
                 for label, key, kind in metrics]
        story.append(table(rows, [290, 190]))
        story.append(Spacer(1, 8))
        # Keep the overview summary compact and place charts together on a fresh page.
        story.append(PageBreak())
        story.append(para('Financial trends', heading))
        story.append(para(f'Up to the latest 10 reported years. Amounts in {units}.', body))
        for label, key in [('Revenue', 'revenue'), ('Net profit', 'net_profit')]:
            story.append(para(label, heading))
            story.append(Trend(history, key))
        for start in range(0, len(history), 4):
            years = list(reversed(history))[start:start + 4]
            story.append(PageBreak())
            story.append(para('Annual history', heading))
            story.append(para(f'Amounts in {units}. N/A indicates missing or invalid inputs.', body))
            rows = [[para('Metric')] + [para(f"FY {r['financial_year']}", numeric) for r in years]]
            rows += [[para(label)] + [para(format_value(r.get(key), kind), numeric) for r in years]
                     for label, key, kind in metrics]
            story.append(table(rows, [150] + [330 / len(years)] * len(years)))
            for row in years:
                if row.get('source'):
                    src = row['source']
                    reference = src.get('filename') or f"Filed {src['filing_date']}"
                    story.append(para(f"FY {row['financial_year']} | {src['provider']} | {reference}", body))
                    if src['source_url']:
                        story.append(para(src['source_url'], body))

    generated = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')

    def footer(canvas, document):
        canvas.saveState()
        canvas.setStrokeColor(LINE)
        canvas.line(50, 34, A4[0] - 50, 34)
        canvas.setFont('EquitySans', 8)
        canvas.setFillColor(MUTED)
        canvas.drawString(50, 21, f'EquityLab | Generated {generated}')
        canvas.drawRightString(A4[0] - 50, 21, f'Page {document.page}')
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return stream.getvalue()

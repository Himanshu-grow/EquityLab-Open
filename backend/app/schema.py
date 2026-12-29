"""Initial schema shared with the baseline migration. Add migrations for future changes."""
from sqlalchemy import (BigInteger, Column, Date, Float, ForeignKey, Integer,
                        MetaData, String, Table, Text, UniqueConstraint)

metadata = MetaData()
companies = Table('companies', metadata,
    Column('id', Integer, primary_key=True),
    Column('name', String(120), nullable=False),
    Column('symbol', String(24), nullable=False, unique=True),
    Column('sector', String(80), nullable=False),
    Column('currency', String(3), nullable=False, server_default='INR'),
    Column('exchange', String(16), nullable=False, server_default='IN'),
    Column('sec_cik', String(10)),
    Column('is_demo', Integer, nullable=False, server_default='0'))
financials = Table('financials', metadata,
    Column('company_id', Integer, ForeignKey('companies.id', ondelete='CASCADE'), primary_key=True),
    Column('financial_year', Integer, primary_key=True),
    *(Column(name, Float(53)) for name in ('revenue', 'net_profit', 'total_debt',
      'shareholders_equity', 'operating_cash_flow', 'market_capitalization', 'lease_liabilities',
      'borrowings', 'debt_securities', 'operating_profit', 'total_assets',
      'cash_and_equivalents', 'capital_expenditure')))

statement_previews = Table('statement_previews', metadata,
    Column('token', String(64), primary_key=True),
    Column('company_id', Integer, ForeignKey('companies.id', ondelete='CASCADE')),
    Column('expires_at', Integer, nullable=False),
    Column('payload', Text, nullable=False))

filing_imports = Table('filing_imports', metadata,
    Column('id', Integer, primary_key=True),
    Column('company_id', Integer, ForeignKey('companies.id'), nullable=False),
    Column('financial_year', Integer, nullable=False),
    Column('provider', String(20), nullable=False),
    Column('source_url', Text, nullable=False),
    Column('filing_date', String(10), nullable=False),
    Column('period_start', String(10), nullable=False),
    Column('period_end', String(10), nullable=False),
    Column('retrieved_at', String(40), nullable=False),
    Column('sha256', String(64), nullable=False),
    Column('entity_identifier', String(160), nullable=False),
    Column('snapshot', Text, nullable=False),
    Column('replaces_id', Integer))
filing_sources = Table('filing_sources', metadata,
    Column('company_id', Integer, ForeignKey('companies.id'), primary_key=True),
    Column('financial_year', Integer, primary_key=True),
    Column('import_id', Integer, ForeignKey('filing_imports.id'), nullable=False))
filing_previews = Table('filing_previews', metadata,
    Column('token', String(64), primary_key=True),
    Column('company_id', Integer, ForeignKey('companies.id'), nullable=False),
    Column('expires_at', Integer, nullable=False),
    Column('payload', Text, nullable=False),
    Column('previous_hash', String(64), nullable=False))
settings_table = Table('settings', metadata,
    Column('key', String(80), primary_key=True), Column('value', String(255), nullable=False))
issuer_links = Table('issuer_links', metadata,
    Column('company_id', Integer, ForeignKey('companies.id', ondelete='CASCADE'), primary_key=True),
    Column('isin', String(12), nullable=False, unique=True),
    Column('bse', String(6), nullable=False),
    Column('checked_at', String(40), nullable=False),
    Column('results', Text, nullable=False))
sessions = Table('sessions', metadata,
    Column('token_hash', String(64), primary_key=True),
    Column('credential_hash', String(64), nullable=False),
    Column('expires_at', Integer, nullable=False))
login_attempts = Table('login_attempts', metadata,
    Column('id', Integer, primary_key=True),
    Column('attempted_at', Integer, nullable=False, index=True))


def market_identity(primary=False):
    return (
        Column('company_id', Integer, ForeignKey('companies.id', ondelete='CASCADE'),
               nullable=False, primary_key=primary),
        *(Column(key, String(30), nullable=False, primary_key=primary)
          for key in ('provider', 'exchange', 'instrument', 'interval')))


market_syncs = Table('market_syncs', metadata,
    Column('id', Integer, primary_key=True),
    *market_identity(),
    Column('symbol', String(60), nullable=False),
    Column('trading_symbol', String(60), nullable=False),
    Column('isin', String(12), nullable=False),
    Column('requested_from', Date, nullable=False),
    Column('requested_to', Date, nullable=False),
    Column('retrieved_at', String(40), nullable=False),
    *(Column(key, Integer, nullable=False) for key in ('inserted', 'updated', 'skipped', 'unavailable')))

market_prices = Table('market_prices', metadata,
    *market_identity(primary=True),
    Column('timestamp', BigInteger, primary_key=True),
    Column('day', Date, nullable=False),
    *(Column(key, Float(53), nullable=False) for key in ('open', 'high', 'low', 'close')),
    Column('volume', BigInteger, nullable=False),
    Column('sync_id', Integer, ForeignKey('market_syncs.id'), nullable=False),
    UniqueConstraint('company_id', 'provider', 'exchange', 'instrument', 'interval', 'day'))

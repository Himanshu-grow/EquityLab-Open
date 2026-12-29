"""Add reporting identity and nullable financial fields without converting old amounts."""
from alembic import op
import sqlalchemy as sa

from app.schema import statement_previews

revision = '0005'
down_revision = '0004'


def upgrade():
    bind = op.get_bind()
    existing = {c['name'] for c in sa.inspect(bind).get_columns('companies')}
    for column in (sa.Column('currency', sa.String(3), nullable=False, server_default='INR'),
                   sa.Column('exchange', sa.String(16), nullable=False, server_default='IN'),
                   sa.Column('sec_cik', sa.String(10))):
        if column.name not in existing:
            op.add_column('companies', column)
    fields = {c['name'] for c in sa.inspect(bind).get_columns('financials')}
    for key in ('operating_profit', 'total_assets', 'cash_and_equivalents', 'capital_expenditure'):
        if key not in fields:
            op.add_column('financials', sa.Column(key, sa.Float(53), nullable=True))
    statement_previews.create(bind, checkfirst=True)


def downgrade():
    raise RuntimeError('Restore a verified backup for a data rollback.')

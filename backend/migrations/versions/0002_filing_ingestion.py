"""Add filing provenance, review previews and separate lease liabilities."""
from alembic import op
import sqlalchemy as sa

from app import schema

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    # The baseline uses shared metadata for fresh installations.
    columns = {c['name'] for c in sa.inspect(bind).get_columns('financials')}
    for name in ('lease_liabilities', 'borrowings', 'debt_securities'):
        if name not in columns:
            op.add_column('financials', sa.Column(name, sa.Float(53), nullable=True))
    for table in (schema.filing_imports, schema.filing_sources, schema.filing_previews):
        table.create(bind, checkfirst=True)


def downgrade():
    raise RuntimeError('Destructive downgrade is disabled. Restore a verified backup instead.')

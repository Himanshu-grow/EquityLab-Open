"""Separate provider sync records and daily prices from annual financials."""
from alembic import op

from app import schema

revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade():
    for table in (schema.market_syncs, schema.market_prices):
        table.create(op.get_bind(), checkfirst=True)


def downgrade():
    raise RuntimeError('Destructive downgrade is disabled. Restore a verified backup instead.')

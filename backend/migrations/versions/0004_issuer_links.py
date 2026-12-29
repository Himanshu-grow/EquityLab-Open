"""Persistent listing identity and last annual discovery results."""
from alembic import op
from app.schema import issuer_links

revision = '0004'
down_revision = '0003'


def upgrade():
    issuer_links.create(op.get_bind(), checkfirst=True)


def downgrade():
    raise RuntimeError('Destructive downgrade is disabled. Restore a verified backup instead.')

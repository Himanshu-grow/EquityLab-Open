"""Baseline schema, including compatibility with the original SQLite database."""
from alembic import op

from app.schema import metadata

revision = '0001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    metadata.create_all(op.get_bind(), checkfirst=True)


def downgrade():
    raise RuntimeError('Destructive downgrade is disabled. Restore a verified backup instead.')

"""merge heads comment likes and events

Revision ID: d1f0b3c1a6c9
Revises: 308c9135b621, c4b19a2d8d21
Create Date: 2026-03-27 23:58:00.000000

"""

# This is a merge revision. It doesn't change schema.

from alembic import op


# revision identifiers, used by Alembic.
revision = 'd1f0b3c1a6c9'
down_revision = ('308c9135b621', 'c4b19a2d8d21')
branch_labels = None
depends_on = None


def upgrade():
    pass


def downgrade():
    pass


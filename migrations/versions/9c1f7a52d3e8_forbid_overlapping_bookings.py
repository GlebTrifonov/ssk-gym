"""forbid overlapping bookings

Revision ID: 9c1f7a52d3e8
Revises: 4a3c0493f8b0
Create Date: 2026-12-28 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "9c1f7a52d3e8"
down_revision: str | Sequence[str] | None = "4a3c0493f8b0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    # Existing bookings get their zone first, only then NOT NULL is possible.
    op.add_column("bookings", sa.Column("zone_id", sa.Integer(), nullable=True))
    op.execute(
        "UPDATE bookings SET zone_id = services.zone_id "
        "FROM services WHERE services.id = bookings.service_id"
    )
    op.alter_column("bookings", "zone_id", nullable=False)
    op.create_foreign_key(None, "bookings", "zones", ["zone_id"], ["id"])

    # GiST indexes ranges; btree_gist adds "=" for ordinary numbers to it.
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
    # Plain SQL: Alembic neither autogenerates nor supports this kind of constraint
    # with an expression like tstzrange().
    op.execute(
        "ALTER TABLE bookings ADD CONSTRAINT bookings_no_overlap "
        "EXCLUDE USING gist (zone_id WITH =, tstzrange(starts_at, ends_at) WITH &&) "
        "WHERE (group_class_id IS NULL AND status <> 'cancelled')"
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint("bookings_no_overlap", "bookings")
    op.drop_column("bookings", "zone_id")
    op.execute("DROP EXTENSION IF EXISTS btree_gist")

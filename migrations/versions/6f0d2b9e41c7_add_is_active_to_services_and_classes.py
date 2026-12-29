"""add is_active to services and group classes

Revision ID: 6f0d2b9e41c7
Revises: 43da04046ee1
Create Date: 2026-12-29 12:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "6f0d2b9e41c7"
down_revision: str | Sequence[str] | None = "43da04046ee1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_UNIQUE = "group_classes_zone_id_weekday_starts_at_key"


def upgrade() -> None:
    """Upgrade schema."""
    for table in ("services", "group_classes"):
        # The default fills existing rows, then the application sets the value.
        op.add_column(
            table,
            sa.Column(
                "is_active", sa.Boolean(), nullable=False, server_default=sa.true()
            ),
        )
        op.alter_column(table, "is_active", server_default=None)

    op.drop_constraint(OLD_UNIQUE, "group_classes", type_="unique")
    op.create_index(
        "group_classes_active_start",
        "group_classes",
        ["zone_id", "weekday", "starts_at"],
        unique=True,
        postgresql_where=sa.text("is_active"),
    )


def downgrade() -> None:
    """Downgrade schema.

    Removed services and classes become visible again. Fails if a removed class
    has the same time as another one: such rows need a decision by hand.
    """
    op.drop_index("group_classes_active_start", table_name="group_classes")
    op.create_unique_constraint(
        OLD_UNIQUE, "group_classes", ["zone_id", "weekday", "starts_at"]
    )
    op.drop_column("group_classes", "is_active")
    op.drop_column("services", "is_active")

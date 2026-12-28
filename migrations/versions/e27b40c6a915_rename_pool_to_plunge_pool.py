"""rename pool to plunge pool

Revision ID: e27b40c6a915
Revises: 9c1f7a52d3e8
Create Date: 2026-12-28 13:00:00.000000

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e27b40c6a915"
down_revision: str | Sequence[str] | None = "9c1f7a52d3e8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute(
        "UPDATE zones SET name_ru = 'Купель', name_en = 'Plunge pool' "
        "WHERE slug = 'pool'"
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.execute(
        "UPDATE zones SET name_ru = 'Бассейн', name_en = 'Swimming pool' "
        "WHERE slug = 'pool'"
    )

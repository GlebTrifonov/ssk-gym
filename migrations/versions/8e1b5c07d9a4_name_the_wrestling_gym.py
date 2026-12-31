"""name the wrestling gym

Revision ID: 8e1b5c07d9a4
Revises: c2a85d7f1e36
Create Date: 2026-12-31 12:00:00

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "8e1b5c07d9a4"
down_revision: str | Sequence[str] | None = "c2a85d7f1e36"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "UPDATE zones SET name_ru = 'Зал борьбы «Исток»', "
        "name_en = 'Istok Wrestling Gym' WHERE slug = 'wrestling'"
    )


def downgrade() -> None:
    op.execute(
        "UPDATE zones SET name_ru = 'Зал борьбы', "
        "name_en = 'Wrestling gym' WHERE slug = 'wrestling'"
    )

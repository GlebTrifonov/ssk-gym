"""add initial zones

Revision ID: b31e0c334265
Revises: d54870118195
Create Date: 2026-12-24 14:05:40.438539

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b31e0c334265"
down_revision: str | Sequence[str] | None = "d54870118195"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


zones = sa.table(
    "zones",
    sa.column("slug", sa.String),
    sa.column("name_ru", sa.String),
    sa.column("name_en", sa.String),
    sa.column("is_active", sa.Boolean),
)

ZONES = [
    {
        "slug": "wrestling",
        "name_ru": "Зал борьбы",
        "name_en": "Wrestling gym",
        "is_active": True,
    },
    {
        "slug": "pool",
        "name_ru": "Бассейн",
        "name_en": "Swimming pool",
        "is_active": True,
    },
    {"slug": "sauna", "name_ru": "Сауна", "name_en": "Sauna", "is_active": True},
    {"slug": "cafe", "name_ru": "Кафе", "name_en": "Cafe", "is_active": False},
]


def upgrade() -> None:
    op.bulk_insert(zones, ZONES)


def downgrade() -> None:
    slugs = [zone["slug"] for zone in ZONES]
    op.execute(zones.delete().where(zones.c.slug.in_(slugs)))

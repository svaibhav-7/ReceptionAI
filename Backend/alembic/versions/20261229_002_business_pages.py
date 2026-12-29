"""add business slugs and public logo URLs

Revision ID: 20261229_002
Revises: 20261229_001
Create Date: 2026-12-29
"""

import re

from alembic import op
import sqlalchemy as sa


revision = "20261229_002"
down_revision = "20261229_001"
branch_labels = None
depends_on = None


def _slug_for(name: str, business_id: int) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-") or "business"
    return f"{base[:145].rstrip('-')}-{business_id}"


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {column["name"] for column in inspector.get_columns("businesses")}
    if "slug" not in columns:
        op.add_column(
            "businesses",
            sa.Column("slug", sa.String(length=160), nullable=True),
        )
    if "logo_url" not in columns:
        op.add_column(
            "businesses",
            sa.Column("logo_url", sa.String(length=2048), nullable=True),
        )

    businesses = sa.table(
        "businesses",
        sa.column("id", sa.Integer),
        sa.column("name", sa.String),
        sa.column("slug", sa.String),
    )
    rows = bind.execute(
        sa.select(businesses.c.id, businesses.c.name).where(
            businesses.c.slug.is_(None)
        )
    ).all()
    for business_id, name in rows:
        bind.execute(
            businesses.update()
            .where(businesses.c.id == business_id)
            .values(slug=_slug_for(name, business_id))
        )

    index_names = {index["name"] for index in inspector.get_indexes("businesses")}
    if "uq_businesses_slug" not in index_names:
        op.create_index(
            "uq_businesses_slug",
            "businesses",
            ["slug"],
            unique=True,
        )

    if bind.dialect.name == "postgresql":
        op.alter_column("businesses", "slug", nullable=False)


def downgrade() -> None:
    bind = op.get_bind()
    index_names = {index["name"] for index in sa.inspect(bind).get_indexes("businesses")}
    if "uq_businesses_slug" in index_names:
        op.drop_index("uq_businesses_slug", table_name="businesses")
    columns = {column["name"] for column in sa.inspect(bind).get_columns("businesses")}
    if "logo_url" in columns:
        op.drop_column("businesses", "logo_url")
    if "slug" in columns:
        op.drop_column("businesses", "slug")

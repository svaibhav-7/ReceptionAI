"""add website and hosted customer page settings

Revision ID: 20261229_003
Revises: 20261229_002
Create Date: 2026-12-29
"""

from alembic import op
import sqlalchemy as sa


revision = "20261229_003"
down_revision = "20261229_002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {column["name"] for column in inspector.get_columns("businesses")}

    if "has_website" not in columns:
        op.add_column(
            "businesses",
            sa.Column("has_website", sa.Boolean(), nullable=False, server_default=sa.false()),
        )
    if "website_url" not in columns:
        op.add_column(
            "businesses",
            sa.Column("website_url", sa.String(length=2048), nullable=True),
        )
    if "customer_page_enabled" not in columns:
        op.add_column(
            "businesses",
            sa.Column(
                "customer_page_enabled",
                sa.Boolean(),
                nullable=False,
                server_default=sa.true(),
            ),
        )

    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE businesses ALTER COLUMN has_website DROP DEFAULT")
        op.execute(
            "ALTER TABLE businesses ALTER COLUMN customer_page_enabled DROP DEFAULT"
        )


def downgrade() -> None:
    bind = op.get_bind()
    columns = {column["name"] for column in sa.inspect(bind).get_columns("businesses")}
    for column in ("customer_page_enabled", "website_url", "has_website"):
        if column in columns:
            op.drop_column("businesses", column)

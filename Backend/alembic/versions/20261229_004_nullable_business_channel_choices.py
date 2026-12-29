"""make website and hosted page choices explicit

Revision ID: 20261229_004
Revises: 20261229_003
Create Date: 2026-12-29
"""

from alembic import op
import sqlalchemy as sa


revision = "20261229_004"
down_revision = "20261229_003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("businesses") as batch_op:
        batch_op.alter_column(
            "has_website",
            existing_type=sa.Boolean(),
            nullable=True,
            server_default=None,
        )
        batch_op.alter_column(
            "customer_page_enabled",
            existing_type=sa.Boolean(),
            nullable=True,
            server_default=None,
        )


def downgrade() -> None:
    op.execute("UPDATE businesses SET has_website = FALSE WHERE has_website IS NULL")
    op.execute(
        "UPDATE businesses SET customer_page_enabled = TRUE "
        "WHERE customer_page_enabled IS NULL"
    )
    with op.batch_alter_table("businesses") as batch_op:
        batch_op.alter_column(
            "has_website",
            existing_type=sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        )
        batch_op.alter_column(
            "customer_page_enabled",
            existing_type=sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        )

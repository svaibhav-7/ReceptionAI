"""add payment_transactions table for subscription checkout

Revision ID: 20261229_008
Revises: 20261229_007
Create Date: 2026-12-29
"""

from alembic import op
import sqlalchemy as sa


revision = "20261229_008"
down_revision = "20261229_007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if "payment_transactions" not in sa.inspect(bind).get_table_names():
        op.create_table(
            "payment_transactions",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "business_id",
                sa.Integer(),
                sa.ForeignKey("businesses.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("plan", sa.String(length=32), nullable=False),
            sa.Column("interval", sa.String(length=16), nullable=False),
            sa.Column("amount_inr", sa.Integer(), nullable=False),
            sa.Column("currency", sa.String(length=8), nullable=False, server_default="INR"),
            sa.Column("gateway", sa.String(length=24), nullable=False, server_default="sandbox"),
            sa.Column("order_id", sa.String(length=128), nullable=False, unique=True),
            sa.Column("payment_id", sa.String(length=128), nullable=True),
            sa.Column("signature", sa.String(length=256), nullable=True),
            sa.Column("status", sa.String(length=24), nullable=False, server_default="pending"),
            sa.Column("failure_reason", sa.String(length=255), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
            sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index(
            "ix_payment_transactions_business_created",
            "payment_transactions",
            ["business_id", "created_at"],
        )


def downgrade() -> None:
    bind = op.get_bind()
    if "payment_transactions" in sa.inspect(bind).get_table_names():
        op.drop_index(
            "ix_payment_transactions_business_created",
            table_name="payment_transactions",
        )
        op.drop_table("payment_transactions")

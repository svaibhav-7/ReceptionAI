"""add business-specific assistant configuration

Revision ID: 20261229_006
Revises: 20261229_005
Create Date: 2026-12-29
"""

from alembic import op
import sqlalchemy as sa


revision = "20261229_006"
down_revision = "20261229_005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    existing = {
        column["name"] for column in sa.inspect(bind).get_columns("businesses")
    }
    columns = (
        (
            "assistant_name",
            sa.Column("assistant_name", sa.String(length=80), nullable=True),
        ),
        (
            "assistant_tone",
            sa.Column(
                "assistant_tone",
                sa.String(length=24),
                nullable=False,
                server_default="professional",
            ),
        ),
        (
            "supported_languages",
            sa.Column("supported_languages", sa.JSON(), nullable=True),
        ),
        (
            "escalation_rules",
            sa.Column("escalation_rules", sa.Text(), nullable=True),
        ),
        (
            "website_chat_enabled",
            sa.Column(
                "website_chat_enabled",
                sa.Boolean(),
                nullable=False,
                server_default=sa.true(),
            ),
        ),
        (
            "whatsapp_enabled",
            sa.Column(
                "whatsapp_enabled",
                sa.Boolean(),
                nullable=False,
                server_default=sa.true(),
            ),
        ),
    )
    missing_columns = [
        column for name, column in columns if name not in existing
    ]
    if missing_columns:
        with op.batch_alter_table("businesses") as batch_op:
            for column in missing_columns:
                batch_op.add_column(column)


def downgrade() -> None:
    with op.batch_alter_table("businesses") as batch_op:
        batch_op.drop_column("whatsapp_enabled")
        batch_op.drop_column("website_chat_enabled")
        batch_op.drop_column("escalation_rules")
        batch_op.drop_column("supported_languages")
        batch_op.drop_column("assistant_tone")
        batch_op.drop_column("assistant_name")

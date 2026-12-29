"""add CRM inbox columns to conversations

Revision ID: 20261229_007
Revises: 20261229_006
Create Date: 2026-12-29
"""

from alembic import op
import sqlalchemy as sa


revision = "20261229_007"
down_revision = "20261229_006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    existing = {
        column["name"] for column in sa.inspect(bind).get_columns("conversations")
    }
    columns = (
        (
            "is_archived",
            sa.Column(
                "is_archived",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            ),
        ),
        ("archived_at", sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True)),
        ("deleted_at", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True)),
        ("retention_until", sa.Column("retention_until", sa.DateTime(timezone=True), nullable=True)),
        ("summary", sa.Column("summary", sa.Text(), nullable=True)),
        ("summary_updated_at", sa.Column("summary_updated_at", sa.DateTime(timezone=True), nullable=True)),
        ("last_read_message_id", sa.Column("last_read_message_id", sa.Integer(), nullable=True)),
    )
    for name, column in columns:
        if name not in existing:
            op.add_column("conversations", column)


def downgrade() -> None:
    bind = op.get_bind()
    existing = {
        column["name"] for column in sa.inspect(bind).get_columns("conversations")
    }
    for name in (
        "last_read_message_id",
        "summary_updated_at",
        "summary",
        "retention_until",
        "deleted_at",
        "archived_at",
        "is_archived",
    ):
        if name in existing:
            op.drop_column("conversations", name)

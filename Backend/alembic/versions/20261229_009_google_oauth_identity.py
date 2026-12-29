"""link owner accounts to Google identities

Revision ID: 20261229_009
Revises: 20261229_008
Create Date: 2026-12-29
"""

from alembic import op
import sqlalchemy as sa


revision = "20261229_009"
down_revision = "20261229_008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if "users" not in sa.inspect(bind).get_table_names():
        return

    columns = {column["name"] for column in sa.inspect(bind).get_columns("users")}
    if "google_sub" not in columns:
        op.add_column("users", sa.Column("google_sub", sa.String(length=255)))

    indexes = {index["name"] for index in sa.inspect(bind).get_indexes("users")}
    if "uq_users_google_sub" not in indexes:
        op.create_index(
            "uq_users_google_sub",
            "users",
            ["google_sub"],
            unique=True,
        )


def downgrade() -> None:
    bind = op.get_bind()
    if "users" not in sa.inspect(bind).get_table_names():
        return

    indexes = {index["name"] for index in sa.inspect(bind).get_indexes("users")}
    if "uq_users_google_sub" in indexes:
        op.drop_index("uq_users_google_sub", table_name="users")

    columns = {column["name"] for column in sa.inspect(bind).get_columns("users")}
    if "google_sub" in columns:
        op.drop_column("users", "google_sub")

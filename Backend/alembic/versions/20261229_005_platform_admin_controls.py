"""add platform admins and business control fields

Revision ID: 20261229_005
Revises: 20261229_004
Create Date: 2026-12-29
"""

from alembic import op
import sqlalchemy as sa


revision = "20261229_005"
down_revision = "20261229_004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "platform_admins" not in inspector.get_table_names():
        op.create_table(
            "platform_admins",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("email", sa.String(length=320), nullable=False),
            sa.Column("password_hash", sa.String(length=255), nullable=False),
            sa.Column("full_name", sa.String(length=255), nullable=False),
            sa.Column(
                "is_super_admin",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            ),
            sa.Column(
                "is_active",
                sa.Boolean(),
                nullable=False,
                server_default=sa.true(),
            ),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
        )
    index_names = {
        index["name"] for index in sa.inspect(bind).get_indexes("platform_admins")
    }
    if "ix_platform_admins_email" not in index_names:
        op.create_index(
            "ix_platform_admins_email",
            "platform_admins",
            ["email"],
            unique=True,
        )

    business_columns = {
        column["name"] for column in sa.inspect(bind).get_columns("businesses")
    }
    columns_to_add = (
        (
            "account_status",
            sa.Column(
                "account_status",
                sa.String(length=24),
                nullable=False,
                server_default="active",
            ),
        ),
        (
            "subscription_plan",
            sa.Column("subscription_plan", sa.String(length=64), nullable=True),
        ),
        (
            "subscription_interval",
            sa.Column("subscription_interval", sa.String(length=16), nullable=True),
        ),
        (
            "subscription_status",
            sa.Column(
                "subscription_status",
                sa.String(length=24),
                nullable=False,
                server_default="trial",
            ),
        ),
        (
            "subscription_expires_at",
            sa.Column(
                "subscription_expires_at",
                sa.DateTime(timezone=True),
                nullable=True,
            ),
        ),
    )
    missing_columns = [
        column for name, column in columns_to_add if name not in business_columns
    ]
    if missing_columns:
        with op.batch_alter_table("businesses") as batch_op:
            for column in missing_columns:
                batch_op.add_column(column)


def downgrade() -> None:
    with op.batch_alter_table("businesses") as batch_op:
        batch_op.drop_column("subscription_expires_at")
        batch_op.drop_column("subscription_status")
        batch_op.drop_column("subscription_interval")
        batch_op.drop_column("subscription_plan")
        batch_op.drop_column("account_status")
    op.drop_index("ix_platform_admins_email", table_name="platform_admins")
    op.drop_table("platform_admins")

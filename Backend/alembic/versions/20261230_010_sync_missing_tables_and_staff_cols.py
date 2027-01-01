"""sync staff, add-ons, websites, and billing tables and columns

Revision ID: 20261230_010
Revises: 20261229_009
Create Date: 2026-12-30
"""

from alembic import op
import sqlalchemy as sa

from app.database import models as _models
from app.database.connection import Base


revision = "20261230_010"
down_revision = "20261229_009"
branch_labels = None
depends_on = None

NEW_TABLES = (
    "subscription_plans",
    "subscriptions",
    "invoices",
    "payment_refunds",
    "add_ons",
    "business_add_ons",
    "add_on_orders",
    "feature_entitlements",
    "staff",
    "staff_availability",
    "websites",
    "website_pages",
    "domains",
    "customer_contacts",
    "appointment_events",
    "audit_logs",
    "admin_actions",
)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    tables_to_create = [
        Base.metadata.tables[name]
        for name in NEW_TABLES
        if name in Base.metadata.tables and name not in existing_tables
    ]
    if tables_to_create:
        Base.metadata.create_all(bind=bind, tables=tables_to_create, checkfirst=True)

    appointment_cols = {c["name"] for c in inspector.get_columns("appointments")}
    if "staff_id" not in appointment_cols:
        op.add_column("appointments", sa.Column("staff_id", sa.Integer(), nullable=True))
        if bind.dialect.name == "postgresql":
            op.create_foreign_key(
                "fk_appointments_staff_id",
                "appointments",
                "staff",
                ["staff_id"],
                ["id"],
                ondelete="SET NULL",
            )

    conversation_cols = {c["name"] for c in inspector.get_columns("conversations")}
    if "assigned_staff_id" not in conversation_cols:
        op.add_column(
            "conversations",
            sa.Column("assigned_staff_id", sa.Integer(), nullable=True),
        )
        if bind.dialect.name == "postgresql":
            op.create_foreign_key(
                "fk_conversations_assigned_staff_id",
                "conversations",
                "staff",
                ["assigned_staff_id"],
                ["id"],
                ondelete="SET NULL",
            )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    conversation_cols = {c["name"] for c in inspector.get_columns("conversations")}
    if "assigned_staff_id" in conversation_cols:
        op.drop_column("conversations", "assigned_staff_id")

    appointment_cols = {c["name"] for c in inspector.get_columns("appointments")}
    if "staff_id" in appointment_cols:
        op.drop_column("appointments", "staff_id")

    existing_tables = set(inspector.get_table_names())
    for name in reversed(NEW_TABLES):
        if name in existing_tables:
            op.drop_table(name)

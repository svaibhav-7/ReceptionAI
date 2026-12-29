"""initial production schema

Revision ID: 20261229_001
Revises:
Create Date: 2026-12-29
"""

from alembic import op
import sqlalchemy as sa


revision = "20261229_001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
    from app.database.connection import Base
    import app.database.models as _models

    Base.metadata.create_all(bind=bind)

    if bind.dialect.name == "postgresql":
        op.execute(
            "ALTER TABLE whatsapp_outbound_messages "
            "ADD COLUMN IF NOT EXISTS message_type VARCHAR(16) NOT NULL DEFAULT 'text'"
        )
        op.execute(
            "ALTER TABLE whatsapp_outbound_messages "
            "ADD COLUMN IF NOT EXISTS template_name VARCHAR(255)"
        )
        op.execute(
            "ALTER TABLE whatsapp_outbound_messages "
            "ADD COLUMN IF NOT EXISTS template_language VARCHAR(16)"
        )
        op.execute(
            "ALTER TABLE whatsapp_outbound_messages "
            "ADD COLUMN IF NOT EXISTS template_parameters JSONB"
        )


def downgrade() -> None:
    pass

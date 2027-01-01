from sqlalchemy import inspect, text

from app.database import models as _models
from app.database.connection import Base, engine


def initialize_database() -> None:
    inspector = inspect(engine)
    required_existing_columns = {
        "businesses": {
            "slug",
            "logo_url",
            "has_website",
            "website_url",
            "customer_page_enabled",
            "address",
            "timezone",
            "opening_hours",
            "appointment_policy",
            "whatsapp_phone_number_id",
            "whatsapp_access_token_encrypted",
        },
        "appointments": {"end_time", "manage_token_hash", "staff_id"},
        "conversations": {
            "public_token_hash",
            "channel",
            "external_contact_id",
            "is_archived",
            "archived_at",
            "deleted_at",
            "retention_until",
            "summary",
            "summary_updated_at",
            "last_read_message_id",
            "assigned_staff_id",
        },
        "messages": {"external_message_id"},
    }
    for table_name, required_columns in required_existing_columns.items():
        if inspector.has_table(table_name):
            existing_columns = {
                column["name"] for column in inspector.get_columns(table_name)
            }
            missing_columns = required_columns - existing_columns
            if missing_columns:
                missing = ", ".join(sorted(missing_columns))
                raise RuntimeError(
                    f"Existing '{table_name}' table is missing {missing}. "
                    "create_all cannot alter existing tables; apply a database "
                    "migration before initialization."
                )

    if engine.dialect.name == "postgresql":
        with engine.begin() as connection:
            connection.execute(text("CREATE EXTENSION IF NOT EXISTS btree_gist"))
    Base.metadata.create_all(bind=engine)


if __name__ == "__main__":
    initialize_database()

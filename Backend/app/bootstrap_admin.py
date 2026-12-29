import argparse
from getpass import getpass

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import select

from app.core.security import hash_password
from app.database.connection import SessionLocal
from app.database.models import PlatformAdmin


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Create the first ReceptionAI platform super administrator."
    )
    parser.add_argument("--email", required=True, help="Administrator email address.")
    parser.add_argument("--name", required=True, help="Administrator display name.")
    args = parser.parse_args()

    try:
        email = str(TypeAdapter(EmailStr).validate_python(args.email)).strip().casefold()
    except ValidationError as error:
        parser.error(f"Invalid email address: {error}")
    full_name = args.name.strip()
    if not full_name:
        parser.error("Administrator name must not be blank.")

    password = getpass("New administrator password (12+ characters): ")
    confirmation = getpass("Confirm password: ")
    if password != confirmation:
        parser.error("Passwords do not match.")
    if len(password) < 12:
        parser.error("Password must contain at least 12 characters.")
    if len(password.encode("utf-8")) > 72:
        parser.error("Password must be no more than 72 UTF-8 bytes.")

    with SessionLocal() as db:
        if db.scalar(select(PlatformAdmin.id).limit(1)) is not None:
            parser.error(
                "A platform administrator already exists. "
                "Use the dashboard to add additional admins."
            )
        db.add(
            PlatformAdmin(
                email=email,
                full_name=full_name,
                password_hash=hash_password(password),
                is_super_admin=True,
                is_active=True,
            )
        )
        db.commit()
    print(f"Platform super administrator created for {email}.")


if __name__ == "__main__":
    main()

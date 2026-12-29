from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.security import hash_password
from app.database.connection import Base, get_db
from app.database.models import Business, PlatformAdmin
from app.main import app
from app.routers.platform_admin import _platform_admin_token


def _make_test_client():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app), TestingSession


def test_platform_db_control_crud_export_and_readonly_sql():
    client, TestingSession = _make_test_client()
    try:
        with TestingSession() as db:
            super_admin = PlatformAdmin(
                email="super@receptionai.test",
                full_name="Super Admin",
                password_hash=hash_password("StrongPass123!"),
                is_super_admin=True,
                is_active=True,
            )
            regular_admin = PlatformAdmin(
                email="regular@receptionai.test",
                full_name="Regular Admin",
                password_hash=hash_password("StrongPass123!"),
                is_super_admin=False,
                is_active=True,
            )
            biz = Business(name="Alpha Clinic", slug="alpha-clinic", timezone="UTC")
            db.add_all([super_admin, regular_admin, biz])
            db.commit()
            super_headers = {"Authorization": f"Bearer {_platform_admin_token(super_admin.id)}"}
            regular_headers = {"Authorization": f"Bearer {_platform_admin_token(regular_admin.id)}"}
            super_id = super_admin.id

        # Non-super admin is forbidden
        forbidden = client.get("/platform-admin/db/tables", headers=regular_headers)
        assert forbidden.status_code == 403

        # List tables
        tables = client.get("/platform-admin/db/tables", headers=super_headers)
        assert tables.status_code == 200
        table_names = {t["name"] for t in tables.json()}
        assert "businesses" in table_names
        assert "platform_admins" in table_names

        # Sensitive columns are redacted
        admin_rows = client.get("/platform-admin/db/tables/platform_admins", headers=super_headers)
        assert admin_rows.status_code == 200
        assert admin_rows.json()["rows"][0]["password_hash"] == "••••••••"

        # Insert, update, export, and delete row on businesses
        created = client.post(
            "/platform-admin/db/tables/businesses/rows",
            json={"values": {"name": "Beta Clinic", "slug": "beta-clinic", "timezone": "UTC"}},
            headers=super_headers,
        )
        assert created.status_code == 201
        beta_id = created.json()["id"]

        updated = client.patch(
            f"/platform-admin/db/tables/businesses/rows/{beta_id}",
            json={"values": {"name": "Beta Clinic Updated"}},
            headers=super_headers,
        )
        assert updated.status_code == 200
        assert updated.json()["name"] == "Beta Clinic Updated"

        exported = client.get("/platform-admin/db/tables/businesses/export?format=json", headers=super_headers)
        assert exported.status_code == 200
        assert "Beta Clinic Updated" in exported.text

        # Cannot delete own active admin row
        self_del = client.delete(f"/platform-admin/db/tables/platform_admins/rows/{super_id}", headers=super_headers)
        assert self_del.status_code == 409

        deleted = client.delete(f"/platform-admin/db/tables/businesses/rows/{beta_id}", headers=super_headers)
        assert deleted.status_code == 204

        # Read-only SQL inspector allows SELECT and blocks mutating SQL
        ok_sql = client.post(
            "/platform-admin/db/query",
            json={"sql": "SELECT id, name FROM businesses ORDER BY id ASC"},
            headers=super_headers,
        )
        assert ok_sql.status_code == 200
        assert ok_sql.json()["row_count"] == 1

        bad_sql = client.post(
            "/platform-admin/db/query",
            json={"sql": "DELETE FROM businesses"},
            headers=super_headers,
        )
        assert bad_sql.status_code == 400
    finally:
        app.dependency_overrides.clear()

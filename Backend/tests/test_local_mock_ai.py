from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.database import models
from app.database.connection import Base
from app.services import ai_engine


def test_mock_receptionist_answers_service_questions_without_provider(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    with Session(engine) as db:
        business = models.Business(name="Local Clinic", slug="local-clinic-1")
        db.add(business)
        db.flush()
        db.add(
            models.Service(
                business_id=business.id,
                name="Dental cleaning",
                duration_minutes=30,
                price=75,
                is_active=True,
            )
        )
        db.commit()
        monkeypatch.setattr(ai_engine.settings, "AI_MODE", "mock")

        reply = ai_engine.generate_receptionist_reply(
            db,
            business,
            "What services and prices do you offer?",
        )

    assert "Dental cleaning" in reply
    assert "75" in reply
    assert "Local development mock" in reply


def test_production_rejects_mock_ai():
    try:
        Settings(
            DATABASE_URL="sqlite:///./unused.db",
            SECRET_KEY="x" * 40,
            ENVIRONMENT="production",
            AI_MODE="mock",
        )
    except ValueError as error:
        assert "Production must use AI_MODE=gemini" in str(error)
    else:
        raise AssertionError("Production must reject mock AI mode")


def test_system_prompt_uses_business_specific_assistant_configuration():
    business = models.Business(
        name="Glow Salon",
        slug="glow-salon-1",
        assistant_name="Glow Guide",
        assistant_tone="warm",
        supported_languages=["English", "Hindi"],
        escalation_rules="For urgent changes, ask customers to call during business hours.",
    )

    prompt = ai_engine.build_system_prompt(business)

    assert "Glow Guide" in prompt
    assert "warm tone" in prompt
    assert '["English", "Hindi"]' in prompt
    assert "call during business hours" in prompt
    normalized_prompt = " ".join(prompt.casefold().split())
    assert "never promise that a person will respond outside" in normalized_prompt

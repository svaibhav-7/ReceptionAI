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
        assert "Production must use AI_MODE=nvidia or AI_MODE=gemini" in str(error)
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


def test_nvidia_nemotron_executes_tool_call_and_returns_reply(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    with Session(engine) as db:
        business = models.Business(name="Nemotron Clinic", slug="nemotron-clinic")
        db.add(business)
        db.flush()
        db.add(
            models.Service(
                business_id=business.id,
                name="Checkup",
                duration_minutes=30,
                price=499,
                is_active=True,
            )
        )
        db.commit()

        calls = []

        class FakeResponse:
            def __init__(self, payload):
                self._payload = payload

            def raise_for_status(self):
                return None

            def json(self):
                return self._payload

        class FakeClient:
            def __init__(self, *args, **kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def post(self, url, headers=None, json=None):
                calls.append(json)
                if len(calls) == 1:
                    return FakeResponse({
                        "choices": [{
                            "message": {
                                "role": "assistant",
                                "content": None,
                                "tool_calls": [{
                                    "id": "call_1",
                                    "type": "function",
                                    "function": {"name": "get_services", "arguments": "{}"},
                                }],
                            }
                        }]
                    })
                return FakeResponse({
                    "choices": [{
                        "message": {
                            "role": "assistant",
                            "content": "We offer Checkup for 499 (30 min).",
                        }
                    }]
                })

        monkeypatch.setattr(ai_engine.settings, "AI_MODE", "nvidia")
        monkeypatch.setattr(ai_engine.settings, "NVIDIA_API_KEY", "nvapi-test-key")
        monkeypatch.setattr(ai_engine.httpx, "Client", FakeClient)

        reply = ai_engine.generate_receptionist_reply(db, business, "What services do you offer?")

    assert "Checkup" in reply
    assert len(calls) == 2


def test_gemini_failure_falls_back_to_nvidia(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    with Session(engine) as db:
        business = models.Business(name="Fallback Clinic", slug="fallback-clinic")
        db.add(business)
        db.commit()

        monkeypatch.setattr(ai_engine.settings, "AI_MODE", "gemini")
        monkeypatch.setattr(ai_engine.settings, "NVIDIA_API_KEY", "nvapi-test-key")

        def fail_gemini_client():
            raise RuntimeError("Gemini unavailable")

        def nvidia_fallback(_db, _business, _message, history=None):
            return "NVIDIA fallback response"

        monkeypatch.setattr(ai_engine, "_create_genai_client", fail_gemini_client)
        monkeypatch.setattr(ai_engine, "_generate_nvidia_reply", nvidia_fallback)

        reply = ai_engine.generate_receptionist_reply(db, business, "Hello")

    assert reply == "NVIDIA fallback response"


def test_production_nvidia_failure_uses_safe_error_response(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    with Session(engine) as db:
        business = models.Business(name="Fallback Clinic", slug="fallback-clinic")
        db.add(business)
        db.commit()

        def fail_nvidia_client(*args, **kwargs):
            raise RuntimeError("NVIDIA unavailable")

        monkeypatch.setattr(ai_engine.settings, "ENVIRONMENT", "production")
        monkeypatch.setattr(ai_engine.settings, "AI_MODE", "nvidia")
        monkeypatch.setattr(ai_engine.settings, "NVIDIA_API_KEY", "nvapi-test-key")
        monkeypatch.setattr(ai_engine.httpx, "Client", fail_nvidia_client)
        reply = ai_engine.generate_receptionist_reply(db, business, "Hello")

    assert "trouble generating a response" in reply
    assert "Local development mock" not in reply

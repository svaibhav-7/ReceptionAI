from contextlib import asynccontextmanager
import time
import logging
from collections import defaultdict, deque
from threading import Lock

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.core.config import settings
from app.routers.admin import router as admin_router
from app.routers.appointments import router as appointments_router
from app.routers.auth import router as auth_router
from app.routers.chatbot import router as chatbot_router
from app.routers.public import router as public_router
from app.routers.platform_admin import router as platform_admin_router
from app.routers.platform_db import router as platform_db_router
from app.routers.subscription import router as subscription_router
from app.routers.whatsapp import router as whatsapp_router
from app.routers.whatsapp_admin import router as whatsapp_admin_router
from app.routers.addons import (
    business_router as add_ons_business_router,
    platform_router as add_ons_platform_router,
    website_router,
)
from app.routers.staff import router as staff_router
from app.services.notification_service import run_reminder_scan
from app.services.whatsapp_service import process_due_whatsapp_deliveries


logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    scheduler = None
    if settings.ENABLE_IN_PROCESS_SCHEDULER:
        scheduler = BackgroundScheduler(timezone="UTC")
        scheduler.add_job(
            run_reminder_scan,
            trigger="interval",
            minutes=1,
            id="appointment-reminder-scan",
            replace_existing=True,
            coalesce=True,
            max_instances=1,
        )
        scheduler.add_job(
            process_due_whatsapp_deliveries,
            trigger="interval",
            seconds=30,
            id="whatsapp-outbound-retry",
            replace_existing=True,
            coalesce=True,
            max_instances=1,
        )
        scheduler.start()
    app.state.reminder_scheduler = scheduler
    try:
        yield
    finally:
        if scheduler is not None:
            scheduler.shutdown(wait=False)


app = FastAPI(title="ReceptionAI", lifespan=lifespan)
app.state.rate_limit = defaultdict(deque)
app.state.rate_limit_lock = Lock()

@app.middleware("http")
async def production_middleware(request: Request, call_next):
    if settings.RATE_LIMIT_PER_MINUTE > 0:
        now = time.monotonic()
        client = request.client.host if request.client else "unknown"
        key = (client, request.url.path)
        if settings.RATE_LIMIT_BACKEND == "redis":
            try:
                import redis

                redis_client = redis.Redis.from_url(
                    settings.REDIS_URL,
                    decode_responses=True,
                    socket_connect_timeout=2,
                    socket_timeout=2,
                )
                minute = int(now // 60)
                redis_key = f"receptionai:rate:{client}:{request.url.path}:{minute}"
                count = redis_client.incr(redis_key)
                if count == 1:
                    redis_client.expire(redis_key, 60)
                if count > settings.RATE_LIMIT_PER_MINUTE:
                    return Response(
                        content='{"detail":"Too many requests."}',
                        status_code=429,
                        media_type="application/json",
                        headers={"Retry-After": "60"},
                    )
            except Exception:
                logger.exception("Redis rate limiter unavailable; using in-memory fallback")
        with app.state.rate_limit_lock:
            timestamps = app.state.rate_limit[key]
            cutoff = now - 60
            while timestamps and timestamps[0] <= cutoff:
                timestamps.popleft()
            if len(timestamps) >= settings.RATE_LIMIT_PER_MINUTE:
                return Response(
                    content='{"detail":"Too many requests."}',
                    status_code=429,
                    media_type="application/json",
                    headers={"Retry-After": "60"},
                )
            timestamps.append(now)

    response = await call_next(request)
    if settings.SECURITY_HEADERS_ENABLED:
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if settings.ENVIRONMENT.lower() in {"production", "prod"}:
            response.headers["Strict-Transport-Security"] = (
                "max-age=31536000; includeSubDomains"
            )
    return response

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin.strip()
        for origin in settings.FRONTEND_ORIGINS.split(",")
        if origin.strip()
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(auth_router)
app.include_router(admin_router)
app.include_router(appointments_router)
app.include_router(chatbot_router)
app.include_router(public_router)
app.include_router(subscription_router)
app.include_router(platform_admin_router)
app.include_router(platform_db_router)
app.include_router(whatsapp_router)
app.include_router(whatsapp_admin_router)
app.include_router(add_ons_business_router)
app.include_router(add_ons_platform_router)
app.include_router(staff_router)
app.include_router(website_router)


@app.get("/")
def home():
    return {"message": "ReceptionAI API running"}


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.get("/ready")
def readiness():
    from app.database.connection import SessionLocal

    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
        return {
            "status": "ready",
            "database": "connected",
            "in_process_scheduler": settings.ENABLE_IN_PROCESS_SCHEDULER,
        }
    except Exception:
        logger.exception("Readiness database check failed")
        return Response(
            content='{"status":"not_ready","database":"disconnected"}',
            status_code=503,
            media_type="application/json",
        )
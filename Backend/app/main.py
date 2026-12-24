from contextlib import asynccontextmanager

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.routers.admin import router as admin_router
from app.routers.appointments import router as appointments_router
from app.routers.auth import router as auth_router
from app.routers.chatbot import router as chatbot_router
from app.routers.public import router as public_router
from app.routers.whatsapp import router as whatsapp_router
from app.routers.whatsapp_admin import router as whatsapp_admin_router
from app.services.notification_service import run_reminder_scan
from app.services.whatsapp_service import process_due_whatsapp_deliveries


@asynccontextmanager
async def lifespan(app: FastAPI):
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
        scheduler.shutdown(wait=False)


app = FastAPI(title="ReceptionAI", lifespan=lifespan)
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
app.include_router(whatsapp_router)
app.include_router(whatsapp_admin_router)


@app.get("/")
def home():
    return {"message": "ReceptionAI API running"}


@app.get("/health")
def health():
    return {"status": "healthy"}
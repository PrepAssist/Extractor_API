print(">>> STARTING PREPASSIST EXTRACTOR API SERVER <<<", flush=True)

from fastapi import FastAPI
import app.agents.startup
from dotenv import load_dotenv

load_dotenv()

app = FastAPI(
    title="PrepAssist Extractor",
    version="1.0.0"
)
from fastapi.middleware.cors import CORSMiddleware
from app.api import upload, ask, chat, evaluate, extract, quiz, xray

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:3001", "http://localhost:8081", "*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Define Routers
from app.api import extract_advanced

app.include_router(upload.router, prefix="/api")
app.include_router(ask.router, prefix="/api")
app.include_router(chat.router, prefix="/api")
app.include_router(evaluate.router, prefix="/api")
app.include_router(extract_advanced.router, prefix="/api")
from app.api import iap
app.include_router(iap.router, prefix="/api")
from app.api import url_scraper, rag
app.include_router(url_scraper.router, prefix="/api")
app.include_router(rag.router, prefix="/api")
app.include_router(quiz.router, prefix="/quiz")
app.include_router(xray.router, prefix="/xray")

from app.api.notes import router as notes_router
app.include_router(notes_router, prefix="/api")

from app.api.admin import router as admin_router
app.include_router(admin_router, prefix="/admin")

@app.get("/")
async def root():
    return {"message": "PrepAssist Extractor is running"}

from app.health.health import router as health_router
from app.health.readiness import router as ready_router
from app.health.liveness import router as live_router
from app.core.middleware import request_timer

app.include_router(health_router)
app.include_router(ready_router)
app.include_router(live_router)

from app.monitoring.health import router as monitoring_router
app.include_router(monitoring_router)

from app.api.firebase_test import router as firebase_test_router
app.include_router(firebase_test_router)

from app.api.me import router as me_router
app.include_router(me_router)

from app.auth.middleware import auth_middleware
from app.tenancy.middleware import tenancy_middleware

app.middleware("http")(request_timer)
app.middleware("http")(tenancy_middleware)
app.middleware("http")(auth_middleware)
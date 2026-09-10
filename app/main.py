print(">>> STARTING PREPASSIST EXTRACTOR API SERVER <<<", flush=True)

from fastapi import FastAPI
import app.agents.startup
from dotenv import load_dotenv

from pathlib import Path
_env_path = Path(__file__).resolve().parent.parent / ".env"
if _env_path.exists():
    load_dotenv(dotenv_path=_env_path)
else:
    load_dotenv()

import asyncio
from contextlib import asynccontextmanager

from app.jobs.scheduler import scheduler


@asynccontextmanager
async def lifespan(app: FastAPI):
    scheduler_task = asyncio.create_task(scheduler.start())

    try:
        yield
    finally:
        scheduler_task.cancel()
        try:
            await scheduler_task
        except asyncio.CancelledError:
            pass


app = FastAPI(
    title="PrepAssist Extractor",
    version="1.0.0",
    lifespan=lifespan
)

from app.api import upload, ask, chat, evaluate, extract, quiz, xray, jobs, documents

from fastapi.responses import JSONResponse
from fastapi import Request

@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    import traceback
    error_msg = f"Unhandled Exception in {request.url.path}: {str(exc)}"
    print(f"[GLOBAL 500 ERROR] {error_msg}")
    traceback.print_exc()
    origin = request.headers.get("origin", "*")
    return JSONResponse(
        status_code=500,
        content={"detail": error_msg},
        headers={
            "Access-Control-Allow-Origin": origin if origin else "*",
            "Access-Control-Allow-Credentials": "true",
            "Access-Control-Allow-Methods": "*",
            "Access-Control-Allow-Headers": "*",
        }
    )

# Define Routers
from app.api import extract_advanced

app.include_router(upload.router, prefix="/api")
app.include_router(jobs.router, prefix="/api")
app.include_router(documents.router, prefix="/api")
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

from fastapi.middleware.cors import CORSMiddleware

origins = [
    "http://localhost:3000",
    "http://localhost:3001",
    "http://localhost:8000",
    "http://localhost:8081",
    "http://127.0.0.1:3000",
    "http://127.0.0.1:3001",
    "http://127.0.0.1:8000",
    "https://prepassist.in",
    "https://www.prepassist.in",
    "https://prepassist-website.web.app",
    "https://prepassist-website.firebaseapp.com",
    "https://prepassist-v2.web.app",
    "https://prepassist-v2.firebaseapp.com",
    "https://dashboard.prepassist.in",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_origin_regex=r"https?://(localhost|127\.0\.0\.1|.*\.prepassist\.in|.*\.web\.app|.*\.firebaseapp\.com)(:\d+)?",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
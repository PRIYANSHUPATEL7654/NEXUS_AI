import logging
import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import SessionLocal, get_db
from app.routers import ai, assistant, auth, files, imports, integrations, intelligence, knowledge, learn, library, mcp, money, money_insights, notifications, profile, study, users, work, work_ai
from app.services.import_processing import fail_interrupted_imports
from app.services.jobs import JobWorkers, workers_enabled
from app.services.passages import queue_missing_passages


logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    try:
        with SessionLocal() as db:
            fail_interrupted_imports(db)
            queue_missing_passages(db)
    except SQLAlchemyError:
        # A sleeping database must not stop the API from starting.
        logger.exception("Could not check for unfinished work")
    workers = JobWorkers() if workers_enabled() else None
    if workers:
        workers.start()
    yield
    if workers:
        workers.stop()


app = FastAPI(
    title="NEXUS AI API",
    description="Backend API for the NEXUS AI ecosystem",
    version="0.21.0",
    lifespan=lifespan,
)

allowed_origins = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    ).split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(users.router)
app.include_router(profile.router)
app.include_router(files.router)
app.include_router(imports.router)
app.include_router(knowledge.router)
app.include_router(library.router)
app.include_router(learn.router)
app.include_router(study.router)
app.include_router(money.router)
app.include_router(money_insights.router)
app.include_router(work.router)
app.include_router(work_ai.router)
app.include_router(intelligence.router)
app.include_router(assistant.router)
app.include_router(integrations.router)
app.include_router(mcp.router)
app.include_router(notifications.router)
app.include_router(ai.router)


@app.get("/")
def read_root():
    return {"message": "Welcome to NEXUS AI"}


@app.get("/health")
def health_check():
    return {"status": "healthy"}


@app.get("/health/ready")
def readiness_check(db: Session = Depends(get_db)):
    """Report whether the API can reach its database."""
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError as error:
        raise HTTPException(status_code=503, detail="Database is unavailable") from error
    return {"status": "ready"}

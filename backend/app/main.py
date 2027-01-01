"""FastAPI application entry point."""

from fastapi import FastAPI

from app.api import health

app = FastAPI(title="VoiceDesk AI")
app.include_router(health.router, prefix="/api")

"""FastAPI application entry point."""

import logging
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .auth import auth_manager
from .config import settings
from .database import db
from .routes import actions_router, chat_router, conversations_router, projects_router

logger = logging.getLogger(__name__)

# Paths for static files and templates
BASE_DIR = Path(__file__).resolve().parent.parent.parent
STATIC_DIR = BASE_DIR / "static"
TEMPLATES_DIR = BASE_DIR / "templates"


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage application lifecycle - connect/disconnect database."""
    logger.info(f"Claude authentication method: {auth_manager.auth_method}")
    await db.connect()
    yield
    await db.close()


app = FastAPI(
    title="Claude Code Conversation Manager",
    description="View and summarise Claude Code conversations",
    version="0.1.0",
    lifespan=lifespan,
)

# CORS middleware - configure via CORS_ORIGINS env var for production
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount static files
if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

# Templates
templates = Jinja2Templates(directory=TEMPLATES_DIR) if TEMPLATES_DIR.exists() else None

# Include API routers
app.include_router(projects_router)
app.include_router(conversations_router)
app.include_router(actions_router)
app.include_router(chat_router)


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    """Serve the main application page."""
    if templates:
        return templates.TemplateResponse("index.html", {"request": request})
    return HTMLResponse(
        content="<h1>Claude Code Conversation Manager</h1><p>Templates not found.</p>"
    )


@app.get("/health")
async def health():
    """Health check endpoint."""
    return {"status": "healthy"}


def run():
    """Run the server (used by poetry script)."""
    uvicorn.run(
        "cc_convo.main:app",
        host=settings.server_host,
        port=settings.server_port,
        reload=True,
    )


if __name__ == "__main__":
    run()

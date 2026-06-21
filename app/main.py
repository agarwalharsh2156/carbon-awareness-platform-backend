"""
FastAPI application initialization, CORS setup, and router registration.

Uses the modern lifespan context manager pattern for startup/shutdown events.
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.database import init_db
from app.routers import receipts, transit, rewards

settings = get_settings()


# ---------------------------------------------------------------------------
# Lifespan – runs init_db on startup
# ---------------------------------------------------------------------------


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize the database (create tables + seed data) on startup."""
    await init_db()
    yield


# ---------------------------------------------------------------------------
# Application Instance
# ---------------------------------------------------------------------------

app = FastAPI(
    title="Carbon Footprint Awareness Platform",
    description=(
        "Track carbon emissions from utility bills and daily commutes. "
        "Earn reward points and redeem them in our eco-friendly marketplace."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

# ---------------------------------------------------------------------------
# CORS Middleware
# ---------------------------------------------------------------------------

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# Router Registration
# ---------------------------------------------------------------------------

app.include_router(
    receipts.router,
    prefix="/api/v1/receipts",
    tags=["Receipts"],
)

app.include_router(
    transit.router,
    prefix="/api/v1/transit",
    tags=["Transit"],
)

app.include_router(
    rewards.router,
    prefix="/api/v1/rewards",
    tags=["Rewards"],
)


# ---------------------------------------------------------------------------
# Root Endpoint
# ---------------------------------------------------------------------------


@app.get("/", tags=["Health"])
async def root():
    """Health check / welcome endpoint."""
    return {
        "message": "🌱 Carbon Footprint Awareness Platform API",
        "version": "1.0.0",
        "docs": "/docs",
    }

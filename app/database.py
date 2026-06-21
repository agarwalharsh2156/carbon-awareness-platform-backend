"""
Async SQLAlchemy engine, session management, and database initialization.

Uses aiosqlite for local development and asyncpg for production PostgreSQL.
Pre-populates marketplace with sample reward items on first run.
"""

from typing import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy import select

from app.config import get_settings

settings = get_settings()

# ---------------------------------------------------------------------------
# Engine & Session Factory
# ---------------------------------------------------------------------------

engine = create_async_engine(
    settings.DATABASE_URL,
    echo=False,
    # pool_size only applies to non-SQLite backends
    **({"pool_size": 20, "max_overflow": 10} if "sqlite" not in settings.DATABASE_URL else {}),
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,  # Prevents lazy-loading errors in async context
)


# ---------------------------------------------------------------------------
# Declarative Base
# ---------------------------------------------------------------------------


class Base(DeclarativeBase):
    """Shared declarative base for all ORM models."""
    pass


# ---------------------------------------------------------------------------
# Dependency Injection
# ---------------------------------------------------------------------------


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency that yields an async database session."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()


# ---------------------------------------------------------------------------
# Database Initialization & Mock Data Seeding
# ---------------------------------------------------------------------------

# Sample marketplace items for testing
SEED_MARKETPLACE_ITEMS = [
    {
        "title": "15% Off EcoStore",
        "description": "Get 15% off your next purchase at EcoStore sustainable products. Valid for all eco-friendly home goods and personal care items.",
        "points_cost": 50.0,
        "partner_name": "EcoStore",
        "voucher_code": "ECO15OFF",
        "is_active": True,
    },
    {
        "title": "Free Public Transit Day Pass",
        "description": "One free day pass for city public transit. Use on any bus, metro, or tram route in the network.",
        "points_cost": 30.0,
        "partner_name": "Metro Transit",
        "voucher_code": "TRANSIT-FREE-DAY",
        "is_active": True,
    },
    {
        "title": "Plant a Tree Certificate",
        "description": "We plant a tree in your name through our reforestation partner. Receive a personalized digital certificate with GPS coordinates of your tree.",
        "points_cost": 100.0,
        "partner_name": "GreenRoots Foundation",
        "voucher_code": "TREE-PLANT-2024",
        "is_active": True,
    },
    {
        "title": "Reusable Bottle Kit",
        "description": "Premium reusable bottle and straw kit delivered to your door. Includes insulated stainless steel bottle and bamboo straw set.",
        "points_cost": 75.0,
        "partner_name": "ZeroWaste Co.",
        "voucher_code": "BOTTLE-KIT-FREE",
        "is_active": True,
    },
]


async def init_db() -> None:
    """Create all tables and seed marketplace with mock data if empty."""
    # Import models so Base.metadata knows about them
    import app.models  # noqa: F401

    # Create tables
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    # Seed marketplace items if the table is empty
    async with AsyncSessionLocal() as session:
        from app.models import MarketplaceItem

        result = await session.execute(
            select(MarketplaceItem).limit(1)
        )
        if result.scalar_one_or_none() is None:
            for item_data in SEED_MARKETPLACE_ITEMS:
                session.add(MarketplaceItem(**item_data))
            await session.commit()

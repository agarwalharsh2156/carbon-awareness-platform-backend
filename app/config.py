"""
Application configuration and emission factor constants.

Uses pydantic-settings for environment-variable-driven configuration.
Emission factors sourced from EPA 2024 data.
"""

from functools import lru_cache

from pydantic_settings import BaseSettings


# ---------------------------------------------------------------------------
# Application settings (overridable via env vars or .env file)
# ---------------------------------------------------------------------------


class Settings(BaseSettings):
    """Central application settings loaded from environment variables."""

    DATABASE_URL: str = "sqlite+aiosqlite:///./carbon_tracker.db"
    OCR_SPACE_API_KEY: str = "K82833572988957"
    CORS_ORIGINS: list[str] = ["http://localhost:5173"]
    MONTHLY_EMISSION_CEILING: float = 200.0  # kg CO₂e per month

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance (reads env once)."""
    return Settings()


# ---------------------------------------------------------------------------
# EPA 2024 Emission Factors (kg CO₂e per unit)
# ---------------------------------------------------------------------------

# Utility emission factors – key: utility type, value: kg CO₂e per unit
#   electricity → per kWh
#   natural_gas → per therm
#   water       → per gallon  (NOT per 1,000 gallons)
#   gasoline    → per gallon
UTILITY_EMISSION_FACTORS: dict[str, float] = {
    "electricity": 0.417,
    "natural_gas": 2.04,
    "water": 0.000376,
    "gasoline": 2.31,
}

# Transit emission factors – key: mode, value: kg CO₂e per km
#   ice   → internal-combustion-engine car
#   ev    → electric vehicle
#   bus   → public bus
#   metro → subway / metro rail
#   bike  → zero-emission
#   walk  → zero-emission
TRANSIT_EMISSION_FACTORS: dict[str, float] = {
    "ice": 0.21,
    "ev": 0.05,
    "bus": 0.089,
    "metro": 0.041,
    "bike": 0.0,
    "walk": 0.0,
}

# Points algorithm: 1 point per 0.5 kg CO₂e saved → 2 points per kg saved
POINTS_PER_KG_SAVED: float = 2.0

"""
Pydantic v2 schemas for request validation and response serialization.

All response models use `from_attributes=True` so they can be constructed
directly from SQLAlchemy ORM instances.
"""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


# ---------------------------------------------------------------------------
# Receipt Schemas
# ---------------------------------------------------------------------------


class ReceiptScanResponse(BaseModel):
    """Response after uploading and processing a utility receipt."""

    id: int
    filename: str
    raw_ocr_text: str
    scan_type: str
    parsed_value: float
    parsed_unit: str
    carbon_kg: float
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------------------
# Transit Schemas
# ---------------------------------------------------------------------------


class TransitRequest(BaseModel):
    """Request body for logging a transit trip."""

    origin_lat: float = Field(..., ge=-90, le=90, description="Origin latitude")
    origin_lng: float = Field(..., ge=-180, le=180, description="Origin longitude")
    dest_lat: float = Field(..., ge=-90, le=90, description="Destination latitude")
    dest_lng: float = Field(..., ge=-180, le=180, description="Destination longitude")
    mode: str = Field(
        ...,
        pattern=r"^(ice|ev|bus|metro|bike|walk)$",
        description="Transport mode: ice, ev, bus, metro, bike, or walk",
    )
    origin_label: Optional[str] = Field(
        None, max_length=255, description="Human-readable origin name",
    )
    dest_label: Optional[str] = Field(
        None, max_length=255, description="Human-readable destination name",
    )


class TransitLogResponse(BaseModel):
    """Response after logging a transit trip."""

    id: int
    origin_lat: float
    origin_lng: float
    dest_lat: float
    dest_lng: float
    origin_label: Optional[str]
    dest_label: Optional[str]
    distance_km: float
    mode: str
    carbon_kg: float
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------------------
# Reward / Points Schemas
# ---------------------------------------------------------------------------


class RewardEarning(BaseModel):
    """A single points-earning event for the recent-earnings list."""

    id: int
    source_type: str
    source_id: int
    points_earned: float
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class RewardSummary(BaseModel):
    """Aggregated reward points summary."""

    total_earned: float
    total_spent: float
    balance: float
    recent_earnings: list[RewardEarning]


# ---------------------------------------------------------------------------
# Marketplace Schemas
# ---------------------------------------------------------------------------


class MarketplaceItemOut(BaseModel):
    """Public representation of a marketplace reward item."""

    id: int
    title: str
    description: str
    points_cost: float
    partner_name: str
    voucher_code: str
    is_active: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class RedeemResponse(BaseModel):
    """Response after redeeming points for a marketplace item."""

    success: bool
    message: str
    redemption_id: Optional[int] = None
    remaining_balance: float


# ---------------------------------------------------------------------------
# Dashboard / Emissions Summary Schema
# ---------------------------------------------------------------------------


class EmissionsSummary(BaseModel):
    """High-level emissions dashboard data."""

    total_carbon_kg: float
    receipt_carbon_kg: float
    transit_carbon_kg: float
    total_scans: int
    total_trips: int
    points_balance: float

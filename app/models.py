"""
SQLAlchemy ORM models for the Carbon Footprint Awareness Platform.

Uses SQLAlchemy 2.0+ Mapped[] / mapped_column() declarative style.
Schema is SQLite-compatible but also valid for PostgreSQL.
"""

from datetime import datetime
from typing import Optional

from sqlalchemy import Float, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

# Import the shared declarative base from database.py
from app.database import Base


# ---------------------------------------------------------------------------
# ReceiptScan – stores OCR results and computed carbon for utility receipts
# ---------------------------------------------------------------------------


class ReceiptScan(Base):
    __tablename__ = "receipt_scans"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    raw_ocr_text: Mapped[str] = mapped_column(Text, nullable=False)
    scan_type: Mapped[str] = mapped_column(
        String(50), nullable=False,
        comment="electricity | water | natural_gas | gasoline",
    )
    parsed_value: Mapped[float] = mapped_column(
        Float, nullable=False,
        comment="Extracted numeric consumption value",
    )
    parsed_unit: Mapped[str] = mapped_column(
        String(20), nullable=False,
        comment="kWh | therms | gallons | liters",
    )
    carbon_kg: Mapped[float] = mapped_column(
        Float, nullable=False,
        comment="Computed CO₂e in kg",
    )
    created_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), nullable=False,
    )

    def __repr__(self) -> str:
        return (
            f"<ReceiptScan id={self.id} type={self.scan_type} "
            f"carbon_kg={self.carbon_kg:.3f}>"
        )


# ---------------------------------------------------------------------------
# TransitLog – stores route distance and carbon for each trip
# ---------------------------------------------------------------------------


class TransitLog(Base):
    __tablename__ = "transit_logs"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    origin_lat: Mapped[float] = mapped_column(Float, nullable=False)
    origin_lng: Mapped[float] = mapped_column(Float, nullable=False)
    dest_lat: Mapped[float] = mapped_column(Float, nullable=False)
    dest_lng: Mapped[float] = mapped_column(Float, nullable=False)
    origin_label: Mapped[Optional[str]] = mapped_column(
        String(255), nullable=True,
    )
    dest_label: Mapped[Optional[str]] = mapped_column(
        String(255), nullable=True,
    )
    distance_km: Mapped[float] = mapped_column(Float, nullable=False)
    mode: Mapped[str] = mapped_column(
        String(20), nullable=False,
        comment="ice | ev | bus | metro | bike | walk",
    )
    carbon_kg: Mapped[float] = mapped_column(
        Float, nullable=False,
        comment="Computed CO₂e in kg",
    )
    created_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), nullable=False,
    )

    def __repr__(self) -> str:
        return (
            f"<TransitLog id={self.id} mode={self.mode} "
            f"distance_km={self.distance_km:.2f} carbon_kg={self.carbon_kg:.3f}>"
        )


# ---------------------------------------------------------------------------
# RewardPoints – ledger of points earned from eco-friendly actions
# ---------------------------------------------------------------------------


class RewardPoints(Base):
    __tablename__ = "reward_points"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    source_type: Mapped[str] = mapped_column(
        String(20), nullable=False,
        comment="receipt | transit",
    )
    source_id: Mapped[int] = mapped_column(
        nullable=False,
        comment="FK to receipt_scans.id or transit_logs.id",
    )
    points_earned: Mapped[float] = mapped_column(Float, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), nullable=False,
    )

    def __repr__(self) -> str:
        return (
            f"<RewardPoints id={self.id} source={self.source_type}:{self.source_id} "
            f"pts={self.points_earned:.1f}>"
        )


# ---------------------------------------------------------------------------
# MarketplaceItem – redeemable rewards catalogue
# ---------------------------------------------------------------------------


class MarketplaceItem(Base):
    __tablename__ = "marketplace_items"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    points_cost: Mapped[float] = mapped_column(Float, nullable=False)
    partner_name: Mapped[str] = mapped_column(String(255), nullable=False)
    voucher_code: Mapped[str] = mapped_column(String(100), nullable=False)
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), nullable=False,
    )

    # One-to-many: item → redemptions
    redemptions: Mapped[list["Redemption"]] = relationship(
        back_populates="marketplace_item",
    )

    def __repr__(self) -> str:
        return f"<MarketplaceItem id={self.id} title='{self.title}'>"


# ---------------------------------------------------------------------------
# Redemption – tracks when a user redeems points for a marketplace item
# ---------------------------------------------------------------------------


class Redemption(Base):
    __tablename__ = "redemptions"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    marketplace_item_id: Mapped[int] = mapped_column(
        ForeignKey("marketplace_items.id"), nullable=False,
    )
    points_spent: Mapped[float] = mapped_column(Float, nullable=False)
    redeemed_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), nullable=False,
    )

    # Many-to-one: redemption → item
    marketplace_item: Mapped["MarketplaceItem"] = relationship(
        back_populates="redemptions",
    )

    def __repr__(self) -> str:
        return (
            f"<Redemption id={self.id} item_id={self.marketplace_item_id} "
            f"pts={self.points_spent:.1f}>"
        )

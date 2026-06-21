"""
Rewards and marketplace router.

Provides endpoints for checking point balance, browsing the marketplace,
redeeming rewards with atomic point deduction, and viewing redemption history.
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.models import MarketplaceItem, Redemption, RewardPoints
from app.schemas import (
    MarketplaceItemOut,
    RedeemResponse,
    RewardEarning,
    RewardSummary,
)

router = APIRouter()


# ---------------------------------------------------------------------------
# Helper: compute current point balance
# ---------------------------------------------------------------------------


async def _compute_balance(db: AsyncSession) -> tuple[float, float, float]:
    """
    Compute total earned, total spent, and net balance.

    Returns:
        (total_earned, total_spent, balance)
    """
    earned_result = await db.execute(
        select(func.coalesce(func.sum(RewardPoints.points_earned), 0.0))
    )
    total_earned = earned_result.scalar()

    spent_result = await db.execute(
        select(func.coalesce(func.sum(Redemption.points_spent), 0.0))
    )
    total_spent = spent_result.scalar()

    return total_earned, total_spent, total_earned - total_spent


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.get("/balance", response_model=RewardSummary)
async def get_balance(db: AsyncSession = Depends(get_db)):
    """
    Get the current reward points summary.

    Returns total earned, total spent, net balance, and the 10 most
    recent point-earning events.
    """
    total_earned, total_spent, balance = await _compute_balance(db)

    # Recent earnings (last 10)
    recent_result = await db.execute(
        select(RewardPoints)
        .order_by(RewardPoints.created_at.desc())
        .limit(10)
    )
    recent = recent_result.scalars().all()

    return RewardSummary(
        total_earned=round(total_earned, 2),
        total_spent=round(total_spent, 2),
        balance=round(balance, 2),
        recent_earnings=[RewardEarning.model_validate(r) for r in recent],
    )


@router.get("/marketplace", response_model=list[MarketplaceItemOut])
async def list_marketplace_items(db: AsyncSession = Depends(get_db)):
    """List all active marketplace reward items."""
    result = await db.execute(
        select(MarketplaceItem)
        .where(MarketplaceItem.is_active == True)  # noqa: E712
        .order_by(MarketplaceItem.points_cost.asc())
    )
    return result.scalars().all()


@router.post("/redeem/{item_id}", response_model=RedeemResponse)
async def redeem_reward(
    item_id: int,
    db: AsyncSession = Depends(get_db),
):
    """
    Redeem a marketplace item by spending reward points.

    This endpoint performs an atomic transaction:
    1. Verifies the item exists and is active
    2. Checks the user has sufficient points
    3. Creates a redemption record with the points deducted

    On SQLite, standard transaction isolation is used.
    On PostgreSQL, SELECT ... FOR UPDATE can be added for row-level locking.
    """
    # Fetch the marketplace item
    item_result = await db.execute(
        select(MarketplaceItem).where(MarketplaceItem.id == item_id)
    )
    item = item_result.scalar_one_or_none()

    if item is None:
        raise HTTPException(status_code=404, detail="Marketplace item not found.")
    if not item.is_active:
        raise HTTPException(status_code=410, detail="This reward item is no longer available.")

    # Compute current balance
    _, _, balance = await _compute_balance(db)

    if balance < item.points_cost:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Insufficient points. You have {balance:.1f} points "
                f"but this item requires {item.points_cost:.1f} points."
            ),
        )

    # Create redemption record (atomic deduction)
    redemption = Redemption(
        marketplace_item_id=item.id,
        points_spent=item.points_cost,
    )
    db.add(redemption)
    await db.commit()
    await db.refresh(redemption)

    # Recalculate balance after redemption
    _, _, new_balance = await _compute_balance(db)

    return RedeemResponse(
        success=True,
        message=f"🎉 Successfully redeemed '{item.title}'! Your voucher code: {item.voucher_code}",
        redemption_id=redemption.id,
        remaining_balance=round(new_balance, 2),
    )


@router.get("/history")
async def redemption_history(
    limit: int = 50,
    db: AsyncSession = Depends(get_db),
):
    """
    List all past redemptions with their associated marketplace item details.
    """
    result = await db.execute(
        select(Redemption)
        .options(selectinload(Redemption.marketplace_item))
        .order_by(Redemption.redeemed_at.desc())
        .limit(limit)
    )
    redemptions = result.scalars().all()

    return [
        {
            "id": r.id,
            "item_title": r.marketplace_item.title,
            "item_partner": r.marketplace_item.partner_name,
            "voucher_code": r.marketplace_item.voucher_code,
            "points_spent": r.points_spent,
            "redeemed_at": r.redeemed_at,
        }
        for r in redemptions
    ]

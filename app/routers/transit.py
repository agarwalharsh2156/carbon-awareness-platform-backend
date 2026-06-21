"""
Transit / commute tracking router.

Accepts origin-destination coordinates and transport mode, queries OSRM
for route distance, and computes carbon emissions using vehicle emission
factors.
"""

import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import POINTS_PER_KG_SAVED, TRANSIT_EMISSION_FACTORS, get_settings
from app.database import get_db
from app.models import RewardPoints, TransitLog
from app.schemas import TransitLogResponse, TransitRequest

router = APIRouter()
settings = get_settings()

# OSRM profile mapping for different transport modes
OSRM_PROFILES: dict[str, str] = {
    "ice": "driving",
    "ev": "driving",
    "bus": "driving",      # Approximate bus routes using driving
    "metro": "driving",    # Approximate metro using driving distance
    "bike": "bicycle",
    "walk": "foot",
}

OSRM_BASE_URL = "https://router.project-osrm.org"


async def _get_osrm_distance(
    origin_lat: float,
    origin_lng: float,
    dest_lat: float,
    dest_lng: float,
    mode: str,
) -> float:
    """
    Query OSRM for the route distance between two points.

    IMPORTANT: OSRM uses longitude,latitude coordinate order.

    Returns:
        Distance in kilometers.

    Raises:
        HTTPException if the OSRM request fails.
    """
    profile = OSRM_PROFILES.get(mode, "driving")
    url = (
        f"{OSRM_BASE_URL}/route/v1/{profile}/"
        f"{origin_lng},{origin_lat};{dest_lng},{dest_lat}"
        f"?overview=false"
    )

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.get(url)
            response.raise_for_status()
            data = response.json()
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"OSRM routing request failed: {exc}",
        )

    if data.get("code") != "Ok":
        raise HTTPException(
            status_code=422,
            detail=f"OSRM could not compute a route: {data.get('message', 'Unknown error')}",
        )

    # Distance is returned in meters
    distance_meters = data["routes"][0]["distance"]
    return distance_meters / 1000.0


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.post("/log", response_model=TransitLogResponse, status_code=201)
async def log_transit(
    trip: TransitRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Log a transit trip and compute its carbon footprint.

    Accepts origin/destination coordinates and transport mode, queries OSRM
    for the actual route distance, then computes emissions using the
    appropriate vehicle emission factor.
    """
    # Get route distance from OSRM
    distance_km = await _get_osrm_distance(
        trip.origin_lat, trip.origin_lng,
        trip.dest_lat, trip.dest_lng,
        trip.mode,
    )

    # Compute carbon emissions
    emission_factor = TRANSIT_EMISSION_FACTORS.get(trip.mode, 0.0)
    carbon_kg = distance_km * emission_factor

    # Store in database
    log = TransitLog(
        origin_lat=trip.origin_lat,
        origin_lng=trip.origin_lng,
        dest_lat=trip.dest_lat,
        dest_lng=trip.dest_lng,
        origin_label=trip.origin_label,
        dest_label=trip.dest_label,
        distance_km=round(distance_km, 2),
        mode=trip.mode,
        carbon_kg=round(carbon_kg, 4),
    )
    db.add(log)
    await db.commit()
    await db.refresh(log)

    # Award points for eco-friendly travel choices
    # Points are higher for lower-emission modes
    if trip.mode in ("bike", "walk"):
        # Full points for zero-emission travel (based on avoided ICE emissions)
        avoided_carbon = distance_km * TRANSIT_EMISSION_FACTORS["ice"]
        points = avoided_carbon * POINTS_PER_KG_SAVED
    elif trip.mode in ("metro", "bus", "ev"):
        # Partial points for lower-emission modes (vs ICE baseline)
        ice_carbon = distance_km * TRANSIT_EMISSION_FACTORS["ice"]
        saved_carbon = max(0.0, ice_carbon - carbon_kg)
        points = saved_carbon * POINTS_PER_KG_SAVED
    else:
        points = 0.0  # ICE vehicles don't earn points

    if points > 0:
        reward = RewardPoints(
            source_type="transit",
            source_id=log.id,
            points_earned=round(points, 2),
        )
        db.add(reward)
        await db.commit()

    return log


@router.get("/", response_model=list[TransitLogResponse])
async def list_transit_logs(
    limit: int = 50,
    offset: int = 0,
    db: AsyncSession = Depends(get_db),
):
    """List all transit logs, ordered by most recent first."""
    result = await db.execute(
        select(TransitLog)
        .order_by(TransitLog.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return result.scalars().all()


@router.get("/summary")
async def transit_summary(db: AsyncSession = Depends(get_db)):
    """Aggregate transit emissions statistics."""
    # Total carbon from transit
    total_result = await db.execute(
        select(func.coalesce(func.sum(TransitLog.carbon_kg), 0.0))
    )
    total_carbon = total_result.scalar()

    # Count and emissions by mode
    mode_result = await db.execute(
        select(
            TransitLog.mode,
            func.count(TransitLog.id),
            func.coalesce(func.sum(TransitLog.carbon_kg), 0.0),
            func.coalesce(func.sum(TransitLog.distance_km), 0.0),
        ).group_by(TransitLog.mode)
    )
    breakdown = [
        {
            "mode": row[0],
            "trip_count": row[1],
            "carbon_kg": row[2],
            "total_distance_km": row[3],
        }
        for row in mode_result.all()
    ]

    # Total trip count
    count_result = await db.execute(select(func.count(TransitLog.id)))
    total_trips = count_result.scalar()

    # Total distance
    dist_result = await db.execute(
        select(func.coalesce(func.sum(TransitLog.distance_km), 0.0))
    )
    total_distance = dist_result.scalar()

    return {
        "total_carbon_kg": total_carbon,
        "total_trips": total_trips,
        "total_distance_km": total_distance,
        "breakdown_by_mode": breakdown,
    }

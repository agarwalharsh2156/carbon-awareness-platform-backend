"""
Receipt OCR scanning router.

Handles utility bill / fuel receipt uploads, forwards them to OCR.space for
text extraction, parses consumption values with regex, and computes carbon
emissions using EPA 2024 emission factors.
"""

import re
from typing import Optional

import httpx
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import (
    POINTS_PER_KG_SAVED,
    UTILITY_EMISSION_FACTORS,
    get_settings,
)
from app.database import get_db
from app.models import ReceiptScan, RewardPoints
from app.schemas import EmissionsSummary, ReceiptScanResponse

router = APIRouter()
settings = get_settings()

# ---------------------------------------------------------------------------
# Regex patterns for extracting consumption values from OCR text
# ---------------------------------------------------------------------------

# Each pattern: (compiled_regex, scan_type, unit_label)
EXTRACTION_RULES: list[tuple[re.Pattern, str, str]] = [
    (
        re.compile(r"(\d[\d,]*\.?\d*)\s*(?:kwh|kilowatt[\s-]*hours?)", re.IGNORECASE),
        "electricity",
        "kWh",
    ),
    (
        re.compile(r"(\d[\d,]*\.?\d*)\s*(?:therms?|ccf|mcf)", re.IGNORECASE),
        "natural_gas",
        "therms",
    ),
    (
        re.compile(r"(\d[\d,]*\.?\d*)\s*(?:gal(?:lons?)?)", re.IGNORECASE),
        "gasoline",  # Default to gasoline for gallons; water handled by keyword context
        "gallons",
    ),
    (
        re.compile(r"(\d[\d,]*\.?\d*)\s*(?:lit(?:er|re)s?)", re.IGNORECASE),
        "gasoline",
        "liters",
    ),
]

# Keywords to detect utility type from surrounding text
KEYWORD_TYPE_MAP: dict[str, str] = {
    "electric": "electricity",
    "power": "electricity",
    "kwh": "electricity",
    "water": "water",
    "sewer": "water",
    "gas": "natural_gas",
    "natural gas": "natural_gas",
    "fuel": "gasoline",
    "gasoline": "gasoline",
    "petrol": "gasoline",
    "diesel": "gasoline",
}

# Unit labels for each scan type
UNIT_LABELS: dict[str, str] = {
    "electricity": "kWh",
    "natural_gas": "therms",
    "water": "gallons",
    "gasoline": "liters",
}


def _parse_numeric(raw: str) -> float:
    """Convert a regex-matched numeric string to float (handles commas)."""
    return float(raw.replace(",", ""))


def _detect_type_from_text(text: str) -> Optional[str]:
    """Scan the full OCR text for keywords to determine the utility type."""
    text_lower = text.lower()
    for keyword, scan_type in KEYWORD_TYPE_MAP.items():
        if keyword in text_lower:
            return scan_type
    return None


def _extract_consumption(ocr_text: str) -> tuple[Optional[str], Optional[float], Optional[str]]:
    """
    Extract consumption data from OCR text.

    Returns:
        (scan_type, parsed_value, unit_label) or (None, None, None) if nothing found.
    """
    # Try each regex pattern
    for pattern, default_type, unit in EXTRACTION_RULES:
        match = pattern.search(ocr_text)
        if match:
            value = _parse_numeric(match.group(1))
            # Refine type using keyword context
            detected_type = _detect_type_from_text(ocr_text) or default_type

            # If we detected "water" but matched a gallon pattern, adjust
            if detected_type == "water":
                unit = "gallons"

            return detected_type, value, UNIT_LABELS.get(detected_type, unit)

    # Fallback: try to find any large number and use keyword detection for type
    detected_type = _detect_type_from_text(ocr_text)
    if detected_type:
        numbers = re.findall(r"(\d[\d,]*\.?\d*)", ocr_text)
        # Pick the largest number as the likely consumption value
        if numbers:
            values = [_parse_numeric(n) for n in numbers]
            value = max(values)
            if value > 0:
                return detected_type, value, UNIT_LABELS[detected_type]

    return None, None, None


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.post("/upload", response_model=ReceiptScanResponse, status_code=201)
async def upload_receipt(
    file: UploadFile = File(..., description="Utility bill or fuel receipt image"),
    db: AsyncSession = Depends(get_db),
):
    """
    Upload a utility bill or fuel receipt image for OCR processing.

    The image is sent to OCR.space for text extraction. The extracted text
    is parsed for consumption values, which are multiplied by EPA emission
    factors to compute the carbon footprint.
    """
    # Validate API key
    if not settings.OCR_SPACE_API_KEY:
        raise HTTPException(
            status_code=503,
            detail="OCR.space API key is not configured. Set OCR_SPACE_API_KEY in your environment.",
        )

    # Read file content
    file_bytes = await file.read()
    if len(file_bytes) > 1_048_576:  # 1 MB free-tier limit
        raise HTTPException(
            status_code=413,
            detail="File exceeds 1 MB limit for OCR.space free tier.",
        )

    # Call OCR.space API
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                "https://api.ocr.space/parse/image",
                headers={"apikey": settings.OCR_SPACE_API_KEY},
                files={"file": (file.filename or "receipt.jpg", file_bytes)},
                data={
                    "language": "eng",
                    "OCREngine": "2",       # Engine 2 is better for receipts
                    "isTable": "true",       # Better table/structured data parsing
                },
            )
            response.raise_for_status()
            ocr_data = response.json()
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"OCR.space API request failed: {exc}",
        )

    # Validate OCR response
    if ocr_data.get("OCRExitCode") != 1 or ocr_data.get("IsErroredOnProcessing"):
        error_msg = "Unknown OCR error"
        parsed = ocr_data.get("ParsedResults", [{}])
        if parsed:
            error_msg = parsed[0].get("ErrorMessage", error_msg)
        raise HTTPException(status_code=422, detail=f"OCR processing failed: {error_msg}")

    # Extract text
    raw_text = ocr_data["ParsedResults"][0].get("ParsedText", "")
    if not raw_text.strip():
        raise HTTPException(status_code=422, detail="OCR returned empty text. Try a clearer image.")

    # Parse consumption values
    scan_type, parsed_value, parsed_unit = _extract_consumption(raw_text)
    if scan_type is None or parsed_value is None:
        raise HTTPException(
            status_code=422,
            detail=(
                "Could not extract consumption data from the receipt. "
                "Ensure the image clearly shows usage values (kWh, therms, gallons, liters)."
            ),
        )

    # Calculate carbon emissions
    emission_factor = UTILITY_EMISSION_FACTORS[scan_type]
    carbon_kg = parsed_value * emission_factor

    # Store in database
    receipt = ReceiptScan(
        filename=file.filename or "unknown",
        raw_ocr_text=raw_text,
        scan_type=scan_type,
        parsed_value=parsed_value,
        parsed_unit=parsed_unit,
        carbon_kg=carbon_kg,
    )
    db.add(receipt)
    await db.commit()
    await db.refresh(receipt)

    # Award points (based on savings below monthly ceiling)
    points = max(0.0, (settings.MONTHLY_EMISSION_CEILING - carbon_kg) * POINTS_PER_KG_SAVED / 100)
    if points > 0:
        reward = RewardPoints(
            source_type="receipt",
            source_id=receipt.id,
            points_earned=points,
        )
        db.add(reward)
        await db.commit()

    return receipt


@router.get("/", response_model=list[ReceiptScanResponse])
async def list_receipts(
    limit: int = 50,
    offset: int = 0,
    db: AsyncSession = Depends(get_db),
):
    """List all receipt scans, ordered by most recent first."""
    result = await db.execute(
        select(ReceiptScan)
        .order_by(ReceiptScan.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return result.scalars().all()


@router.get("/summary")
async def receipt_summary(db: AsyncSession = Depends(get_db)):
    """Aggregate receipt emissions statistics."""
    # Total carbon from receipts
    total_result = await db.execute(
        select(func.coalesce(func.sum(ReceiptScan.carbon_kg), 0.0))
    )
    total_carbon = total_result.scalar()

    # Count by type
    type_result = await db.execute(
        select(
            ReceiptScan.scan_type,
            func.count(ReceiptScan.id),
            func.coalesce(func.sum(ReceiptScan.carbon_kg), 0.0),
        ).group_by(ReceiptScan.scan_type)
    )
    breakdown = [
        {"type": row[0], "count": row[1], "carbon_kg": row[2]}
        for row in type_result.all()
    ]

    # Total scan count
    count_result = await db.execute(select(func.count(ReceiptScan.id)))
    total_scans = count_result.scalar()

    return {
        "total_carbon_kg": total_carbon,
        "total_scans": total_scans,
        "breakdown_by_type": breakdown,
    }

"""Stock-out prediction and reorder quantity router aligned to Inventory Policy v1/v2.

Stock-out date = first day when projected available stock falls below reorder_level,
accounting for forecast demand, reserved stock, and confirmed incoming orders arriving
on their promised_date.
"""
from datetime import timedelta
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
import numpy as np

from app.database import get_db
from app.models.tables import Part, PurchaseOrder, UsageHistory
from app.policy import (
    parse_as_of,
    get_active_inventory_policy,
    get_incoming_supply,
    get_open_breakdown_qty,
    get_min_lead_days,
)
from app.routers.forecast import compute_forecast

router = APIRouter(prefix="/stockout", tags=["Stockout & Reorder"])


def _avg_weekly(part_code: str, db: Session, weeks: int = 12) -> float:
    rows = (
        db.query(UsageHistory)
        .filter(UsageHistory.part_code == part_code)
        .order_by(UsageHistory.week_start.desc())
        .limit(weeks)
        .all()
    )
    if not rows:
        return 0.0
    return float(np.mean([r.qty_used for r in rows]))


def _days_until_below_reorder(
    usable: int,
    reorder_level: int,
    daily_demand: float,
    breakdown_qty: int,
    confirmed_po_arrivals: dict[int, int],
) -> Optional[float]:
    """Simulate day-by-day available stock against reorder_level."""
    stock = float(usable - breakdown_qty)
    if stock < reorder_level:
        return 0.0
    if daily_demand <= 0 and breakdown_qty <= 0:
        return None
    if daily_demand <= 0:
        return 0.0 if stock < reorder_level else None

    for day in range(1, 366):
        stock += confirmed_po_arrivals.get(day, 0)
        prev = stock
        stock -= daily_demand
        if stock < reorder_level:
            # Interpolate fractional day within [day-1, day]
            frac = max(0.0, min(1.0, (prev - reorder_level) / daily_demand))
            return round((day - 1) + frac, 1)
    return None


def compute_stockout(part: Part, db: Session, as_of: Optional[str] = None) -> dict:
    ref_date = parse_as_of(as_of)
    policy = get_active_inventory_policy(ref_date)

    usable = (part.system_qty or 0) - (part.reserved_qty or 0)
    physical_qty = part.physical_qty if part.physical_qty is not None else part.system_qty
    count_mismatch = physical_qty != part.system_qty

    avg_weekly = _avg_weekly(part.part_code, db)
    daily_demand = avg_weekly / 7.0
    supply = get_incoming_supply(part.part_code, db, ref_date, policy.exclude_overdue_incoming)
    confirmed_incoming = supply["confirmed_incoming_qty"]
    overdue_incoming = supply["overdue_incoming_qty"]

    # Map confirmed PO arrivals by day offset from ref_date
    arrivals: dict[int, int] = {}
    for po_id in supply["confirmed_pos"]:
        po = db.query(PurchaseOrder).filter(PurchaseOrder.po_id == po_id).first()
        if po:
            rem = max(0, (po.qty_ordered or 0) - (po.qty_received or 0))
            offset = (po.promised_date - ref_date).days if po.promised_date else 7
            offset = max(0, offset)
            arrivals[offset] = arrivals.get(offset, 0) + rem

    breakdown = get_open_breakdown_qty(part.part_code, db)
    breakdown_qty = breakdown["qty"] if policy.include_open_breakdowns else 0
    lead_days = get_min_lead_days(part.part_code, db) or 0

    try:
        fc = compute_forecast(part.part_code, db, as_of)
    except HTTPException:
        fc = {"has_history": False}
    if fc.get("has_history"):
        routine_30d = float(fc["routine_forecast"]["30d"])
        forecast_30d = float(fc["forecast"]["30d"])
        daily_demand = routine_30d / 30.0
    else:
        routine_30d = 0.0
        forecast_30d = float(breakdown_qty)
        daily_demand = 0.0

    routine_cover_horizon = daily_demand * policy.reorder_cover_days
    forecast_cover_horizon = routine_cover_horizon + breakdown_qty
    lead_time_demand = daily_demand * lead_days + breakdown_qty

    days_to_stockout = _days_until_below_reorder(
        usable=usable,
        reorder_level=part.reorder_level or 0,
        daily_demand=daily_demand,
        breakdown_qty=breakdown_qty,
        confirmed_po_arrivals=arrivals,
    )
    stockout_date = (
        (ref_date + timedelta(days=days_to_stockout)).isoformat()
        if days_to_stockout is not None
        else None
    )

    if policy.version.startswith("v2"):
        reorder_triggered = (usable + confirmed_incoming) < (lead_time_demand + (part.reorder_level or 0))
        suggested_reorder = (
            max(0, round(forecast_cover_horizon + (part.reorder_level or 0) - usable - confirmed_incoming))
            if reorder_triggered or usable < (part.reorder_level or 0)
            else 0
        )
    else:
        reorder_triggered = usable < (part.reorder_level or 0)
        suggested_reorder = (
            max(0, round(forecast_cover_horizon - usable - confirmed_incoming))
            if reorder_triggered
            else 0
        )

    flags: list[str] = []
    if count_mismatch and policy.verify_count_mismatch:
        flags.append(
            f"Physical count mismatch (system {part.system_qty} vs physical {physical_qty}) — verify before ordering."
        )
    if overdue_incoming > 0:
        flags.append(
            f"Overdue PO(s) {', '.join(supply['overdue_pos'])} ({overdue_incoming} units) excluded from confirmed supply."
        )
    if breakdown_qty > 0:
        flags.append(
            f"Includes {breakdown_qty} unit(s) from open breakdown job(s) {', '.join(breakdown['job_ids'])}."
        )

    return {
        "part_code": part.part_code,
        "description": part.description,
        "criticality": part.criticality,
        "system_qty": part.system_qty,
        "physical_qty": physical_qty,
        "count_mismatch": count_mismatch,
        "usable_qty": usable,
        "reserved_qty": part.reserved_qty,
        "open_incoming_qty": supply["open_total_qty"],
        "confirmed_incoming_qty": confirmed_incoming,
        "overdue_incoming_qty": overdue_incoming,
        "overdue_pos": supply["overdue_pos"],
        "confirmed_pos": supply["confirmed_pos"],
        "lead_time_days": lead_days,
        "reorder_level": part.reorder_level,
        "below_reorder_level": usable < (part.reorder_level or 0),
        "reorder_triggered": reorder_triggered,
        "avg_weekly_demand": round(avg_weekly, 2),
        "open_breakdown_qty": breakdown_qty,
        "open_breakdown_jobs": breakdown["job_ids"],
        "forecast_lead_time_demand": round(lead_time_demand, 2),
        "forecast_30d_demand": round(forecast_30d, 2),
        f"forecast_{policy.reorder_cover_days}d_demand": round(forecast_cover_horizon, 2),
        "estimated_stockout_date": stockout_date,
        "days_to_stockout": days_to_stockout,
        "suggested_reorder_qty": suggested_reorder,
        "policy_version": policy.version,
        "policy_file": policy.filename,
        "as_of_date": ref_date.isoformat(),
        "flags": flags,
    }


@router.get("/{part_code}")
def stockout_info(
    part_code: str,
    as_of: Optional[str] = Query(None, description="Reference date YYYY-MM-DD (default 2026-12-22)"),
    db: Session = Depends(get_db),
):
    part = db.query(Part).filter(Part.part_code == part_code).first()
    if not part:
        raise HTTPException(status_code=404, detail="Part not found")
    return compute_stockout(part, db, as_of)

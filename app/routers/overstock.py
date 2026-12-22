"""Over-inventory risk scoring aligned to Inventory Policy v1/v2.

Explains:
  - usage & stock cover (Days Stock Will Last)
  - shelf life (when relevant)
  - criticality & Maintenance Engineer protection rule
  - machine compatibility
  - delivery time & open orders (incl. multiple open orders)
  - obsolescence
"""
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
import numpy as np

from app.database import get_db
from app.models.tables import Part, UsageHistory, Compatibility
from app.policy import (
    parse_as_of,
    get_active_inventory_policy,
    get_incoming_supply,
    get_min_lead_days,
)

router = APIRouter(prefix="/overstock", tags=["Overstock Risk"])


def _avg_weekly(part_code: str, db: Session, weeks: int = 12) -> float:
    rows = (
        db.query(UsageHistory)
        .filter(UsageHistory.part_code == part_code)
        .order_by(UsageHistory.week_start.desc())
        .limit(weeks)
        .all()
    )
    return float(np.mean([r.qty_used for r in rows])) if rows else 0.0


def _score_part(p: Part, db: Session, as_of: Optional[str] = None) -> dict:
    ref_date = parse_as_of(as_of)
    policy = get_active_inventory_policy(ref_date)

    usable = (p.system_qty or 0) - (p.reserved_qty or 0)
    avg_weekly = _avg_weekly(p.part_code, db)
    daily_demand = avg_weekly / 7.0
    supply = get_incoming_supply(p.part_code, db, ref_date, policy.exclude_overdue_incoming)
    incoming_qty = supply["confirmed_incoming_qty"]
    total_qty = usable + incoming_qty
    lead_days = get_min_lead_days(p.part_code, db) or 0

    compat_machines = [
        c.machine_id
        for c in db.query(Compatibility)
        .filter(Compatibility.part_code == p.part_code, Compatibility.status == "CONFIRMED")
        .all()
    ]

    factors: list[str] = []
    controls: list[str] = []
    risk = "LOW"

    if total_qty <= 0:
        factors.append("Zero usable stock and zero confirmed incoming — not overstock")
        factors.append(f"Importance: {p.criticality} · Fits {len(compat_machines)} machine(s) · Delivery time: {lead_days}d")
        return {
            "part_code": p.part_code,
            "description": p.description,
            "criticality": p.criticality,
            "lifecycle_status": p.lifecycle_status,
            "usable_qty": usable,
            "avg_weekly_demand": round(avg_weekly, 2),
            "open_incoming_qty": supply["open_total_qty"],
            "confirmed_incoming_qty": incoming_qty,
            "open_order_count": supply["open_order_count"],
            "lead_time_days": lead_days,
            "compatible_machines": compat_machines,
            "stock_cover_days": 0.0,
            "overstock_risk": "LOW",
            "requires_engineer_review": False,
            "contributing_factors": factors,
            "suggested_controls": ["No excess-stock action needed."],
            "policy_version": policy.version,
        }

    is_obsolete = (p.lifecycle_status or "").lower() == "obsolete"

    if daily_demand <= 0:
        cover_days = None
        if is_obsolete and policy.obsolete_is_high:
            risk = "HIGH"
            factors.append(f"Obsolete / no longer used with {total_qty} units on hand (0 recent usage)")
            controls.append("Freeze purchasing and review obsolete stock for disposal/write-off.")
        else:
            factors.append("No usage over the last 12 weeks with stock on hand (not marked HIGH unless obsolete under policy)")
            controls.append("Review whether demand is expected before ordering more.")
    else:
        cover_days = round(total_qty / daily_demand, 1)
        if is_obsolete and policy.obsolete_is_high:
            risk = "HIGH"
            factors.append(f"Obsolete / no longer used with {total_qty} units on hand ({cover_days} days cover)")
            controls.append("Freeze purchasing and review obsolete stock for reuse or disposal.")
        elif cover_days > policy.excess_high_days:
            risk = "HIGH"
            factors.append(f"Usage {round(avg_weekly, 2)}/wk → {cover_days} days cover (>{policy.excess_high_days}d threshold under {policy.version})")
            controls.append("Pause/reduce future orders and use existing stock first.")
        elif cover_days >= policy.excess_medium_days:
            risk = "MEDIUM"
            factors.append(
                f"Usage {round(avg_weekly, 2)}/wk → {cover_days} days cover ({policy.excess_medium_days}–{policy.excess_high_days}d under {policy.version})"
            )
            controls.append("Review reorder quantities and slow down replenishment.")
        else:
            factors.append(f"Usage {round(avg_weekly, 2)}/wk → {cover_days} days cover (<{policy.excess_medium_days}d under {policy.version})")

    if supply["open_order_count"] > 1:
        factors.append(f"Multiple open orders ({supply['open_order_count']}) totalling {supply['open_total_qty']} units")
        controls.append("Review/consolidate open purchase orders to prevent surplus.")
    elif incoming_qty > 0:
        factors.append(f"Open incoming orders: {incoming_qty} units")
        if cover_days is None or cover_days >= policy.excess_medium_days:
            controls.append("Review open POs — defer or reduce if supplier allows.")
    else:
        factors.append("Open incoming orders: 0 units")

    if p.shelf_life_months:
        if cover_days is not None and cover_days > p.shelf_life_months * 30:
            risk = "HIGH"
            factors.append(f"Shelf life ({p.shelf_life_months} months) shorter than stock cover ({cover_days} days) — expiry risk")
            controls.append("Use FIFO and check usage on other compatible machines before expiry.")
        else:
            factors.append(f"Shelf life: {p.shelf_life_months} months")

    if p.criticality == "LOW" and (cover_days is None or cover_days > 60) and risk == "LOW":
        risk = "MEDIUM"
        factors.append("Low criticality part with >60 days cover")
        controls.append("Keep stock lean for low-criticality items.")

    requires_engineer_review = False
    if (
        policy.protect_high_criticality_low_use
        and p.criticality == "HIGH"
        and avg_weekly < 0.2
        and not is_obsolete
    ):
        requires_engineer_review = True
        factors.append("HIGH criticality low-use insurance spare — do not reduce without Maintenance Engineer review")
        controls.append("Escalate to Maintenance Engineer before reducing stock.")
    else:
        factors.append(
            f"Criticality: {p.criticality} · Fits {len(compat_machines)} machine(s) ({', '.join(compat_machines) or 'none'}) · Delivery time: {lead_days}d"
        )

    if lead_days >= 14 and risk in ("HIGH", "MEDIUM"):
        factors.append(f"Long delivery time ({lead_days} days) increases buffer holding")

    if len(compat_machines) > 1 and risk in ("HIGH", "MEDIUM"):
        controls.append(f"Check consumption across compatible machines: {', '.join(compat_machines)}.")
    elif not controls:
        controls.append("Stock cover within policy limits; continue routine monitoring.")

    return {
        "part_code": p.part_code,
        "description": p.description,
        "criticality": p.criticality,
        "lifecycle_status": p.lifecycle_status,
        "usable_qty": usable,
        "avg_weekly_demand": round(avg_weekly, 2),
        "open_incoming_qty": supply["open_total_qty"],
        "confirmed_incoming_qty": incoming_qty,
        "open_order_count": supply["open_order_count"],
        "lead_time_days": lead_days,
        "compatible_machines": compat_machines,
        "stock_cover_days": cover_days,
        "overstock_risk": risk,
        "requires_engineer_review": requires_engineer_review,
        "contributing_factors": factors,
        "suggested_controls": controls,
        "policy_version": policy.version,
    }


@router.get("/")
def overstock_all(
    as_of: Optional[str] = Query(None, description="Reference date YYYY-MM-DD (default 2026-12-22)"),
    db: Session = Depends(get_db),
):
    parts = db.query(Part).all()
    result = [_score_part(p, db, as_of) for p in parts]
    result.sort(key=lambda x: ["LOW", "MEDIUM", "HIGH"].index(x["overstock_risk"]), reverse=True)
    return result


@router.get("/{part_code}")
def overstock_part(
    part_code: str,
    as_of: Optional[str] = Query(None, description="Reference date YYYY-MM-DD (default 2026-12-22)"),
    db: Session = Depends(get_db),
):
    p = db.query(Part).filter(Part.part_code == part_code).first()
    if not p:
        raise HTTPException(status_code=404, detail="Part not found")
    return _score_part(p, db, as_of)

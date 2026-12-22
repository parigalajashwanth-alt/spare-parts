"""What-if analysis aligned to Inventory Policy v1/v2.

Change demand multiplier, lead time, or order quantity and inspect impact
on stock-out date, excess-stock risk, and estimated cost.
"""
from datetime import timedelta
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
import numpy as np

from app.database import get_db
from app.models.tables import Part, UsageHistory, SupplierPart
from app.policy import (
    parse_as_of,
    get_active_inventory_policy,
    get_incoming_supply,
    get_open_breakdown_qty,
)

router = APIRouter(prefix="/whatif", tags=["What-If Analysis"])


class WhatIfRequest(BaseModel):
    part_code: str = Field(..., min_length=1)
    demand_multiplier: float = Field(1.0, gt=0, le=20)
    lead_time_days: Optional[int] = Field(None, ge=0, le=365)
    order_qty: Optional[int] = Field(None, ge=0, le=100000)


def _avg_weekly(part_code: str, db: Session, weeks: int = 12) -> float:
    rows = (
        db.query(UsageHistory)
        .filter(UsageHistory.part_code == part_code)
        .order_by(UsageHistory.week_start.desc())
        .limit(weeks)
        .all()
    )
    return float(np.mean([r.qty_used for r in rows])) if rows else 0.0


@router.post("/{part_code}")
def whatif_analysis(
    part_code: str,
    req: WhatIfRequest,
    as_of: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    part = db.query(Part).filter(Part.part_code == part_code).first()
    if not part:
        raise HTTPException(status_code=404, detail="Part not found")

    ref_date = parse_as_of(as_of)
    policy = get_active_inventory_policy(ref_date)

    usable = (part.system_qty or 0) - (part.reserved_qty or 0)
    avg_weekly = _avg_weekly(part_code, db)
    breakdown = get_open_breakdown_qty(part_code, db)
    breakdown_qty = breakdown["qty"] if policy.include_open_breakdowns else 0

    supply = get_incoming_supply(part_code, db, ref_date, policy.exclude_overdue_incoming)
    incoming = supply["confirmed_incoming_qty"]

    baseline_demand = avg_weekly * (30.0 / 7.0) + breakdown_qty
    new_weekly = avg_weekly * req.demand_multiplier
    new_demand = new_weekly * (30.0 / 7.0) + breakdown_qty

    if new_weekly <= 0:
        days_to_stockout = None
        stockout_date = None
    else:
        eff_usable = usable - breakdown_qty
        if eff_usable <= 0:
            days_to_stockout = 0.0
            stockout_date = ref_date.isoformat()
        else:
            days = (eff_usable / new_weekly) * 7.0
            days_to_stockout = round(days, 1)
            stockout_date = (ref_date + timedelta(days=days)).isoformat()

    sp = db.query(SupplierPart).filter(SupplierPart.part_code == part_code).first()
    base_lead_days = sp.quoted_lead_days if sp and sp.quoted_lead_days is not None else 7
    lead_days = req.lead_time_days if req.lead_time_days is not None else base_lead_days

    cover_factor = policy.reorder_cover_days / 7.0
    base_target = avg_weekly * cover_factor + breakdown_qty + ((part.reorder_level or 0) if policy.version.startswith("v2") else 0)
    new_target = new_weekly * cover_factor + breakdown_qty + ((part.reorder_level or 0) if policy.version.startswith("v2") else 0)

    baseline_suggested_reorder = max(0, round(base_target - usable - incoming))
    suggested_reorder = max(0, round(new_target - usable - incoming))
    final_order_qty = req.order_qty if req.order_qty is not None else suggested_reorder

    unit_price = sp.current_price_inr if sp and sp.current_price_inr is not None else (part.unit_price_inr or 0)
    baseline_cost = baseline_suggested_reorder * unit_price
    new_cost = final_order_qty * unit_price

    safety_stock = round((new_weekly * (lead_days + 7)) / 7.0)
    total_projected = usable + incoming + final_order_qty
    projected_cover_days = round(total_projected / (new_weekly / 7.0), 1) if new_weekly > 0 else None

    if projected_cover_days is not None and projected_cover_days > policy.excess_high_days:
        excess_risk = "HIGH"
    elif projected_cover_days is not None and projected_cover_days >= policy.excess_medium_days:
        excess_risk = "MEDIUM"
    else:
        excess_risk = "LOW"

    stockout_risk = "HIGH" if (days_to_stockout is not None and days_to_stockout <= lead_days) else ("MEDIUM" if (days_to_stockout is not None and days_to_stockout <= 30) else "LOW")

    return {
        "part_code": part_code,
        "description": part.description,
        "policy_version": policy.version,
        "as_of_date": ref_date.isoformat(),
        "scenario": {
            "demand_multiplier": req.demand_multiplier,
            "lead_time_days": lead_days,
            "order_qty": final_order_qty,
        },
        "baseline": {
            "avg_weekly_demand": round(avg_weekly, 2),
            "30d_forecast": round(baseline_demand, 2),
            "suggested_reorder_qty": baseline_suggested_reorder,
            "reorder_cost_inr": round(baseline_cost, 2),
        },
        "forecast": {
            "avg_weekly_demand": round(new_weekly, 2),
            "30d_forecast": round(new_demand, 2),
            "open_breakdown_qty": breakdown_qty,
            "usable_qty_today": usable,
            "confirmed_incoming_qty": incoming,
            "overdue_excluded_qty": supply["overdue_incoming_qty"],
            "safety_stock_recommended": safety_stock,
            "total_stock_needed": total_projected,
            "projected_cover_days": projected_cover_days,
        },
        "impact": {
            "estimated_stockout_date": stockout_date,
            "days_to_stockout": days_to_stockout,
            "stockout_risk": stockout_risk,
            "excess_stock_risk": excess_risk,
            "order_qty_change": final_order_qty - baseline_suggested_reorder,
            "cost_change_inr": round(new_cost - baseline_cost, 2),
            "cost_new_inr": round(new_cost, 2),
        },
    }

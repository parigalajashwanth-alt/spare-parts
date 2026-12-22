"""Dashboard summary aligned to Inventory Policy v1/v2.

Returns KPI counts, confirmed vs draft spend in INR, parts nearing stock-out,
overstock health summary, stock trend series, and active policy metadata.
"""
from typing import Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from sqlalchemy import func

from app.database import get_db
from app.models.tables import Part, PurchaseOrder, SupplierPart, UsageHistory
from app.policy import parse_as_of, get_active_inventory_policy, policy_to_dict
from app.routers.stockout import compute_stockout
from app.routers.overstock import _score_part

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


def _order_value_inr(o: PurchaseOrder, db: Session) -> float:
    sp = (
        db.query(SupplierPart)
        .filter(SupplierPart.supplier_id == o.supplier_id, SupplierPart.part_code == o.part_code)
        .first()
    )
    if sp and sp.current_price_inr is not None:
        unit = sp.current_price_inr
        if o.order_type == "urgent" and sp.urgent_extra_cost_per_unit_inr:
            unit += sp.urgent_extra_cost_per_unit_inr
        return float(unit) * (o.qty_ordered or 0)
    part = db.query(Part).filter(Part.part_code == o.part_code).first()
    return float((part.unit_price_inr if part and part.unit_price_inr else 0)) * (o.qty_ordered or 0)


@router.get("/")
def dashboard_summary(
    as_of: Optional[str] = Query(None, description="Reference date YYYY-MM-DD (default 2026-12-22)"),
    db: Session = Depends(get_db),
):
    ref_date = parse_as_of(as_of)
    policy = get_active_inventory_policy(ref_date)

    parts = db.query(Part).all()
    at_risk = []
    overstock_counts = {"HIGH": 0, "MEDIUM": 0, "LOW": 0}
    total_stock_units = 0
    low_stock_count = 0

    for p in parts:
        total_stock_units += p.system_qty or 0
        s = compute_stockout(p, db, as_of)
        ov = _score_part(p, db, as_of)
        overstock_counts[ov["overstock_risk"]] += 1

        # Exclude unconfirmed substitute with zero stock and zero usage from stock-out emergencies
        is_unused_sub = s["usable_qty"] == 0 and s["avg_weekly_demand"] == 0 and s["open_breakdown_qty"] == 0 and p.reorder_level == 0
        if is_unused_sub:
            continue

        near_stockout = s["days_to_stockout"] is not None and s["days_to_stockout"] <= 30
        if s["reorder_triggered"] or s["below_reorder_level"] or near_stockout:
            low_stock_count += 1
            priority = "URGENT" if (s["open_breakdown_qty"] > 0 or (s["days_to_stockout"] is not None and s["days_to_stockout"] <= (s["lead_time_days"] or 7))) else "ROUTINE"
            at_risk.append({
                "part_code": p.part_code,
                "description": p.description,
                "criticality": p.criticality,
                "usable_qty": s["usable_qty"],
                "reserved_qty": s["reserved_qty"],
                "reorder_level": s["reorder_level"],
                "days_to_stockout": s["days_to_stockout"],
                "estimated_stockout_date": s["estimated_stockout_date"],
                "forecast_30d_demand": s["forecast_30d_demand"],
                "suggested_reorder_qty": s["suggested_reorder_qty"],
                "supplier_lead_days": s["lead_time_days"],
                "open_incoming_qty": s["open_incoming_qty"],
                "confirmed_incoming_qty": s["confirmed_incoming_qty"],
                "overdue_incoming_qty": s["overdue_incoming_qty"],
                "open_breakdown_qty": s["open_breakdown_qty"],
                "avg_weekly_demand": s["avg_weekly_demand"],
                "count_mismatch": s["count_mismatch"],
                "overstock_risk": ov["overstock_risk"],
                "action_priority": priority,
                "flags": s["flags"],
            })

    at_risk.sort(key=lambda x: (
        0 if x["action_priority"] == "URGENT" else 1,
        x["days_to_stockout"] if x["days_to_stockout"] is not None else 999,
    ))

    # Spend & order counts derived directly from DB rows (no invented values)
    all_orders = db.query(PurchaseOrder).all()
    confirmed_spend = 0.0
    draft_spend = 0.0
    pending_count = 0
    open_orders_count = 0
    overdue_orders_count = 0

    for o in all_orders:
        val = _order_value_inr(o, db)
        if o.status in ("received", "closed_short", "open"):
            confirmed_spend += val
        elif o.status in ("draft", "pending_approval"):
            draft_spend += val
            pending_count += 1
        if o.status == "open":
            open_orders_count += 1
            if o.promised_date and o.promised_date < ref_date:
                overdue_orders_count += 1

    # Stock usage trend (last 12 weeks summed across all parts)
    trend_rows = (
        db.query(UsageHistory.week_start, func.sum(UsageHistory.qty_used).label("total_used"))
        .group_by(UsageHistory.week_start)
        .order_by(UsageHistory.week_start.desc())
        .limit(12)
        .all()
    )
    usage_trend = [
        {"week_start": r.week_start.isoformat(), "qty_used": int(r.total_used or 0)}
        for r in reversed(trend_rows)
    ]

    # Inventory health distribution across active/all parts
    healthy_count = sum(1 for p in parts if (p.system_qty - p.reserved_qty) > (p.reorder_level or 0) and p.lifecycle_status == "active")
    critical_count = sum(1 for a in at_risk if a["action_priority"] == "URGENT")
    moderate_count = max(0, len(parts) - healthy_count - critical_count)

    return {
        "as_of_date": ref_date.isoformat(),
        "policy": policy_to_dict(policy),
        "total_parts": len(parts),
        "total_stock_units": total_stock_units,
        "low_stock_items": low_stock_count,
        "parts_at_risk": at_risk,
        "pending_approval_orders": pending_count,
        "open_orders": open_orders_count,
        "overdue_orders": overdue_orders_count,
        "spend_summary": {
            "confirmed_spend_inr": round(confirmed_spend, 2),
            "draft_spend_inr": round(draft_spend, 2),
            "total_spend_inr": round(confirmed_spend + draft_spend, 2),
        },
        "overstock_summary": overstock_counts,
        "inventory_health": {
            "healthy": healthy_count,
            "moderate": moderate_count,
            "critical": critical_count,
        },
        "usage_trend": usage_trend,
    }

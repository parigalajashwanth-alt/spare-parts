"""Supplier performance: actual vs promised/quoted lead time, delays, price rises, fulfillment."""
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
import numpy as np

from app.database import get_db
from app.models.tables import Supplier, SupplierPart, PurchaseOrder, Compatibility
from app.policy import parse_as_of, PRICE_RISE_ALERT_PCT

router = APIRouter(prefix="/suppliers", tags=["Supplier Performance"])

SUPPLIER_TERMS_NOTES = {
    "S01": "Payment 30 days. Defective parts returned within 15 days. Preferred for routine orders.",
    "S02": "Payment on delivery. Return and warranty terms NOT provided — refer to Purchase Manager.",
}


@router.get("/")
def list_suppliers(db: Session = Depends(get_db)):
    suppliers = db.query(Supplier).all()
    return [
        {
            "supplier_id": s.supplier_id,
            "name": s.name,
            "email": s.contact_email,
            "terms_note": SUPPLIER_TERMS_NOTES.get(s.supplier_id, "Terms not documented."),
            "terms_missing": s.supplier_id == "S02",
        }
        for s in suppliers
    ]


@router.get("/{supplier_id}/performance")
def supplier_performance(
    supplier_id: str,
    as_of: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    supplier = db.query(Supplier).filter(Supplier.supplier_id == supplier_id).first()
    if not supplier:
        raise HTTPException(status_code=404, detail="Supplier not found")

    ref_date = parse_as_of(as_of)
    orders = db.query(PurchaseOrder).filter(PurchaseOrder.supplier_id == supplier_id).all()
    completed = [o for o in orders if o.status in ("received", "closed_short")]
    open_orders = [o for o in orders if o.status == "open"]
    overdue_open = [o for o in open_orders if o.promised_date and o.promised_date < ref_date]

    fulfilled = [o for o in completed if o.status == "received" and o.qty_received == o.qty_ordered]
    fulfillment_rate = (len(fulfilled) / len(completed) * 100) if completed else 0.0

    lead_times = []
    promised_leads = []
    delays = []
    for o in completed:
        if o.actual_date and o.order_date:
            lead_times.append((o.actual_date - o.order_date).days)
        if o.promised_date and o.order_date:
            promised_leads.append((o.promised_date - o.order_date).days)
        if o.actual_date and o.promised_date:
            delays.append((o.actual_date - o.promised_date).days)

    on_time = sum(1 for d in delays if d <= 0)
    on_time_rate = (on_time / len(delays) * 100) if delays else 0.0

    supplier_parts = db.query(SupplierPart).filter(SupplierPart.supplier_id == supplier_id).all()
    price_changes = []
    price_alerts = []
    for sp in supplier_parts:
        if sp.previous_price_inr and sp.current_price_inr:
            pct = ((sp.current_price_inr - sp.previous_price_inr) / sp.previous_price_inr) * 100
            price_changes.append(pct)
            if pct > PRICE_RISE_ALERT_PCT:
                price_alerts.append({
                    "part_code": sp.part_code,
                    "previous_price_inr": sp.previous_price_inr,
                    "current_price_inr": sp.current_price_inr,
                    "price_change_pct": round(pct, 1),
                    "reason": f"Price rose +{pct:.1f}% (>{PRICE_RISE_ALERT_PCT:.0f}% threshold) — Purchase Manager review required",
                })

    avg_lead_time = round(float(np.mean(lead_times)), 1) if lead_times else None
    avg_promised_lead = round(float(np.mean(promised_leads)), 1) if promised_leads else None
    lead_variance = round(float(np.std(lead_times)), 1) if lead_times else None
    avg_delay = round(float(np.mean([max(0, d) for d in delays])), 1) if delays else None
    max_delay = max([max(0, d) for d in delays]) if delays else 0
    avg_price_change = round(float(np.mean(price_changes)), 2) if price_changes else 0.0
    quality_score = round((fulfillment_rate + on_time_rate) / 2, 1) if completed else None

    return {
        "supplier_id": supplier_id,
        "name": supplier.name,
        "email": supplier.contact_email,
        "terms_note": SUPPLIER_TERMS_NOTES.get(supplier_id, "Terms not documented."),
        "terms_missing": supplier_id == "S02",
        "metrics": {
            "total_orders": len(orders),
            "completed_orders": len(completed),
            "open_orders": len(open_orders),
            "overdue_open_orders": len(overdue_open),
            "fulfilled_orders": len(fulfilled),
            "fulfillment_rate": round(fulfillment_rate, 1),
            "on_time_delivery_rate": round(on_time_rate, 1),
            "avg_lead_time_days": avg_lead_time,
            "avg_promised_lead_days": avg_promised_lead,
            "lead_time_variance_days": lead_variance,
            "avg_delay_days": avg_delay,
            "max_delay_days": max_delay,
            "price_increase_pct": avg_price_change,
            "quality_score": quality_score,
        },
        "price_alerts": price_alerts,
        "parts_supplied": len(supplier_parts),
    }


@router.get("/{supplier_id}/parts")
def supplier_parts(supplier_id: str, db: Session = Depends(get_db)):
    rows = db.query(SupplierPart).filter(SupplierPart.supplier_id == supplier_id).all()
    out = []
    for r in rows:
        pct = (
            ((r.current_price_inr - r.previous_price_inr) / r.previous_price_inr * 100)
            if r.previous_price_inr and r.current_price_inr is not None
            else 0.0
        )
        out.append({
            "part_code": r.part_code,
            "supplier_part_code": r.supplier_part_code,
            "previous_price_inr": r.previous_price_inr,
            "current_price_inr": r.current_price_inr,
            "price_change_pct": round(pct, 1),
            "price_alert": pct > PRICE_RISE_ALERT_PCT,
            "quoted_lead_days": r.quoted_lead_days,
            "urgent_delivery_days": r.urgent_delivery_days,
            "urgent_extra_cost_per_unit_inr": r.urgent_extra_cost_per_unit_inr,
        })
    return out


@router.get("/{supplier_id}/orders")
def supplier_orders(supplier_id: str, db: Session = Depends(get_db)):
    orders = (
        db.query(PurchaseOrder)
        .filter(PurchaseOrder.supplier_id == supplier_id)
        .order_by(PurchaseOrder.order_date.desc())
        .all()
    )
    return [
        {
            "po_id": o.po_id,
            "part_code": o.part_code,
            "qty_ordered": o.qty_ordered,
            "qty_received": o.qty_received,
            "order_date": o.order_date.isoformat() if o.order_date else None,
            "promised_date": o.promised_date.isoformat() if o.promised_date else None,
            "actual_date": o.actual_date.isoformat() if o.actual_date else None,
            "status": o.status,
            "order_type": o.order_type,
            "days_late": (o.actual_date - o.promised_date).days
            if o.actual_date and o.promised_date
            else None,
        }
        for o in orders
    ]


@router.get("/compare")
def compare_suppliers_for_part(part_code: str, db: Session = Depends(get_db)):
    supplier_parts = db.query(SupplierPart).filter(SupplierPart.part_code == part_code).all()
    if not supplier_parts:
        raise HTTPException(status_code=404, detail="No suppliers for this part")

    compat_rows = db.query(Compatibility).filter(Compatibility.part_code == part_code).all()
    compat_status = [
        {"machine_id": c.machine_id, "status": c.status, "substitute_for": c.substitute_for}
        for c in compat_rows
    ]

    comparisons = []
    for sp in supplier_parts:
        supplier = db.query(Supplier).filter(Supplier.supplier_id == sp.supplier_id).first()
        orders = db.query(PurchaseOrder).filter(
            PurchaseOrder.supplier_id == sp.supplier_id,
            PurchaseOrder.part_code == part_code,
            PurchaseOrder.status.in_(["received", "closed_short"]),
        ).all()
        fulfilled = sum(1 for o in orders if o.status == "received" and o.qty_received == o.qty_ordered)
        fulfillment_rate = (fulfilled / len(orders) * 100) if orders else None
        pct = (
            ((sp.current_price_inr - sp.previous_price_inr) / sp.previous_price_inr * 100)
            if sp.previous_price_inr and sp.current_price_inr is not None
            else 0.0
        )

        comparisons.append({
            "supplier_id": sp.supplier_id,
            "supplier_name": supplier.name if supplier else "Unknown",
            "supplier_part_code": sp.supplier_part_code,
            "current_price_inr": sp.current_price_inr,
            "previous_price_inr": sp.previous_price_inr,
            "price_change_pct": round(pct, 1),
            "price_alert": pct > PRICE_RISE_ALERT_PCT,
            "quoted_lead_days": sp.quoted_lead_days,
            "urgent_delivery_days": sp.urgent_delivery_days,
            "urgent_extra_cost_per_unit_inr": sp.urgent_extra_cost_per_unit_inr,
            "fulfillment_rate": round(fulfillment_rate, 1) if fulfillment_rate is not None else None,
            "orders_completed": len(orders),
            "terms_missing": sp.supplier_id == "S02",
        })

    comparisons.sort(key=lambda x: x["current_price_inr"] or float("inf"))
    return {
        "part_code": part_code,
        "compatibility": compat_status,
        "supplier_options": comparisons,
    }

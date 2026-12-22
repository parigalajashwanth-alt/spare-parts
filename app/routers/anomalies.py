"""Anomaly detection router.

Detects:
  - Usage spikes
  - Duplicate part records (BLT-A42 / BLT-A-42)
  - Unusual stock changes & physical count mismatches (SEL-08 -18, FLT-25)
  - Abnormal supplier price rises >25% (S02 BLT-A42 +45.1%)
  - Repeated emergency/urgent purchases (SNS-02)
  - Overdue open purchase orders (PO02 FLT-10)
"""
from collections import defaultdict
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
import numpy as np

from app.database import get_db
from app.models.tables import Part, PurchaseOrder, StockMovement, SupplierPart, UsageHistory
from app.policy import parse_as_of, PRICE_RISE_ALERT_PCT

router = APIRouter(prefix="/anomalies", tags=["Anomaly Detection"])


def detect_anomalies(db: Session, as_of: Optional[str] = None) -> list[dict]:
    ref_date = parse_as_of(as_of)
    anomalies: list[dict] = []

    # 1. Duplicate part records (shared supplier_part_code or normalized code)
    parts = db.query(Part).all()
    norm_groups: dict[str, list[Part]] = defaultdict(list)
    for p in parts:
        key = (p.part_code or "").lower().replace("-", "").replace("_", "").replace(" ", "")
        norm_groups[key].append(p)
    for key, group in norm_groups.items():
        if len(group) > 1:
            codes = [p.part_code for p in group]
            anomalies.append({
                "id": f"dup-code-{key}",
                "category": "DUPLICATE_PART",
                "severity": "HIGH",
                "part_code": ", ".join(codes),
                "summary": f"Possible duplicate part codes: {' & '.join(codes)}",
                "evidence": f"Normalized codes match ('{key}').",
                "fact_label": "CONFIRMED FACT",
                "recommended_action": "Merge/reconcile stock and deactivate duplicate record after store verification.",
            })

    sp_code_groups: dict[str, set[str]] = defaultdict(set)
    for sp in db.query(SupplierPart).all():
        if sp.supplier_part_code:
            sp_code_groups[f"{sp.supplier_id}:{sp.supplier_part_code}"].add(sp.part_code)
    for sp_key, p_codes in sp_code_groups.items():
        if len(p_codes) > 1:
            ordered = sorted(p_codes)
            anomalies.append({
                "id": f"dup-sp-{sp_key}",
                "category": "DUPLICATE_PART",
                "severity": "HIGH",
                "part_code": ", ".join(ordered),
                "summary": f"Shared supplier part code ({sp_key}) mapped to {' & '.join(ordered)}",
                "evidence": "Multiple internal part codes reference the same supplier SKU.",
                "fact_label": "CONFIRMED FACT",
                "recommended_action": "Verify whether these are duplicates before ordering separately.",
            })

    # 2. Physical count mismatches
    for p in parts:
        phys = p.physical_qty if p.physical_qty is not None else p.system_qty
        if phys != p.system_qty:
            anomalies.append({
                "id": f"mismatch-{p.part_code}",
                "category": "COUNT_MISMATCH",
                "severity": "HIGH",
                "part_code": p.part_code,
                "summary": f"Physical count mismatch on {p.part_code}: system {p.system_qty} vs physical {phys}",
                "evidence": f"Discrepancy of {phys - p.system_qty} unit(s).",
                "fact_label": "CONFIRMED FACT",
                "recommended_action": "Verify physical bin count and approve adjustment before ordering (Policy v2).",
            })

    # 3. Unusual stock movements (unexplained or cycle-count shortfalls)
    for m in db.query(StockMovement).all():
        reason_l = (m.reason or "").lower()
        if "unexplained" in reason_l or "shortfall" in reason_l or abs(m.qty or 0) >= 15 and (m.qty or 0) < 0:
            anomalies.append({
                "id": f"mov-{m.id}",
                "category": "UNUSUAL_STOCK_CHANGE",
                "severity": "HIGH" if "unexplained" in reason_l else "MEDIUM",
                "part_code": m.part_code,
                "summary": f"Unusual stock movement on {m.part_code}: {m.qty} units ({m.reason})",
                "evidence": f"Date: {m.date.isoformat() if m.date else 'N/A'}",
                "fact_label": "CONFIRMED FACT",
                "recommended_action": "Audit issue logs and require store supervisor sign-off.",
            })

    # 4. Abnormal price rises (>25%)
    for sp in db.query(SupplierPart).all():
        if sp.previous_price_inr and sp.current_price_inr is not None:
            pct = ((sp.current_price_inr - sp.previous_price_inr) / sp.previous_price_inr) * 100
            if pct > PRICE_RISE_ALERT_PCT:
                anomalies.append({
                    "id": f"price-{sp.supplier_id}-{sp.part_code}",
                    "category": "ABNORMAL_PRICE",
                    "severity": "HIGH",
                    "part_code": sp.part_code,
                    "summary": f"{sp.supplier_id} raised {sp.part_code} price by +{pct:.1f}% (₹{sp.previous_price_inr} → ₹{sp.current_price_inr})",
                    "evidence": f"Exceeds {PRICE_RISE_ALERT_PCT:.0f}% rule in supplier_purchase_rules.md.",
                    "fact_label": "CONFIRMED FACT",
                    "recommended_action": "Hold order and escalate to Purchase Manager for price review.",
                })

    # 5. Repeated emergency/urgent purchases (>= 2 urgent POs for same part)
    urgent_by_part: dict[str, list[PurchaseOrder]] = defaultdict(list)
    for po in db.query(PurchaseOrder).filter(PurchaseOrder.order_type == "urgent").all():
        urgent_by_part[po.part_code].append(po)
    for p_code, pos in urgent_by_part.items():
        if len(pos) >= 2:
            po_ids = ", ".join(sorted(p.po_id for p in pos))
            anomalies.append({
                "id": f"urgent-repeat-{p_code}",
                "category": "REPEATED_EMERGENCY_PO",
                "severity": "MEDIUM",
                "part_code": p_code,
                "summary": f"{len(pos)} urgent purchases for {p_code} ({po_ids})",
                "evidence": f"Repeated emergency orders incur expedite surcharges.",
                "fact_label": "CONFIRMED FACT",
                "recommended_action": "Review reorder level / safety stock and investigate root failure cause.",
            })

    # 6. Overdue open POs
    for po in db.query(PurchaseOrder).filter(PurchaseOrder.status == "open").all():
        if po.promised_date and po.promised_date < ref_date:
            late_days = (ref_date - po.promised_date).days
            anomalies.append({
                "id": f"overdue-{po.po_id}",
                "category": "OVERDUE_PO",
                "severity": "HIGH",
                "part_code": po.part_code,
                "summary": f"Overdue PO {po.po_id} for {po.part_code} ({po.qty_ordered} units) — {late_days}d past promised date",
                "evidence": f"Promised {po.promised_date.isoformat()}, reference date {ref_date.isoformat()}. Excluded from confirmed supply.",
                "fact_label": "CONFIRMED FACT",
                "recommended_action": "Follow up with supplier for revised ETA before counting as incoming stock.",
            })

    # 7. Usage spikes (mean + 2*std or breakdown spikes >= 4)
    usage_by_part: dict[str, list[UsageHistory]] = defaultdict(list)
    for u in db.query(UsageHistory).all():
        usage_by_part[u.part_code].append(u)
    for p_code, rows in usage_by_part.items():
        vals = [r.qty_used for r in rows]
        if len(vals) < 4:
            continue
        mean = float(np.mean(vals))
        std = float(np.std(vals))
        thresh = max(mean + 2.5 * std, mean * 2.5, 4.0)
        spikes = [r for r in rows if r.qty_used > thresh]
        if spikes:
            top = sorted(spikes, key=lambda r: r.qty_used, reverse=True)[0]
            anomalies.append({
                "id": f"spike-{p_code}",
                "category": "USAGE_SPIKE",
                "severity": "MEDIUM",
                "part_code": p_code,
                "summary": f"Usage spike on {p_code}: {top.qty_used} units/wk (avg {mean:.2f})",
                "evidence": f"{len(spikes)} spike week(s); peak on {top.week_start.isoformat()} ({top.usage_type}).",
                "fact_label": "CONFIRMED FACT",
                "recommended_action": "Verify whether spike was one-off breakdown or rising trend before adjusting reorder.",
            })

    anomalies.sort(key=lambda x: {"HIGH": 0, "MEDIUM": 1, "LOW": 2}.get(x["severity"], 3))
    return anomalies


@router.get("/")
def list_anomalies(
    as_of: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    items = detect_anomalies(db, as_of)
    by_cat: dict[str, int] = defaultdict(int)
    for it in items:
        by_cat[it["category"]] += 1
    return {
        "as_of_date": parse_as_of(as_of).isoformat(),
        "total": len(items),
        "high_severity": sum(1 for i in items if i["severity"] == "HIGH"),
        "by_category": dict(by_cat),
        "anomalies": items,
    }

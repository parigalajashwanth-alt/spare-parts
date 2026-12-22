"""Real-data notifications aggregated from stock-outs, pending POs, and anomalies."""
from typing import Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.tables import PurchaseOrder
from app.policy import parse_as_of
from app.routers.anomalies import detect_anomalies
from app.routers.dashboard import dashboard_summary

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get("/")
def get_notifications(
    as_of: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    ref_date = parse_as_of(as_of)
    dash = dashboard_summary(as_of=as_of, db=db)
    anoms = detect_anomalies(db=db, as_of=as_of)
    alerts: list[dict] = []

    for part in dash["parts_at_risk"]:
        if part["action_priority"] == "URGENT":
            alerts.append({
                "id": f"urgent-{part['part_code']}",
                "type": "STOCKOUT_URGENT",
                "severity": "HIGH",
                "title": f"Urgent: {part['part_code']} at risk",
                "message": (
                    f"Usable {part['usable_qty']}, stock-out in {part['days_to_stockout']}d"
                    + (f", +{part['open_breakdown_qty']} breakdown job(s)" if part["open_breakdown_qty"] > 0 else "")
                    + f". Suggested reorder: {part['suggested_reorder_qty']}."
                ),
                "part_code": part["part_code"],
            })

    pending_pos = db.query(PurchaseOrder).filter(PurchaseOrder.status.in_(["pending_approval", "draft"])).all()
    for po in pending_pos:
        alerts.append({
            "id": f"approval-{po.po_id}",
            "type": "APPROVAL_PENDING",
            "severity": "MEDIUM",
            "title": f"Approval needed: {po.po_id}",
            "message": f"{po.part_code} × {po.qty_ordered} ({po.order_type}) awaiting human review.",
            "part_code": po.part_code,
        })

    for a in anoms:
        if a["severity"] == "HIGH":
            alerts.append({
                "id": a["id"],
                "type": a["category"],
                "severity": "HIGH",
                "title": a["category"].replace("_", " ").title(),
                "message": a["summary"],
                "part_code": a["part_code"],
            })

    return {
        "as_of_date": ref_date.isoformat(),
        "count": len(alerts),
        "alerts": alerts[:25],
    }

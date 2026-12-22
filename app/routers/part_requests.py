"""Part Request workflow: Requesters submit part requests; Store Officer or Purchase Manager reviews and creates draft POs."""
from datetime import date
import re
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models.tables import AuditLog, Machine, Part, PartRequest, PurchaseOrder, SupplierPart, User
from app.policy import PRICE_RISE_ALERT_PCT, get_required_approvers
from app.routers.orders import _compatibility_check, _next_po_id

router = APIRouter(prefix="/part-requests", tags=["Part Requests"])

REQUEST_REVIEW_ROLES = {"Store Officer", "Purchase Manager"}


class CreatePartRequestBody(BaseModel):
    part_code: str = Field(..., min_length=1)
    machine_id: str = Field(..., min_length=1)
    qty: int = Field(..., gt=0, le=100000)
    needed_by_date: str = Field(..., min_length=8)
    reason: str = Field(..., min_length=2, max_length=1000)


class CreateDraftFromRequestBody(BaseModel):
    supplier_id: str = Field(..., min_length=1)
    qty: Optional[int] = Field(None, gt=0, le=100000)
    order_type: Literal["routine", "urgent"] = "routine"
    notes: Optional[str] = Field(None, max_length=1000)


class RejectPartRequestBody(BaseModel):
    notes: Optional[str] = Field(None, max_length=1000)


def _next_request_id(db: Session) -> str:
    existing = db.query(PartRequest.request_id).all()
    max_num = 0
    for (rid,) in existing:
        m = re.search(r"(\d+)$", rid or "")
        if m:
            max_num = max(max_num, int(m.group(1)))
    return f"REQ{max_num + 1:03d}"


def _serialize_request(pr: PartRequest, hide_reviewer_details: bool = False) -> dict:
    return {
        "request_id": pr.request_id,
        "requester_name": pr.requester_name,
        "requester_email": pr.requester_email,
        "part_code": pr.part_code,
        "machine_id": pr.machine_id,
        "qty": pr.qty,
        "needed_by_date": pr.needed_by_date.isoformat() if pr.needed_by_date else None,
        "reason": pr.reason,
        "status": pr.status,
        "linked_po_id": pr.linked_po_id,
        "reviewed_by": None if hide_reviewer_details else pr.reviewed_by,
        "review_notes": pr.review_notes,
        "created_at": str(pr.created_at) if pr.created_at else None,
    }


@router.post("/")
def create_part_request(
    req: CreatePartRequestBody,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    part = db.query(Part).filter(Part.part_code == req.part_code).first()
    if not part:
        raise HTTPException(status_code=404, detail="Part not found")

    machine = db.query(Machine).filter(Machine.machine_id == req.machine_id).first()
    if not machine:
        raise HTTPException(status_code=404, detail="Machine not found")

    try:
        needed_dt = date.fromisoformat(req.needed_by_date.strip())
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid needed-by date. Use YYYY-MM-DD format.")

    _, is_incompatible, compat_detail = _compatibility_check(req.part_code, req.machine_id, db)
    if is_incompatible:
        raise HTTPException(status_code=400, detail=f"Blocked: {compat_detail}. Choose a compatible part.")

    req_id = _next_request_id(db)
    pr = PartRequest(
        request_id=req_id,
        requester_id=user.id,
        requester_email=user.email,
        requester_name=user.full_name,
        part_code=req.part_code,
        machine_id=req.machine_id,
        qty=req.qty,
        needed_by_date=needed_dt,
        reason=req.reason.strip(),
        status="Pending Review",
    )
    db.add(pr)
    db.add(
        AuditLog(
            action="CREATE_PART_REQUEST",
            entity_type="PartRequest",
            entity_id=req_id,
            performed_by=f"{user.full_name} <{user.email}> ({user.role})",
            notes=f"part={req.part_code}, machine={req.machine_id}, qty={req.qty}, needed_by={needed_dt.isoformat()}, reason={req.reason.strip()}",
        )
    )
    db.commit()
    db.refresh(pr)
    return _serialize_request(pr, hide_reviewer_details=(user.role == "Requester"))


@router.get("/")
def list_part_requests(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    q = db.query(PartRequest)
    if user.role == "Requester":
        q = q.filter(PartRequest.requester_id == user.id)
    rows = q.order_by(PartRequest.id.desc()).all()
    return [_serialize_request(r, hide_reviewer_details=(user.role == "Requester")) for r in rows]


@router.post("/{request_id}/create-draft")
def create_draft_from_request(
    request_id: str,
    req: CreateDraftFromRequestBody,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user.role not in REQUEST_REVIEW_ROLES:
        raise HTTPException(
            status_code=403,
            detail="Only Purchase Manager or Store Officer can review part requests and create draft Purchase Orders.",
        )

    pr = db.query(PartRequest).filter(PartRequest.request_id == request_id).first()
    if not pr:
        raise HTTPException(status_code=404, detail="Part request not found")
    if pr.status != "Pending Review":
        raise HTTPException(status_code=400, detail=f"Part request is already '{pr.status}'")

    part = db.query(Part).filter(Part.part_code == pr.part_code).first()
    if not part:
        raise HTTPException(status_code=404, detail="Part not found")

    sp = (
        db.query(SupplierPart)
        .filter(SupplierPart.part_code == pr.part_code, SupplierPart.supplier_id == req.supplier_id)
        .first()
    )
    if not sp:
        raise HTTPException(status_code=404, detail="Supplier does not carry this part")

    has_unconfirmed_sub, is_incompatible, compat_detail = _compatibility_check(pr.part_code, pr.machine_id, db)
    if is_incompatible:
        raise HTTPException(status_code=400, detail=f"Blocked: {compat_detail}. Choose a compatible part.")

    qty = req.qty if req.qty is not None else pr.qty
    unit_price = sp.current_price_inr if sp.current_price_inr is not None else (part.unit_price_inr or 0)
    urgent_extra = (sp.urgent_extra_cost_per_unit_inr or 0) if req.order_type == "urgent" else 0
    total = round((unit_price + urgent_extra) * qty, 2)

    required_approvers = get_required_approvers(req.order_type, total, has_unconfirmed_sub)
    reasons = [f"From {pr.request_id} ({pr.machine_id}); order value ₹{total:,.0f} requires {', '.join(required_approvers)} approval"]
    if has_unconfirmed_sub:
        reasons.append(compat_detail)
    if sp.previous_price_inr and sp.current_price_inr:
        pct = (sp.current_price_inr - sp.previous_price_inr) / sp.previous_price_inr * 100
        if pct > PRICE_RISE_ALERT_PCT:
            reasons.append(f"Price rise +{pct:.1f}% (>25%) — Purchase Manager review required")
            if "Purchase Manager" not in required_approvers:
                required_approvers.append("Purchase Manager")

    po_id = _next_po_id(db)
    po = PurchaseOrder(
        po_id=po_id,
        supplier_id=req.supplier_id,
        part_code=pr.part_code,
        qty_ordered=qty,
        order_date=date.today(),
        promised_date=pr.needed_by_date,
        actual_date=None,
        qty_received=0,
        status="pending_approval",
        order_type=req.order_type,
        created_by_email=user.email,
    )
    db.add(po)

    reviewer = f"{user.full_name} <{user.email}> ({user.role})"
    pr.status = "Draft Created"
    pr.linked_po_id = po_id
    pr.reviewed_by = reviewer
    pr.review_notes = req.notes or f"Draft {po_id} created for {qty} × {pr.part_code}."

    db.add(
        AuditLog(
            action="CREATE_DRAFT_PO",
            entity_type="PurchaseOrder",
            entity_id=po_id,
            performed_by=reviewer,
            notes=f"status: 'none' -> '{po.status}', from={pr.request_id}, part={pr.part_code}, qty={qty}; {'; '.join(reasons)}. Notes: {req.notes or '—'}",
        )
    )
    db.add(
        AuditLog(
            action="REVIEW_PART_REQUEST",
            entity_type="PartRequest",
            entity_id=pr.request_id,
            performed_by=reviewer,
            notes=f"status: 'Pending Review' -> 'Draft Created', linked_po={po_id}",
        )
    )
    db.commit()

    return {
        "request_id": pr.request_id,
        "status": pr.status,
        "po_id": po_id,
        "total_cost_inr": total,
        "required_approvers": required_approvers,
        "message": f"Draft Purchase Order {po_id} created from {pr.request_id} and routed for approval.",
    }


@router.post("/{request_id}/reject")
def reject_part_request(
    request_id: str,
    req: RejectPartRequestBody,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user.role not in REQUEST_REVIEW_ROLES:
        raise HTTPException(
            status_code=403,
            detail="Only Purchase Manager or Store Officer can reject part requests.",
        )

    pr = db.query(PartRequest).filter(PartRequest.request_id == request_id).first()
    if not pr:
        raise HTTPException(status_code=404, detail="Part request not found")
    if pr.status != "Pending Review":
        raise HTTPException(status_code=400, detail=f"Part request is already '{pr.status}'")

    reviewer = f"{user.full_name} <{user.email}> ({user.role})"
    pr.status = "Rejected"
    pr.reviewed_by = reviewer
    pr.review_notes = (req.notes or "Request declined by reviewer.").strip()

    db.add(
        AuditLog(
            action="REJECT_PART_REQUEST",
            entity_type="PartRequest",
            entity_id=pr.request_id,
            performed_by=reviewer,
            notes=f"status: 'Pending Review' -> 'Rejected'. {pr.review_notes}",
        )
    )
    db.commit()
    return _serialize_request(pr)

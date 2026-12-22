"""Draft purchase orders + multi-tier human approval workflow + audit log.

Rules (from data/docs/urgent_procurement_approvals.md):
  - Value up to INR 10,000       -> Store Officer
  - Value > INR 10,000 to 50,000 -> Purchase Manager
  - Value > INR 50,000           -> Plant Head
  - Urgent order                 -> Purchase Manager (or Plant Head if > 50,000)
  - Unconfirmed substitute       -> Maintenance Engineer approval required too
  - System NEVER auto-approves or places real orders.
"""
from datetime import date
import re
import threading
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import get_current_user, APPROVAL_ROLES
from app.database import get_db
from app.models.tables import Part, PurchaseOrder, SupplierPart, AuditLog, Compatibility, Supplier, User
from app.policy import get_required_approvers, PRICE_RISE_ALERT_PCT

router = APIRouter(prefix="/orders", tags=["Orders"])
_ORDER_ACTION_LOCK = threading.Lock()


class DraftOrderRequest(BaseModel):
    part_code: str = Field(..., min_length=1)
    supplier_id: str = Field(..., min_length=1)
    qty: int = Field(..., gt=0, le=100000)
    order_type: Literal["routine", "urgent"] = "routine"
    machine_id: Optional[str] = None
    requested_by: str = Field("user", min_length=1, max_length=200)
    notes: Optional[str] = Field(None, max_length=1000)


class ApprovalRequest(BaseModel):
    action: Literal["approve", "reject"]
    performed_by: str = Field(..., min_length=1, max_length=200)
    approver_role: Optional[str] = None
    promised_date: Optional[str] = None
    notes: Optional[str] = Field(None, max_length=1000)


class EditDraftOrderRequest(BaseModel):
    qty: Optional[int] = Field(None, gt=0, le=100000)
    supplier_id: Optional[str] = Field(None, min_length=1)
    notes: Optional[str] = Field(None, max_length=1000)


def _next_po_id(db: Session) -> str:
    existing = db.query(PurchaseOrder.po_id).all()
    max_num = 99
    for (po_id,) in existing:
        m = re.search(r"(\d+)$", po_id or "")
        if m:
            max_num = max(max_num, int(m.group(1)))
    return f"PO{max_num + 1:03d}"


def _compatibility_check(part_code: str, machine_id: Optional[str], db: Session) -> tuple[bool, bool, str]:
    """Return (has_unconfirmed_sub, is_incompatible, detail)."""
    q = db.query(Compatibility).filter(Compatibility.part_code == part_code)
    if machine_id:
        q = q.filter(Compatibility.machine_id == machine_id)
    rows = q.all()
    for r in rows:
        if r.status == "INCOMPATIBLE":
            return False, True, f"{part_code} is marked INCOMPATIBLE for machine {r.machine_id}"
    for r in rows:
        if r.status == "UNCONFIRMED":
            sub_note = f" (substitute for {r.substitute_for})" if r.substitute_for else ""
            return True, False, f"{part_code} is UNCONFIRMED for machine {r.machine_id}{sub_note}"
    return False, False, "Compatibility confirmed" if rows else "No compatibility record found"


def _po_cost_and_approvers(po: PurchaseOrder, db: Session) -> tuple[float, list[str], bool]:
    sp = (
        db.query(SupplierPart)
        .filter(SupplierPart.part_code == po.part_code, SupplierPart.supplier_id == po.supplier_id)
        .first()
    )
    part = db.query(Part).filter(Part.part_code == po.part_code).first()
    unit_price = (sp.current_price_inr if sp and sp.current_price_inr is not None else (part.unit_price_inr if part else 0)) or 0
    if po.order_type == "urgent" and sp and sp.urgent_extra_cost_per_unit_inr:
        unit_price += sp.urgent_extra_cost_per_unit_inr
    total = float(unit_price) * (po.qty_ordered or 0)
    has_unconfirmed, _, _ = _compatibility_check(po.part_code, None, db)
    approvers = get_required_approvers(po.order_type or "routine", total, has_unconfirmed)
    return round(total, 2), approvers, has_unconfirmed


@router.post("/draft")
def create_draft(req: DraftOrderRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role == "Requester":
        raise HTTPException(
            status_code=403,
            detail="Requesters cannot create draft Purchase Orders. Use 'Request a Part' instead.",
        )

    part = db.query(Part).filter(Part.part_code == req.part_code).first()
    if not part:
        raise HTTPException(status_code=404, detail="Part not found")

    sp = (
        db.query(SupplierPart)
        .filter(SupplierPart.part_code == req.part_code, SupplierPart.supplier_id == req.supplier_id)
        .first()
    )
    if not sp:
        raise HTTPException(status_code=404, detail="Supplier does not carry this part")

    has_unconfirmed_sub, is_incompatible, compat_detail = _compatibility_check(req.part_code, req.machine_id, db)
    if is_incompatible:
        raise HTTPException(status_code=400, detail=f"Blocked: {compat_detail}. Choose a compatible part.")

    unit_price = sp.current_price_inr if sp.current_price_inr is not None else (part.unit_price_inr or 0)
    urgent_extra = (sp.urgent_extra_cost_per_unit_inr or 0) if req.order_type == "urgent" else 0
    total = round((unit_price + urgent_extra) * req.qty, 2)

    required_approvers = get_required_approvers(req.order_type, total, has_unconfirmed_sub)
    reasons = [f"Order value ₹{total:,.0f} requires {', '.join(required_approvers)} approval"]
    if has_unconfirmed_sub:
        reasons.append(compat_detail)
    if sp.previous_price_inr and sp.current_price_inr:
        pct = (sp.current_price_inr - sp.previous_price_inr) / sp.previous_price_inr * 100
        if pct > PRICE_RISE_ALERT_PCT:
            reasons.append(f"Price rise +{pct:.1f}% (>25%) — Purchase Manager review required")
            if "Purchase Manager" not in required_approvers:
                required_approvers.append("Purchase Manager")
    if (part.physical_qty if part.physical_qty is not None else part.system_qty) != part.system_qty:
        reasons.append(f"Physical count mismatch (system {part.system_qty} vs physical {part.physical_qty}) — verify before approval")

    po_id = _next_po_id(db)
    po = PurchaseOrder(
        po_id=po_id,
        supplier_id=req.supplier_id,
        part_code=req.part_code,
        qty_ordered=req.qty,
        order_date=date.today(),
        promised_date=None,
        actual_date=None,
        qty_received=0,
        status="pending_approval",
        order_type=req.order_type,
        created_by_email=user.email,
    )
    db.add(po)

    log = AuditLog(
        action="CREATE_DRAFT_PO",
        entity_type="PurchaseOrder",
        entity_id=po_id,
        performed_by=f"{user.full_name} <{user.email}> ({user.role})",
        notes=f"status: 'none' -> '{po.status}', part={req.part_code}, qty={req.qty}; {'; '.join(reasons)}. Notes: {req.notes or '—'}",
    )
    db.add(log)
    db.commit()

    hide_prices = user.role == "Requester"
    return {
        "po_id": po_id,
        "status": po.status,
        "unit_price_inr": None if hide_prices else unit_price,
        "urgent_extra_per_unit_inr": None if hide_prices else urgent_extra,
        "total_cost_inr": None if hide_prices else total,
        "approval_required": True,
        "required_approvers": required_approvers,
        "approval_reason": "Routed for human approval." if hide_prices else "; ".join(reasons),
        "compatibility_note": compat_detail,
        "message": "Draft request created and routed for human approval. No real order placed.",
    }


def _is_engineer_confirmed(po_id: str, db: Session) -> bool:
    latest = (
        db.query(AuditLog)
        .filter(
            AuditLog.entity_id == po_id,
            AuditLog.action.in_(["CONFIRM_SUBSTITUTE", "EDIT_DRAFT_PO"]),
        )
        .order_by(AuditLog.id.desc())
        .first()
    )
    return latest is not None and latest.action == "CONFIRM_SUBSTITUTE"


def _get_po_creator_email(po: PurchaseOrder, db: Session) -> Optional[str]:
    if po.created_by_email:
        return po.created_by_email
    log = (
        db.query(AuditLog)
        .filter(AuditLog.entity_id == po.po_id, AuditLog.action == "CREATE_DRAFT_PO")
        .order_by(AuditLog.id.desc())
        .first()
    )
    if log and log.performed_by:
        m = re.search(r"<([^>]+)>", log.performed_by)
        if m:
            return m.group(1).strip()
    return None


def _can_edit_po(po: PurchaseOrder, user: User, db: Session) -> bool:
    if po.status not in ("pending_approval", "draft"):
        return False
    if user.role == "Requester":
        return False
    if user.role == "Purchase Manager":
        return True
    creator = _get_po_creator_email(po, db)
    return bool(creator and creator.lower() == (user.email or "").lower())


def _edit_draft_order_impl(po_id: str, req: EditDraftOrderRequest, user: User, db: Session) -> dict:
    po = db.query(PurchaseOrder).filter(PurchaseOrder.po_id == po_id).first()
    if not po:
        raise HTTPException(status_code=404, detail="PO not found")
    if po.status not in ("pending_approval", "draft"):
        raise HTTPException(
            status_code=400,
            detail=f"Cannot edit PO '{po_id}' because its status is '{po.status}'. Only orders waiting for approval can be edited.",
        )
    if not _can_edit_po(po, user, db):
        raise HTTPException(
            status_code=403,
            detail="Only the order creator or Purchase Manager can edit this draft Purchase Order.",
        )
    if req.qty is not None and req.qty <= 0:
        raise HTTPException(status_code=400, detail="Quantity must be greater than zero.")

    new_qty = req.qty if req.qty is not None else po.qty_ordered
    new_supplier_id = req.supplier_id.strip() if req.supplier_id else po.supplier_id
    if new_qty == po.qty_ordered and new_supplier_id == po.supplier_id and not req.notes:
        raise HTTPException(status_code=400, detail="Provide a new quantity or supplier to update.")

    sp = (
        db.query(SupplierPart)
        .filter(SupplierPart.part_code == po.part_code, SupplierPart.supplier_id == new_supplier_id)
        .first()
    )
    if not sp:
        raise HTTPException(status_code=404, detail="Supplier does not carry this part")

    old_qty = po.qty_ordered
    old_supplier = po.supplier_id
    old_total, old_approvers, _ = _po_cost_and_approvers(po, db)
    was_eng_confirmed = _is_engineer_confirmed(po_id, db)

    po.qty_ordered = new_qty
    po.supplier_id = new_supplier_id
    new_total, new_approvers, has_unconfirmed = _po_cost_and_approvers(po, db)
    eng_confirmed_now = False if has_unconfirmed else True

    db.add(
        AuditLog(
            action="EDIT_DRAFT_PO",
            entity_type="PurchaseOrder",
            entity_id=po_id,
            performed_by=f"{user.full_name} <{user.email}> ({user.role})",
            notes=(
                f"qty: {old_qty} -> {new_qty}, supplier: {old_supplier} -> {new_supplier_id}, "
                f"total_cost_inr: {old_total} -> {new_total}, "
                f"required_approvers: {old_approvers} -> {new_approvers}, "
                f"earlier_confirmations_cleared: {was_eng_confirmed}. {req.notes or ''}"
            ).strip(),
        )
    )
    db.commit()
    return {
        "po_id": po_id,
        "status": po.status,
        "qty_ordered": po.qty_ordered,
        "supplier_id": po.supplier_id,
        "total_cost_inr": new_total,
        "required_approvers": new_approvers,
        "has_unconfirmed_substitute": has_unconfirmed,
        "engineer_confirmed": eng_confirmed_now,
        "message": f"Draft Purchase Order {po_id} updated. Earlier approvals/confirmations cleared if any.",
    }


@router.patch("/{po_id}")
def patch_draft_order(
    po_id: str,
    req: EditDraftOrderRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _edit_draft_order_impl(po_id, req, user, db)


@router.put("/{po_id}")
def put_draft_order(
    po_id: str,
    req: EditDraftOrderRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _edit_draft_order_impl(po_id, req, user, db)


@router.post("/{po_id}/approve")
def approve_order(
    po_id: str,
    req: ApprovalRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # Strictly enforce authenticated user's real DB role before checking PO state
    if user.role not in APPROVAL_ROLES:
        raise HTTPException(
            status_code=403,
            detail=f"Your role '{user.role}' does not have approval permissions.",
        )

    with _ORDER_ACTION_LOCK:
        db.expire_all()
        po = db.query(PurchaseOrder).filter(PurchaseOrder.po_id == po_id).first()
        if not po:
            raise HTTPException(status_code=404, detail="PO not found")
        if po.status not in ("pending_approval", "draft"):
            raise HTTPException(status_code=400, detail=f"PO is already {po.status}")

        _, required_approvers, has_unconfirmed = _po_cost_and_approvers(po, db)
        eng_confirmed = _is_engineer_confirmed(po_id, db) if has_unconfirmed else True

        # Enforce step & role authorization for BOTH approve and reject
        if has_unconfirmed:
            if not eng_confirmed:
                if user.role != "Maintenance Engineer":
                    raise HTTPException(
                        status_code=403,
                        detail="Maintenance Engineer must confirm substitute compatibility before spending approval.",
                    )
            else:
                spending_roles = [r for r in required_approvers if r != "Maintenance Engineer"]
                if user.role not in spending_roles and user.role != "Plant Head":
                    raise HTTPException(
                        status_code=403,
                        detail=f"Role '{user.role}' cannot approve or reject spending for this substitute PO. Required: {', '.join(spending_roles)}.",
                    )
        else:
            if user.role not in required_approvers and user.role != "Plant Head":
                raise HTTPException(
                    status_code=403,
                    detail=f"Role '{user.role}' cannot approve or reject this PO. Required: {', '.join(required_approvers)}.",
                )

        old_status = po.status
        if req.action == "reject":
            updated = (
                db.query(PurchaseOrder)
                .filter(PurchaseOrder.po_id == po_id, PurchaseOrder.status.in_(["pending_approval", "draft"]))
                .update({"status": "cancelled"}, synchronize_session=False)
            )
            if updated != 1:
                raise HTTPException(status_code=400, detail="PO was already acted on.")
            log = AuditLog(
                action="REJECT_PO",
                entity_type="PurchaseOrder",
                entity_id=po_id,
                performed_by=f"{user.full_name} <{user.email}> ({user.role})",
                notes=f"status: '{old_status}' -> 'cancelled'. {req.notes or 'PO rejected in demo workflow (no real order placed).'}",
            )
            db.add(log)
            db.commit()
            return {
                "po_id": po_id,
                "new_status": "cancelled",
                "action": "REJECT_PO",
                "required_approvers": required_approvers,
                "approved_by_role": user.role,
                "engineer_confirmed": eng_confirmed,
            }

        # Two-step approval for unconfirmed substitutes:
        # Step 1: Maintenance Engineer confirms compatibility (PO stays pending_approval).
        # Step 2: Store Officer / Purchase Manager / Plant Head approves spending.
        if has_unconfirmed and user.role == "Maintenance Engineer" and not eng_confirmed:
            log = AuditLog(
                action="CONFIRM_SUBSTITUTE",
                entity_type="PurchaseOrder",
                entity_id=po_id,
                performed_by=f"{user.full_name} <{user.email}> ({user.role})",
                notes=f"engineer_confirmed: False -> True, status: '{old_status}' -> '{old_status}'. {req.notes or 'Substitute compatibility confirmed; awaiting spending approval.'}",
            )
            db.add(log)
            db.commit()
            return {
                "po_id": po_id,
                "new_status": old_status,
                "action": "CONFIRM_SUBSTITUTE",
                "required_approvers": required_approvers,
                "approved_by_role": user.role,
                "engineer_confirmed": True,
                "message": "Substitute compatibility confirmed. Spending approval still required.",
            }

        update_fields: dict = {"status": "open"}
        if req.promised_date:
            try:
                update_fields["promised_date"] = date.fromisoformat(req.promised_date)
            except ValueError:
                raise HTTPException(status_code=400, detail="promised_date must be YYYY-MM-DD")

        updated = (
            db.query(PurchaseOrder)
            .filter(PurchaseOrder.po_id == po_id, PurchaseOrder.status.in_(["pending_approval", "draft"]))
            .update(update_fields, synchronize_session=False)
        )
        if updated != 1:
            raise HTTPException(status_code=400, detail="PO was already acted on.")

        log = AuditLog(
            action="APPROVE_PO",
            entity_type="PurchaseOrder",
            entity_id=po_id,
            performed_by=f"{user.full_name} <{user.email}> ({user.role})",
            notes=f"status: '{old_status}' -> 'open'. {req.notes or 'PO approved in demo workflow (no real order placed).'}",
        )
        db.add(log)
        db.commit()

        return {
            "po_id": po_id,
            "new_status": "open",
            "action": "APPROVE_PO",
            "required_approvers": required_approvers,
            "approved_by_role": user.role,
            "engineer_confirmed": eng_confirmed,
        }


@router.get("/{po_id}/audit")
def get_audit(po_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role == "Requester":
        raise HTTPException(status_code=403, detail="Activity history is hidden for Requester accounts.")
    logs = (
        db.query(AuditLog)
        .filter(AuditLog.entity_id == po_id)
        .order_by(AuditLog.timestamp)
        .all()
    )
    return [
        {
            "id": l.id,
            "timestamp": str(l.timestamp),
            "action": l.action,
            "performed_by": l.performed_by,
            "notes": l.notes,
        }
        for l in logs
    ]


@router.get("/")
def list_orders(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    hide_for_requester = user.role == "Requester"
    own_po_ids: set[str] = set()
    if hide_for_requester:
        own_logs = (
            db.query(AuditLog.entity_id)
            .filter(
                AuditLog.entity_type == "PurchaseOrder",
                AuditLog.action == "CREATE_DRAFT_PO",
                AuditLog.performed_by.contains(user.email),
            )
            .all()
        )
        own_po_ids = {row[0] for row in own_logs}

    suppliers = {s.supplier_id: s.name for s in db.query(Supplier).all()}
    orders = db.query(PurchaseOrder).all()

    def _po_sort_key(o: PurchaseOrder):
        is_draft = 1 if o.status in ("pending_approval", "draft") else 0
        ord_date = o.order_date.toordinal() if o.order_date else 0
        m = re.search(r"(\d+)$", o.po_id or "")
        po_num = int(m.group(1)) if m else 0
        return (-is_draft, -ord_date, -po_num)

    orders.sort(key=_po_sort_key)

    approve_logs: dict[str, AuditLog] = {}
    for al in (
        db.query(AuditLog)
        .filter(AuditLog.entity_type == "PurchaseOrder", AuditLog.action == "APPROVE_PO")
        .order_by(AuditLog.timestamp.desc(), AuditLog.id.desc())
        .all()
    ):
        if al.entity_id not in approve_logs:
            approve_logs[al.entity_id] = al

    out = []
    for o in orders:
        if hide_for_requester and o.po_id not in own_po_ids:
            continue
        total, approvers, has_unconfirmed = _po_cost_and_approvers(o, db)
        eng_conf = _is_engineer_confirmed(o.po_id, db) if has_unconfirmed else True
        if o.status not in ("pending_approval", "draft"):
            next_step_roles = []
        elif has_unconfirmed and not eng_conf:
            next_step_roles = ["Maintenance Engineer"]
        elif has_unconfirmed and eng_conf:
            next_step_roles = [r for r in approvers if r != "Maintenance Engineer"]
        else:
            next_step_roles = approvers
        app_log = approve_logs.get(o.po_id)
        out.append({
            "po_id": o.po_id,
            "supplier_id": None if hide_for_requester else o.supplier_id,
            "supplier_name": "Hidden" if hide_for_requester else suppliers.get(o.supplier_id, o.supplier_id),
            "part_code": o.part_code,
            "qty_ordered": o.qty_ordered,
            "qty_received": o.qty_received,
            "order_date": o.order_date.isoformat() if o.order_date else None,
            "promised_date": o.promised_date.isoformat() if o.promised_date else None,
            "actual_date": o.actual_date.isoformat() if o.actual_date else None,
            "status": o.status,
            "order_type": o.order_type,
            "total_cost_inr": None if hide_for_requester else total,
            "required_approvers": approvers,
            "next_step_roles": next_step_roles,
            "has_unconfirmed_substitute": has_unconfirmed,
            "engineer_confirmed": eng_conf,
            "created_by_email": None if hide_for_requester else _get_po_creator_email(o, db),
            "can_edit": _can_edit_po(o, user, db),
            "approved_by": app_log.performed_by if app_log else None,
            "approved_at": str(app_log.timestamp) if app_log and app_log.timestamp else None,
        })
    return out

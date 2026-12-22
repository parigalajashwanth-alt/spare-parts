"""Admin-only user role management and role-change Activity History."""
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models.tables import AuditLog, User

router = APIRouter(prefix="/users", tags=["Users"])

VALID_ROLES = (
    "Requester",
    "Store Officer",
    "Purchase Manager",
    "Plant Head",
    "Maintenance Engineer",
    "Maintenance Manager",
    "Admin",
)


class RoleUpdateRequest(BaseModel):
    role: Literal[
        "Requester",
        "Store Officer",
        "Purchase Manager",
        "Plant Head",
        "Maintenance Engineer",
        "Maintenance Manager",
        "Admin",
    ]


class AccountStatusRequest(BaseModel):
    account_status: Literal["Approved", "Rejected"]
    role: Optional[
        Literal[
            "Requester",
            "Store Officer",
            "Purchase Manager",
            "Plant Head",
            "Maintenance Engineer",
            "Maintenance Manager",
            "Admin",
        ]
    ] = None


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != "Admin":
        raise HTTPException(
            status_code=403,
            detail=f"Role '{user.role}' is not authorised to manage users. Admin only.",
        )
    return user


def _serialize_user(u: User) -> dict:
    return {
        "id": u.id,
        "email": u.email,
        "full_name": u.full_name,
        "role": u.role,
        "account_status": getattr(u, "account_status", "Approved") or "Approved",
        "is_demo": bool(u.is_demo),
        "created_at": str(u.created_at) if u.created_at else None,
    }


@router.get("/")
def list_users(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    users = db.query(User).order_by(User.id.asc()).all()
    return {
        "users": [_serialize_user(u) for u in users],
        "available_roles": list(VALID_ROLES),
    }


@router.patch("/{user_id}/role")
def update_user_role(
    user_id: int,
    req: RoleUpdateRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if user_id == admin.id:
        raise HTTPException(
            status_code=403,
            detail="Nobody can change their own role.",
        )

    target = db.query(User).filter(User.id == user_id).first()
    if not target:
        raise HTTPException(status_code=404, detail="User not found.")

    old_role = target.role
    target.role = req.role

    log = AuditLog(
        action="CHANGE_USER_ROLE",
        entity_type="User",
        entity_id=str(target.id),
        performed_by=f"{admin.full_name} <{admin.email}> ({admin.role})",
        notes=f"Changed permission for {target.full_name} ({target.email}) from '{old_role}' to '{req.role}'.",
    )
    db.add(log)
    db.commit()
    db.refresh(target)

    return {
        "user": _serialize_user(target),
        "old_role": old_role,
        "new_role": target.role,
        "message": f"Updated {target.full_name} ({target.email}) from {old_role} to {target.role}.",
    }


@router.patch("/{user_id}/status")
def update_user_status(
    user_id: int,
    req: AccountStatusRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if user_id == admin.id:
        raise HTTPException(status_code=403, detail="Nobody can change their own account status.")

    target = db.query(User).filter(User.id == user_id).first()
    if not target:
        raise HTTPException(status_code=404, detail="User not found.")

    old_status = getattr(target, "account_status", "Approved") or "Approved"
    old_role = target.role
    target.account_status = req.account_status
    if req.role:
        target.role = req.role

    action = "APPROVE_USER" if req.account_status == "Approved" else "REJECT_USER"
    db.add(
        AuditLog(
            action=action,
            entity_type="User",
            entity_id=str(target.id),
            performed_by=f"{admin.full_name} <{admin.email}> ({admin.role})",
            notes=(
                f"{req.account_status} account {target.full_name} ({target.email}) "
                f"(status '{old_status}' -> '{req.account_status}', role '{old_role}' -> '{target.role}')."
            ),
        )
    )
    db.commit()
    db.refresh(target)

    return {
        "user": _serialize_user(target),
        "message": f"{req.account_status} {target.full_name} ({target.email}) with role {target.role}.",
    }


@router.get("/audit")
def list_user_role_audit(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(AuditLog)
        .filter(AuditLog.entity_type == "User")
        .order_by(AuditLog.timestamp.desc(), AuditLog.id.desc())
        .limit(50)
        .all()
    )
    return [
        {
            "id": r.id,
            "timestamp": str(r.timestamp) if r.timestamp else None,
            "action": r.action,
            "entity_type": r.entity_type,
            "entity_id": r.entity_id,
            "performed_by": r.performed_by,
            "notes": r.notes,
        }
        for r in rows
    ]

"""Shared policy loader & effective-date rules engine.

Reads markdown reference documents from data/docs/ and returns the
policy version applicable to a given reference date (default: 2026-12-22).
"""
import os
import re
from dataclasses import dataclass, asdict
from datetime import date
from typing import Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session
from app.models.tables import MaintenanceJob, PurchaseOrder, SupplierPart

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS_DIR = os.path.join(BASE_DIR, "data", "docs")
DEFAULT_AS_OF = date(2026, 12, 22)

APPROVAL_LIMIT_OFFICER = 10_000.0
APPROVAL_LIMIT_MANAGER = 50_000.0
PRICE_RISE_ALERT_PCT = 25.0


@dataclass
class PolicyDocument:
    filename: str
    title: str
    version: str
    effective_from: Optional[str]
    effective_to: Optional[str]
    superseded: bool
    content: str


@dataclass
class ActivePolicy:
    as_of_date: str
    version: str
    filename: str
    effective_from: str
    effective_to: Optional[str]
    include_open_breakdowns: bool
    exclude_overdue_incoming: bool
    reorder_cover_days: int
    excess_high_days: int
    excess_medium_days: int
    obsolete_is_high: bool
    protect_high_criticality_low_use: bool
    verify_count_mismatch: bool


def parse_as_of(as_of: Optional[str]) -> date:
    if not as_of or not as_of.strip():
        return DEFAULT_AS_OF
    try:
        return date.fromisoformat(as_of.strip())
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Invalid date '{as_of}'. Expected YYYY-MM-DD.")


def load_all_documents() -> list[PolicyDocument]:
    docs: list[PolicyDocument] = []
    if not os.path.isdir(DOCS_DIR):
        return docs
    for fname in sorted(os.listdir(DOCS_DIR)):
        if not fname.endswith(".md"):
            continue
        path = os.path.join(DOCS_DIR, fname)
        with open(path, "r", encoding="utf-8") as f:
            content = f.read().strip()
        lines = content.splitlines()
        title = lines[0].lstrip("# ").strip() if lines else fname
        meta = lines[1] if len(lines) > 1 else ""
        ver_m = re.search(r"Version\s+([\d.]+)", meta, re.IGNORECASE)
        version = ver_m.group(1) if ver_m else "1.0"
        superseded = "SUPERSEDED" in meta.upper()
        # Effective date range: "Effective 2025-01-01 to 2026-09-30" or "Effective from 2026-10-01"
        dates = re.findall(r"\d{4}-\d{2}-\d{2}", meta)
        eff_from = dates[0] if len(dates) >= 1 else None
        eff_to = dates[1] if len(dates) >= 2 else None
        docs.append(
            PolicyDocument(
                filename=fname,
                title=title,
                version=version,
                effective_from=eff_from,
                effective_to=eff_to,
                superseded=superseded,
                content=content,
            )
        )
    return docs


def get_active_inventory_policy(ref_date: date) -> ActivePolicy:
    docs = [d for d in load_all_documents() if d.filename.startswith("inventory_policy_")]
    chosen: Optional[PolicyDocument] = None
    for d in docs:
        eff_from = date.fromisoformat(d.effective_from) if d.effective_from else date.min
        eff_to = date.fromisoformat(d.effective_to) if d.effective_to else date.max
        if eff_from <= ref_date <= eff_to:
            chosen = d
            break

    if chosen and chosen.version.startswith("1"):
        return ActivePolicy(
            as_of_date=ref_date.isoformat(),
            version=f"v{chosen.version}",
            filename=chosen.filename,
            effective_from=chosen.effective_from or "2025-01-01",
            effective_to=chosen.effective_to,
            include_open_breakdowns=False,
            exclude_overdue_incoming=False,
            reorder_cover_days=60,
            excess_high_days=270,
            excess_medium_days=180,
            obsolete_is_high=False,
            protect_high_criticality_low_use=False,
            verify_count_mismatch=False,
        )

    return ActivePolicy(
        as_of_date=ref_date.isoformat(),
        version=f"v{chosen.version}" if chosen else "v2.0",
        filename=chosen.filename if chosen else "inventory_policy_v2.md",
        effective_from=(chosen.effective_from if chosen and chosen.effective_from else "2026-10-01"),
        effective_to=(chosen.effective_to if chosen else None),
        include_open_breakdowns=True,
        exclude_overdue_incoming=True,
        reorder_cover_days=45,
        excess_high_days=180,
        excess_medium_days=90,
        obsolete_is_high=True,
        protect_high_criticality_low_use=True,
        verify_count_mismatch=True,
    )


def get_incoming_supply(part_code: str, db: Session, ref_date: date, exclude_overdue: bool) -> dict:
    open_orders = (
        db.query(PurchaseOrder)
        .filter(PurchaseOrder.part_code == part_code, PurchaseOrder.status == "open")
        .all()
    )
    confirmed_qty = 0
    overdue_qty = 0
    overdue_pos = []
    confirmed_pos = []
    for o in open_orders:
        rem = max(0, (o.qty_ordered or 0) - (o.qty_received or 0))
        if exclude_overdue and o.promised_date and o.promised_date < ref_date:
            overdue_qty += rem
            overdue_pos.append(o.po_id)
        else:
            confirmed_qty += rem
            confirmed_pos.append(o.po_id)
    return {
        "open_total_qty": confirmed_qty + overdue_qty,
        "confirmed_incoming_qty": confirmed_qty,
        "overdue_incoming_qty": overdue_qty,
        "confirmed_pos": confirmed_pos,
        "overdue_pos": overdue_pos,
        "open_order_count": len(open_orders),
    }


def get_open_breakdown_qty(part_code: str, db: Session) -> dict:
    jobs = (
        db.query(MaintenanceJob)
        .filter(
            MaintenanceJob.part_code == part_code,
            MaintenanceJob.job_type == "breakdown",
            MaintenanceJob.status == "open",
        )
        .all()
    )
    total = sum(j.qty or 0 for j in jobs)
    return {
        "qty": total,
        "job_ids": [j.job_id for j in jobs],
        "machines": sorted({j.machine_id for j in jobs}),
    }


def get_min_lead_days(part_code: str, db: Session) -> Optional[int]:
    sps = db.query(SupplierPart).filter(SupplierPart.part_code == part_code).all()
    leads = [sp.quoted_lead_days for sp in sps if sp.quoted_lead_days is not None]
    return min(leads) if leads else None


def get_required_approvers(order_type: str, total_cost_inr: float, has_unconfirmed_sub: bool) -> list[str]:
    if has_unconfirmed_sub:
        if total_cost_inr > APPROVAL_LIMIT_MANAGER:
            spending_role = "Plant Head"
        elif total_cost_inr > APPROVAL_LIMIT_OFFICER:
            spending_role = "Purchase Manager"
        else:
            spending_role = "Store Officer"
        return ["Maintenance Engineer", spending_role]
    if total_cost_inr > APPROVAL_LIMIT_MANAGER:
        return ["Plant Head"]
    if total_cost_inr > APPROVAL_LIMIT_OFFICER:
        return ["Purchase Manager"]
    return ["Store Officer"]


def policy_to_dict(policy: ActivePolicy) -> dict:
    return asdict(policy)

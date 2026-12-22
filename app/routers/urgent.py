"""Urgent procurement & Critical Thinking Twist evaluator (e.g., BRG-204 vs BRG204-A).

Strictly separates CONFIRMED FACTS from AI SUGGESTIONS, states explicit assumptions,
and NEVER assumes an unconfirmed substitute is compatible.
"""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models.tables import Compatibility, Machine, Part, Supplier, SupplierPart, User
from app.policy import (
    get_active_inventory_policy,
    get_incoming_supply,
    get_required_approvers,
    parse_as_of,
)
from app.routers.forecast import compute_forecast

router = APIRouter(prefix="/urgent", tags=["Urgent Procurement"])


class UrgentRequest(BaseModel):
    machine_id: str = Field(..., min_length=1)
    part_code: str = Field(..., min_length=1)
    qty_needed: int = Field(..., gt=0, le=10000)
    required_within_hours: int = Field(24, gt=0, le=720)
    as_of: Optional[str] = None


def _supplier_options(part_code: str, qty: int, required_days: float, db: Session) -> list[dict]:
    sps = db.query(SupplierPart).filter(SupplierPart.part_code == part_code).all()
    sups = {s.supplier_id: s for s in db.query(Supplier).all()}
    opts = []
    for sp in sps:
        sup = sups.get(sp.supplier_id)
        base_price = float(sp.current_price_inr or 0)
        extra_per_unit = float(sp.urgent_extra_cost_per_unit_inr or 0)
        eff_days = sp.urgent_delivery_days if sp.urgent_delivery_days is not None else sp.quoted_lead_days
        meets_deadline = eff_days is not None and eff_days <= required_days
        total_normal = round(base_price * qty, 2)
        total_urgent = round((base_price + extra_per_unit) * qty, 2)
        opts.append({
            "supplier_id": sp.supplier_id,
            "supplier_name": sup.name if sup else sp.supplier_id,
            "supplier_part_code": sp.supplier_part_code,
            "quoted_lead_days": sp.quoted_lead_days,
            "urgent_delivery_days": sp.urgent_delivery_days,
            "effective_delivery_days": eff_days,
            "meets_deadline": meets_deadline,
            "unit_price_inr": base_price,
            "urgent_extra_per_unit_inr": extra_per_unit,
            "total_normal_cost_inr": total_normal,
            "total_urgent_cost_inr": total_urgent,
            "extra_cost_total_inr": round(extra_per_unit * qty, 2),
            "terms_missing": sp.supplier_id == "S02",
            "terms_warning": (
                "Return and warranty terms NOT provided — refer to Purchase Manager."
                if sp.supplier_id == "S02"
                else None
            ),
            "required_approvers": get_required_approvers("urgent", total_urgent, False),
        })
    return opts


@router.post("/evaluate")
def evaluate_urgent(req: UrgentRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    part = db.query(Part).filter(Part.part_code == req.part_code).first()
    if not part:
        raise HTTPException(status_code=404, detail=f"Part '{req.part_code}' not found.")

    machine = db.query(Machine).filter(Machine.machine_id == req.machine_id).first()
    machine_label = f"{machine.machine_id} ({machine.machine_model})" if machine else req.machine_id

    ref_date = parse_as_of(req.as_of)
    policy = get_active_inventory_policy(ref_date)
    required_days = req.required_within_hours / 24.0

    usable = (part.system_qty or 0) - (part.reserved_qty or 0)
    supply = get_incoming_supply(part.part_code, db, ref_date, policy.exclude_overdue_incoming)
    immediate_shortage = max(0, req.qty_needed - usable)
    usable_covers_urgent = usable >= req.qty_needed
    remaining_usable_after_urgent = max(0, usable - req.qty_needed)

    fc = compute_forecast(part.part_code, db, ref_date.isoformat())
    forecast_30d = fc["forecast"]["30d"] if fc.get("forecast") else None
    # Later 30-day shortage after usable stock + confirmed incoming supply
    projected_30d_shortage = (
        max(0, round(forecast_30d - usable - supply["confirmed_incoming_qty"], 1))
        if forecast_30d is not None
        else None
    )

    direct_compat = (
        db.query(Compatibility)
        .filter(Compatibility.part_code == req.part_code, Compatibility.machine_id == req.machine_id)
        .first()
    )
    direct_status = direct_compat.status if direct_compat else "NO_RECORD"

    direct_options = _supplier_options(req.part_code, req.qty_needed, required_days, db)
    direct_can_meet = any(o["meets_deadline"] for o in direct_options)

    sub_rows = (
        db.query(Compatibility)
        .filter(Compatibility.substitute_for == req.part_code, Compatibility.machine_id == req.machine_id)
        .all()
    )
    alternatives = []
    for sr in sub_rows:
        sub_part = db.query(Part).filter(Part.part_code == sr.part_code).first()
        sub_opts = _supplier_options(sr.part_code, req.qty_needed, required_days, db)
        for opt in sub_opts:
            opt["required_approvers"] = get_required_approvers(
                "urgent",
                opt["total_urgent_cost_inr"],
                sr.status != "CONFIRMED",
            )
        alternatives.append({
            "part_code": sr.part_code,
            "description": sub_part.description if sub_part else sr.part_code,
            "compatibility_status": sr.status,
            "safe_to_fit_without_approval": sr.status == "CONFIRMED",
            "usable_qty": ((sub_part.system_qty or 0) - (sub_part.reserved_qty or 0)) if sub_part else 0,
            "warning": (
                "UNCONFIRMED substitute — do NOT assume compatibility! Written Maintenance Engineer approval required before ordering or fitting."
                if sr.status == "UNCONFIRMED"
                else "INCOMPATIBLE with this machine — DO NOT order or fit."
                if sr.status == "INCOMPATIBLE"
                else "Confirmed compatible substitute."
            ),
            "supplier_options": sub_opts,
        })

    assumptions = [
        f"Reserved units ({part.reserved_qty}) remain set aside for planned jobs and are not issued without Maintenance Manager approval.",
        f"Confirmed incoming POs ({supply['confirmed_incoming_qty']} units) arrive on their promised dates; overdue POs ({supply['overdue_incoming_qty']} units) are excluded.",
        "Unconfirmed substitutes are never treated as compatible without written Maintenance Engineer approval.",
    ]

    confirmed_facts = [
        f"Machine: {machine_label}. Requested: {req.qty_needed} × {part.part_code} within {req.required_within_hours}h ({required_days:.1f} days).",
        f"Current stock for {part.part_code}: system={part.system_qty}, reserved={part.reserved_qty}, usable={usable}.",
        (
            f"Usable stock ({usable}) CAN cover the urgent {req.qty_needed} units now (leaving {remaining_usable_after_urgent} usable; immediate shortage = 0)."
            if usable_covers_urgent
            else f"Immediate shortage for this breakdown: {immediate_shortage} unit(s)."
        ),
        f"Incoming open POs ({policy.version}): confirmed={supply['confirmed_incoming_qty']}, overdue excluded={supply['overdue_incoming_qty']}.",
        f"Direct compatibility on {req.machine_id}: {direct_status}.",
    ]
    if forecast_30d is not None:
        confirmed_facts.append(
            f"30-day demand forecast: {forecast_30d} units → later 30-day shortage after usable ({usable}) + confirmed POs ({supply['confirmed_incoming_qty']}) is {projected_30d_shortage} units."
        )

    approvals_needed = ["Purchase Manager (urgent procurement)"]
    if usable_covers_urgent:
        approvals_needed.append("Store Officer (issue from usable stock first)")
    elif (part.system_qty or 0) >= req.qty_needed and (part.reserved_qty or 0) > 0:
        approvals_needed.append("Maintenance Manager (only if releasing reserved stock from another planned job)")

    ai_suggestions = []
    if usable_covers_urgent:
        ai_suggestions.append(
            f"Issue {req.qty_needed} unit(s) from Available to Use stock now (leaving {remaining_usable_after_urgent} usable), "
            f"and prepare a draft replenishment Purchase Order to cover the later 30-day shortage ({projected_30d_shortage} units)."
        )
    else:
        ai_suggestions.append(
            f"Available to Use stock ({usable}) cannot cover {req.qty_needed} units — immediate shortage of {immediate_shortage} unit(s)."
        )

    if not direct_can_meet:
        ai_suggestions.append(
            f"No supplier of confirmed part {part.part_code} can deliver within {required_days:.1f} days."
        )
    if any(a["compatibility_status"] == "UNCONFIRMED" for a in alternatives):
        approvals_needed.append("Maintenance Engineer (written approval required for UNCONFIRMED substitute)")
        ai_suggestions.append(
            "An alternate/similar part can meet the deadline, but compatibility is UNCONFIRMED. Do NOT order or fit without Maintenance Engineer sign-off."
        )
    if any(a["compatibility_status"] == "INCOMPATIBLE" for a in alternatives):
        ai_suggestions.append("Incompatible alternative(s) excluded from safe options.")
    if any(o["terms_missing"] for a in alternatives for o in a["supplier_options"]) or any(o["terms_missing"] for o in direct_options):
        ai_suggestions.append("QuickSpares (S02) has missing return/warranty terms — refer to Purchase Manager before proceeding.")

    hide_sup = user.role == "Requester"
    if hide_sup:
        for alt in alternatives:
            alt["supplier_options"] = []

    return {
        "action_priority": "URGENT",
        "as_of_date": ref_date.isoformat(),
        "policy_version": policy.version,
        "request": {
            "machine_id": req.machine_id,
            "machine_label": machine_label,
            "part_code": part.part_code,
            "qty_needed": req.qty_needed,
            "required_within_hours": req.required_within_hours,
        },
        "stock_snapshot": {
            "system_qty": part.system_qty,
            "reserved_qty": part.reserved_qty,
            "usable_qty": usable,
            "usable_covers_urgent": usable_covers_urgent,
            "remaining_usable_after_urgent": remaining_usable_after_urgent,
            "immediate_shortage": immediate_shortage,
            "confirmed_incoming_qty": supply["confirmed_incoming_qty"],
            "overdue_incoming_qty": supply["overdue_incoming_qty"],
            "forecast_30d": forecast_30d,
            "projected_30d_shortage": projected_30d_shortage,
        },
        "assumptions": assumptions,
        "direct_compatibility": direct_status,
        "direct_supplier_options": [] if hide_sup else direct_options,
        "direct_supplier_can_meet_deadline": direct_can_meet,
        "alternatives": alternatives,
        "confirmed_facts": confirmed_facts,
        "ai_suggestions": ai_suggestions,
        "approvals_needed": list(dict.fromkeys(approvals_needed)),
        "requires_human_review": True,
        "no_auto_order_note": "System prepares recommendations/drafts only. Never places real orders or approves substitutes.",
    }


@router.get("/problem-statement-scenario")
def problem_statement_scenario(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Saved demo scenario for the Critical Thinking Twist (keeps normal forecast unchanged)."""
    system_qty = 12
    reserved_qty = 4
    usable_qty = system_qty - reserved_qty  # 8
    forecast_30d = 15
    open_order_qty = 5
    open_order_lead_days = 12
    urgent_qty = 3
    required_within_hours = 24

    immediate_shortage = max(0, urgent_qty - usable_qty)  # 0
    remaining_usable_after_urgent = max(0, usable_qty - urgent_qty)  # 5

    # Two explicit assumptions for whether the 30-day forecast (15) already includes the 3 urgent parts:
    shortage_if_15_includes_3 = max(0, forecast_30d - (usable_qty + open_order_qty))  # 15 - 13 = 2
    shortage_if_15_excludes_3 = max(0, (forecast_30d + urgent_qty) - (usable_qty + open_order_qty))  # 18 - 13 = 5

    hide_sup = user.role == "Requester"
    sub_opts = [] if hide_sup else _supplier_options("BRG204-A", urgent_qty, required_within_hours / 24.0, db)
    for opt in sub_opts:
        opt["required_approvers"] = get_required_approvers("urgent", opt["total_urgent_cost_inr"], True)

    direct_opts = [] if hide_sup else _supplier_options("BRG-204", urgent_qty, required_within_hours / 24.0, db)

    return {
        "scenario_label": "Problem statement scenario",
        "part_code": "BRG-204",
        "machine_id": "M01",
        "stock_snapshot": {
            "system_qty": system_qty,
            "reserved_qty": reserved_qty,
            "usable_qty": usable_qty,
            "forecast_30d": forecast_30d,
            "open_order_qty": open_order_qty,
            "open_order_lead_days": open_order_lead_days,
            "urgent_qty_needed": urgent_qty,
            "required_within_hours": required_within_hours,
            "immediate_shortage": immediate_shortage,
            "remaining_usable_after_urgent": remaining_usable_after_urgent,
        },
        "shortage_scenarios": [
            {
                "assumption": "30-day forecast (15) ALREADY includes the 3 urgent parts",
                "total_30d_demand": forecast_30d,
                "total_30d_supply": usable_qty + open_order_qty,
                "shortage_30d": shortage_if_15_includes_3,
                "explanation": "8 usable + 5 on open order (12d) = 13 supply vs 15 total demand → 2 units short over 30 days.",
            },
            {
                "assumption": "30-day forecast (15) does NOT include the 3 urgent parts",
                "total_30d_demand": forecast_30d + urgent_qty,
                "total_30d_supply": usable_qty + open_order_qty,
                "shortage_30d": shortage_if_15_excludes_3,
                "explanation": "8 usable + 5 on open order (12d) = 13 supply vs 18 total demand (15 + 3 urgent) → 5 units short over 30 days.",
            },
        ],
        "options": [
            {
                "option": "1. Issue 3 × BRG-204 from Available to Use stock now",
                "meets_24h": True,
                "status": "CONFIRMED",
                "detail": "Uses 3 of the 8 usable units immediately (leaving 5 usable, 4 reserved untouched).",
            },
            {
                "option": "2. Replenish BRG-204 from regular supplier (S01)",
                "meets_24h": False,
                "status": "CONFIRMED",
                "detail": f"12-day delivery (too late for 24h), covers later 30-day shortage ({shortage_if_15_includes_3} or {shortage_if_15_excludes_3} units).",
                "supplier_options": direct_opts,
            },
            {
                "option": "3. Alternate part BRG204-A available tomorrow",
                "meets_24h": True,
                "status": "UNCONFIRMED",
                "detail": "1-day delivery available, but compatibility with M01 is UNCONFIRMED (and S02 lacks return/warranty terms). Do NOT assume it fits.",
                "supplier_options": sub_opts,
            },
        ],
        "approvals_needed": [
            "Store Officer — issue 3 × BRG-204 from usable stock first (and approve routine replenishment PO ≤ ₹10,000)",
            "Purchase Manager — review urgent procurement and missing S02 return/warranty terms (and approve ₹10,001–₹50,000)",
            "Maintenance Engineer — required written compatibility approval before ordering or fitting UNCONFIRMED BRG204-A",
            "Maintenance Manager — required only if releasing any of the 4 reserved units",
        ],
        "no_auto_order_note": "Saved demo scenario only; normal forecast is unchanged and no real order is placed.",
    }

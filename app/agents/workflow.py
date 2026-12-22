"""Multi-agent coordinator with limited, role-based tool access.

Agents:
  1. DemandInventoryAgent   -> ONLY inventory, forecast, stockout, overstock, breakdown tools
  2. ProcurementSearchAgent -> ONLY search, compatibility, supplier comparison, policy RAG tools
  3. Coordinator            -> merges outputs, separates required part vs proposed substitute,
                               separates confirmed facts vs AI suggestions, starts with a
                               direct answer, and routes uncertain/high-risk cases to human review.
"""
import re
from typing import Optional

from sqlalchemy.orm import Session

from app.models.tables import Compatibility, Machine, Part, PurchaseOrder, SupplierPart
from app.policy import get_active_inventory_policy, get_required_approvers, parse_as_of
from app.rag import retrieve_policy
from app.routers.forecast import compute_forecast
from app.routers.overstock import _score_part
from app.routers.parts import search_parts
from app.routers.stockout import compute_stockout
from app.routers.suppliers import compare_suppliers_for_part


class DemandInventoryAgent:
    """Role-scoped agent: analyses usage, stock, reservations, breakdowns, forecasts."""
    NAME = "DemandInventoryAgent"
    ALLOWED_TOOLS = {
        "get_stockout_status",
        "get_demand_forecast",
        "get_overstock_risk",
    }

    def run(self, part_code: Optional[str], db: Session, as_of: str, include_overstock: bool = True) -> dict:
        trace = []
        if not part_code:
            return {"agent": self.NAME, "allowed_tools": sorted(self.ALLOWED_TOOLS), "trace": trace, "findings": None}

        part = db.query(Part).filter(Part.part_code == part_code).first()
        if not part:
            return {"agent": self.NAME, "allowed_tools": sorted(self.ALLOWED_TOOLS), "trace": trace, "findings": None}

        stockout = compute_stockout(part, db, as_of)
        trace.append({
            "agent": self.NAME,
            "tool": "get_stockout_status",
            "input": {"part_code": part_code, "as_of": as_of},
            "result_summary": f"usable={stockout['usable_qty']}, reserved={stockout['reserved_qty']}, confirmed_po={stockout['confirmed_incoming_qty']}, breakdown={stockout['open_breakdown_qty']}, reorder={stockout['suggested_reorder_qty']}",
        })

        forecast = compute_forecast(part_code, db, as_of)
        f30 = forecast["forecast"]["30d"] if forecast.get("forecast") else None
        trace.append({
            "agent": self.NAME,
            "tool": "get_demand_forecast",
            "input": {"part_code": part_code, "as_of": as_of},
            "result_summary": f"30d={f30}, history_weeks={forecast['data_points_weeks']}",
        })

        overstock = None
        if include_overstock:
            overstock = _score_part(part, db, as_of)
            trace.append({
                "agent": self.NAME,
                "tool": "get_overstock_risk",
                "input": {"part_code": part_code, "as_of": as_of},
                "result_summary": f"risk={overstock['overstock_risk']}, cover_days={overstock['stock_cover_days']}",
            })

        return {
            "agent": self.NAME,
            "allowed_tools": sorted(self.ALLOWED_TOOLS),
            "trace": trace,
            "findings": {
                "stockout": stockout,
                "forecast": forecast,
                "overstock": overstock,
            },
        }


class ProcurementSearchAgent:
    """Role-scoped agent: searches catalogue, checks compatibility, compares suppliers, retrieves policy."""
    NAME = "ProcurementSearchAgent"
    ALLOWED_TOOLS = {
        "search_parts",
        "check_compatibility",
        "compare_suppliers",
        "retrieve_policy_docs",
    }

    def check_compat(self, part_code: str, machine_id: Optional[str], db: Session) -> dict:
        q = db.query(Compatibility).filter(Compatibility.part_code == part_code)
        if machine_id:
            q = q.filter(Compatibility.machine_id == machine_id)
        rows = q.all()
        if not rows:
            return {
                "part_code": part_code,
                "machine_id": machine_id,
                "status": "NO_RECORD",
                "substitute_for": None,
                "records": [],
            }
        statuses = [r.status for r in rows]
        primary = "INCOMPATIBLE" if "INCOMPATIBLE" in statuses else ("UNCONFIRMED" if "UNCONFIRMED" in statuses else "CONFIRMED")
        return {
            "part_code": part_code,
            "machine_id": machine_id,
            "status": primary,
            "substitute_for": next((r.substitute_for for r in rows if r.substitute_for), None),
            "records": [{"machine_id": r.machine_id, "status": r.status, "substitute_for": r.substitute_for} for r in rows],
        }

    def run(
        self,
        query: str,
        required_part: Optional[str],
        substitute_part: Optional[str],
        machine_id: Optional[str],
        is_urgent: bool,
        db: Session,
        as_of: str,
    ) -> dict:
        trace = []
        raw_matches = search_parts(q=query, machine_id=machine_id, db=db)

        # For urgent requests with identified part(s), filter out unrelated catalog items
        if is_urgent and (required_part or substitute_part):
            relevant = {p for p in (required_part, substitute_part) if p}
            matches = [m for m in raw_matches if m["part_code"] in relevant]
        else:
            matches = raw_matches[:5]

        trace.append({
            "agent": self.NAME,
            "tool": "search_parts",
            "input": {"q": query, "machine_id": machine_id},
            "result_summary": f"{len(matches)} relevant match(es)",
        })

        target = required_part or (matches[0]["part_code"] if matches else None)

        req_compat = None
        if target:
            req_compat = self.check_compat(target, machine_id, db)
            trace.append({
                "agent": self.NAME,
                "tool": "check_compatibility",
                "input": {"part_code": target, "machine_id": machine_id},
                "result_summary": f"status={req_compat['status']}",
            })

        sup_compare = None
        if target:
            try:
                sup_compare = compare_suppliers_for_part(target, db)
                trace.append({
                    "agent": self.NAME,
                    "tool": "compare_suppliers",
                    "input": {"part_code": target},
                    "result_summary": f"{len(sup_compare['supplier_options'])} supplier option(s)",
                })
            except Exception:
                sup_compare = None

        sub_compat = None
        sub_sup_compare = None
        if substitute_part:
            sub_compat = self.check_compat(substitute_part, machine_id, db)
            trace.append({
                "agent": self.NAME,
                "tool": "check_compatibility",
                "input": {"part_code": substitute_part, "machine_id": machine_id},
                "result_summary": f"status={sub_compat['status']}",
            })
            try:
                sub_sup_compare = compare_suppliers_for_part(substitute_part, db)
                trace.append({
                    "agent": self.NAME,
                    "tool": "compare_suppliers",
                    "input": {"part_code": substitute_part},
                    "result_summary": f"{len(sub_sup_compare['supplier_options'])} supplier option(s)",
                })
            except Exception:
                sub_sup_compare = None

        rag = retrieve_policy(query=query, as_of=as_of, top_k=4)
        trace.append({
            "agent": self.NAME,
            "tool": "retrieve_policy_docs",
            "input": {"query": query, "as_of": as_of},
            "result_summary": f"{len(rag['citations'])} citation(s) [{rag['ai_mode']}]",
        })

        return {
            "agent": self.NAME,
            "allowed_tools": sorted(self.ALLOWED_TOOLS),
            "trace": trace,
            "findings": {
                "search_matches": matches,
                "required_compatibility": req_compat,
                "supplier_comparison": sup_compare,
                "substitute_compatibility": sub_compat,
                "substitute_suppliers": sub_sup_compare,
                "policy_rag": rag,
            },
        }


def _extract_entities(text: str, db: Session) -> tuple[Optional[str], Optional[str], Optional[str], Optional[int]]:
    """Dynamically extract (required_part, proposed_substitute, machine_id, qty) from query + DB."""
    text_u = text.upper()
    parts = [p.part_code for p in db.query(Part).all()]
    machines = [m.machine_id for m in db.query(Machine).all()]

    # Find all mentioned part codes in order of appearance (longest-first to avoid prefix collisions)
    found_spans: list[tuple[int, str]] = []
    occupied: list[tuple[int, int]] = []
    for code in sorted(parts, key=len, reverse=True):
        cu = code.upper()
        idx = text_u.find(cu)
        if idx == -1:
            continue
        end = idx + len(cu)
        if any(not (end <= s or idx >= e) for s, e in occupied):
            continue
        occupied.append((idx, end))
        found_spans.append((idx, code))
    found_spans.sort(key=lambda x: x[0])
    mentioned_parts = [c for _, c in found_spans]

    found_machine = None
    for mid in machines:
        if mid.upper() in text_u:
            found_machine = mid
            break

    required_part: Optional[str] = None
    proposed_substitute: Optional[str] = None

    if len(mentioned_parts) >= 2:
        p1, p2 = mentioned_parts[0], mentioned_parts[1]
        # Determine role from DB Compatibility substitute_for relationship first
        c_p2_sub = db.query(Compatibility).filter(Compatibility.part_code == p2, Compatibility.substitute_for == p1).first()
        c_p1_sub = db.query(Compatibility).filter(Compatibility.part_code == p1, Compatibility.substitute_for == p2).first()
        if c_p2_sub:
            required_part, proposed_substitute = p1, p2
        elif c_p1_sub:
            required_part, proposed_substitute = p2, p1
        else:
            # Fall back to query phrasing ("use X instead", "substitute X", etc.)
            instead_m = re.search(r"\b(?:use|try|substitute|replace\s+with)\s+([A-Z0-9-]+)\s*(?:instead|as\s+a\s+substitute)?", text_u)
            if instead_m and instead_m.group(1) == p1.upper():
                required_part, proposed_substitute = p2, p1
            else:
                required_part, proposed_substitute = p1, p2
    elif len(mentioned_parts) == 1:
        p1 = mentioned_parts[0]
        # Check if the single mentioned part is itself a substitute_for another part
        sub_row = db.query(Compatibility).filter(Compatibility.part_code == p1, Compatibility.substitute_for.isnot(None)).first()
        if sub_row and any(w in text.lower() for w in ("instead", "substitute", "alternate")):
            required_part = sub_row.substitute_for
            proposed_substitute = p1
        else:
            required_part = p1

    qty_m = re.search(r"\b(?:need|qty|order|buy|require[sd]?)\s*(\d+)\b", text, re.IGNORECASE)
    found_qty = int(qty_m.group(1)) if qty_m else None
    return required_part, proposed_substitute, found_machine, found_qty


def run_coordinator(
    query: str,
    db: Session,
    as_of: Optional[str] = None,
    part_code: Optional[str] = None,
    machine_id: Optional[str] = None,
    user_role: Optional[str] = None,
) -> dict:
    ref_date = parse_as_of(as_of)
    policy = get_active_inventory_policy(ref_date)
    ql = query.lower()
    is_urgent = any(w in ql for w in ("urgent", "breakdown", "failed", "stopped", "stop", "emergency", "24 hour", "tomorrow", "asap"))

    # Role-based restriction checks
    if any(w in ql for w in ("manage user", "list user", "all user", "user account", "change role", "change user")) and user_role != "Admin":
        return {
            "query": query,
            "as_of_date": ref_date.isoformat(),
            "policy_version": policy.version,
            "action_priority": "ROUTINE",
            "is_unrelated": False,
            "direct_answer": f"Your permission ({user_role or 'current user'}) cannot view or manage user accounts. Only the Admin can open Manage Users.",
            "extracted": {"part_code": None, "proposed_substitute": None, "machine_id": None, "qty": None},
            "required_part_summary": None,
            "substitute_assessment": None,
            "confirmed_facts": ["Access restricted: Manage Users is Admin-only."],
            "ai_suggestions": ["Ask an Admin if a team member's User Permission needs to be updated."],
            "route_to_human_review": False,
            "human_review_reasons": [],
            "agent_trace": [],
            "agents": {},
            "ai_mode": "local_fallback",
            "fallback_reason": None,
            "policy_answer": "",
        }

    ext_req, ext_sub, ext_machine, ext_qty = _extract_entities(query, db)
    target_part = part_code or ext_req
    substitute_part = ext_sub if (ext_sub and ext_sub != target_part) else None
    target_machine = machine_id or ext_machine

    # Intent classification for general topics when no specific part code was requested
    is_orders_query = (
        not target_part
        and any(w in ql for w in ("purchase order", "pending order", "waiting for approval", "awaiting approval", "draft order"))
    )
    is_overstock_list_query = (
        not target_part
        and any(w in ql for w in ("too much stock", "overstock", "excess stock", "excess inventory"))
    )
    is_policy_query = (
        not target_part
        and any(w in ql for w in ("rule", "policy", "approve", "approval", "limit", "50,000", "50000", "10,000", "10000", "return term", "warranty", "price rise", "25%"))
    )
    is_search_query = (
        not target_part
        and any(w in ql for w in ("find ", "search ", "look up", "called "))
    )

    if is_orders_query:
        pending = (
            db.query(PurchaseOrder)
            .filter(PurchaseOrder.status.in_(("pending_approval", "draft")))
            .order_by(PurchaseOrder.po_id.asc())
            .all()
        )
        facts: list[str] = []
        for po in pending:
            sp = db.query(SupplierPart).filter(SupplierPart.part_code == po.part_code, SupplierPart.supplier_id == po.supplier_id).first()
            part_obj = db.query(Part).filter(Part.part_code == po.part_code).first()
            unit_p = (sp.current_price_inr if sp and sp.current_price_inr is not None else (part_obj.unit_price_inr if part_obj else 0)) or 0
            if po.order_type == "urgent" and sp and sp.urgent_extra_cost_per_unit_inr:
                unit_p += sp.urgent_extra_cost_per_unit_inr
            total = round(float(unit_p) * (po.qty_ordered or 0), 2)
            has_unconf = db.query(Compatibility).filter(Compatibility.part_code == po.part_code, Compatibility.status == "UNCONFIRMED").first() is not None
            req_apps = get_required_approvers(po.order_type or "routine", total, has_unconf)
            facts.append(f"{po.po_id}: {po.qty_ordered} × {po.part_code} ({po.order_type}, ₹{total:,.0f}) — needs {', '.join(req_apps)}")

        role_note = (
            f"Your permission ({user_role}) is view-only and cannot approve orders or confirm substitutes."
            if user_role in ("Requester", "Admin", None)
            else f"Your permission ({user_role}) can review and act on matching orders in Orders & Urgent Requests."
        )
        ans = (
            f"There are {len(pending)} purchase order(s) waiting for approval. {role_note}"
            if pending
            else f"No purchase orders are currently waiting for approval (0 pending). {role_note}"
        )
        return {
            "query": query,
            "as_of_date": ref_date.isoformat(),
            "policy_version": policy.version,
            "action_priority": "ROUTINE",
            "is_unrelated": False,
            "direct_answer": ans,
            "extracted": {"part_code": None, "proposed_substitute": None, "machine_id": None, "qty": None},
            "required_part_summary": None,
            "substitute_assessment": None,
            "confirmed_facts": facts or ["0 purchase orders with status pending_approval or draft."],
            "ai_suggestions": ["The AI Helper never approves or places orders. Open Orders & Urgent Requests to review."],
            "route_to_human_review": len(pending) > 0,
            "human_review_reasons": ["Human approval required for pending Purchase Orders."] if pending else [],
            "agent_trace": [{"agent": "DemandInventoryAgent", "tool": "get_stockout_status", "input": {"status": "pending_approval"}, "result_summary": f"{len(pending)} pending PO(s)"}],
            "agents": {},
            "ai_mode": "local_fallback",
            "fallback_reason": None,
            "policy_answer": "",
        }

    if is_overstock_list_query:
        all_parts = db.query(Part).order_by(Part.part_code.asc()).all()
        scored = [_score_part(p, db, ref_date.isoformat()) for p in all_parts]
        high = [s for s in scored if s["overstock_risk"] == "HIGH"]
        med = [s for s in scored if s["overstock_risk"] == "MEDIUM"]
        facts = [
            f"{s['part_code']} ({s['description']}): HIGH risk — {s['usable_qty']} usable, cover={s['stock_cover_days'] if s['stock_cover_days'] is not None else 'no recent use'}d ({s['contributing_factors'][0]})"
            for s in high
        ] + [
            f"{s['part_code']} ({s['description']}): MEDIUM risk — {s['usable_qty']} usable, cover={s['stock_cover_days']}d"
            for s in med
        ]
        high_codes = ", ".join(s["part_code"] for s in high) or "none"
        med_codes = ", ".join(s["part_code"] for s in med) or "none"
        ans = f"Under Rules {policy.version}, {len(high)} part(s) have HIGH Too Much Stock risk ({high_codes}) and {len(med)} part(s) have MEDIUM risk ({med_codes})."
        return {
            "query": query,
            "as_of_date": ref_date.isoformat(),
            "policy_version": policy.version,
            "action_priority": "ROUTINE",
            "is_unrelated": False,
            "direct_answer": ans,
            "extracted": {"part_code": None, "proposed_substitute": None, "machine_id": None, "qty": None},
            "required_part_summary": None,
            "substitute_assessment": None,
            "confirmed_facts": facts,
            "ai_suggestions": ["Pause or reduce future orders for HIGH-risk parts; critical low-use spares still need Maintenance Engineer review before reduction."],
            "route_to_human_review": any(s.get("requires_engineer_review") for s in high),
            "human_review_reasons": ["High-criticality low-use spares require Maintenance Engineer review before reducing stock."] if any(s.get("requires_engineer_review") for s in high) else [],
            "agent_trace": [{"agent": "DemandInventoryAgent", "tool": "get_overstock_risk", "input": {"as_of": ref_date.isoformat()}, "result_summary": f"{len(high)} HIGH, {len(med)} MEDIUM"}],
            "agents": {},
            "ai_mode": "local_fallback",
            "fallback_reason": None,
            "policy_answer": "",
        }

    proc_agent = ProcurementSearchAgent()
    proc_out = proc_agent.run(query, target_part, substitute_part, target_machine, is_urgent, db, ref_date.isoformat())

    # Check if query is unrelated to spare parts / inventory / procurement / rules
    domain_keywords = (
        "part", "spare", "stock", "usable", "available", "reserved", "demand", "need",
        "forecast", "usage", "order", "po", "purchase", "approve", "approval", "supplier",
        "deliver", "delivery", "lead", "price", "overstock", "excess", "too much",
        "obsolete", "urgent", "breakdown", "machine", "fit", "compatible", "substitute",
        "rule", "policy", "document", "bearing", "sensor", "belt", "valve", "filter",
        "motor", "seal", "gasket", "stock-out", "reorder", "50,000", "10,000", "₹", "inr", "rs",
    )
    top_match_score = proc_out["findings"]["search_matches"][0].get("match_score", 0) if proc_out["findings"]["search_matches"] else 0
    if not target_part and not substitute_part and not target_machine and not any(k in ql for k in domain_keywords) and top_match_score < 0.35:
        return {
            "query": query,
            "as_of_date": ref_date.isoformat(),
            "policy_version": policy.version,
            "action_priority": "ROUTINE",
            "is_unrelated": True,
            "direct_answer": "I can only help with your spare parts — such as Parts & Stock, Expected Demand, Urgent Breakdowns, Part Search, Suppliers, Orders, Too Much Stock, Company Rules, or Reading a Message. Choose a topic from the menu below.",
            "extracted": {"part_code": None, "proposed_substitute": None, "machine_id": None, "qty": None},
            "required_part_summary": None,
            "substitute_assessment": None,
            "confirmed_facts": [],
            "ai_suggestions": ["Pick one of the 9 topics in the Help Menu to get started."],
            "route_to_human_review": False,
            "human_review_reasons": [],
            "agent_trace": [],
            "agents": {},
            "ai_mode": "local_fallback",
            "fallback_reason": None,
            "policy_answer": "",
        }

    # Policy-only question (no specific part code) -> return RAG answer directly without hijacking with a random part
    if is_policy_query:
        rag = proc_out["findings"]["policy_rag"]
        cites = [f"{c['text']} ({c['filename']}, {c['version']}, eff {c['effective_from'] or '—'})" for c in rag.get("citations", [])]
        return {
            "query": query,
            "as_of_date": ref_date.isoformat(),
            "policy_version": policy.version,
            "action_priority": "ROUTINE",
            "is_unrelated": False,
            "direct_answer": rag["answer"],
            "extracted": {"part_code": None, "proposed_substitute": None, "machine_id": None, "qty": None},
            "required_part_summary": None,
            "substitute_assessment": None,
            "confirmed_facts": cites,
            "ai_suggestions": ["Follow the cited company rule. The AI Helper never approves or places orders."],
            "route_to_human_review": False,
            "human_review_reasons": [],
            "agent_trace": [t for t in proc_out["trace"] if t["tool"] == "retrieve_policy_docs"],
            "agents": {"procurement_search": proc_out},
            "ai_mode": rag["ai_mode"],
            "fallback_reason": rag.get("fallback_reason"),
            "policy_answer": rag["answer"],
        }

    # Part-search question (no exact part code named) -> list matching parts clearly
    if is_search_query and proc_out["findings"]["search_matches"]:
        matches = proc_out["findings"]["search_matches"][:5]
        top_m = matches[0]
        facts = [
            f"{m['part_code']}: {m['description']} (common name: {m.get('common_name') or '—'}, score={m.get('match_score')})"
            + (f" — {m['compatibility_warning']}" if m.get("requires_confirmation") else "")
            for m in matches
        ]
        ans = f"Top match: {top_m['part_code']} — {top_m['description']} (common name: {top_m.get('common_name') or '—'}). Found {len(matches)} matching part(s)."
        return {
            "query": query,
            "as_of_date": ref_date.isoformat(),
            "policy_version": policy.version,
            "action_priority": "ROUTINE",
            "is_unrelated": False,
            "direct_answer": ans,
            "extracted": {"part_code": top_m["part_code"], "proposed_substitute": None, "machine_id": target_machine, "qty": ext_qty},
            "required_part_summary": None,
            "substitute_assessment": None,
            "confirmed_facts": facts,
            "ai_suggestions": ["Open Part Search or Parts & Stock to inspect machine compatibility before ordering."],
            "route_to_human_review": any(m.get("requires_confirmation") for m in matches),
            "human_review_reasons": ["Verify machine compatibility before using or ordering a matched part."] if any(m.get("requires_confirmation") for m in matches) else [],
            "agent_trace": [t for t in proc_out["trace"] if t["tool"] == "search_parts"],
            "agents": {"procurement_search": proc_out},
            "ai_mode": proc_out["findings"]["policy_rag"]["ai_mode"],
            "fallback_reason": proc_out["findings"]["policy_rag"].get("fallback_reason"),
            "policy_answer": proc_out["findings"]["policy_rag"]["answer"],
        }

    if not target_part and proc_out["findings"]["search_matches"]:
        target_part = proc_out["findings"]["search_matches"][0]["part_code"]

    dem_agent = DemandInventoryAgent()
    # Leave out overstock analysis/advice for urgent requests
    dem_out = dem_agent.run(target_part, db, ref_date.isoformat(), include_overstock=not is_urgent)

    confirmed_facts: list[str] = []
    ai_suggestions: list[str] = []
    human_review_reasons: list[str] = []

    req_compat = proc_out["findings"]["required_compatibility"]
    req_sup = proc_out["findings"]["supplier_comparison"]
    sub_compat = proc_out["findings"]["substitute_compatibility"]
    sub_sup = proc_out["findings"]["substitute_suppliers"]

    # 1. Required Part Facts (shown first)
    required_summary = None
    if dem_out["findings"]:
        st = dem_out["findings"]["stockout"]
        ov = dem_out["findings"]["overstock"]
        fc = dem_out["findings"]["forecast"]

        compat_status = req_compat["status"] if req_compat else "NO_RECORD"
        if target_machine:
            confirmed_facts.append(f"Compatibility check: {st['part_code']} for {target_machine} is {compat_status}.")

        confirmed_facts.append(
            f"Required part {st['part_code']} stock: system={st['system_qty']}, physical={st['physical_qty']}, "
            f"reserved={st['reserved_qty']}, usable={st['usable_qty']}."
        )
        confirmed_facts.append(
            f"Required part {st['part_code']} incoming POs ({policy.version}): confirmed={st['confirmed_incoming_qty']}, "
            f"overdue excluded={st['overdue_incoming_qty']}."
        )
        if st["open_breakdown_qty"] > 0:
            is_urgent = True
            confirmed_facts.append(
                f"Open breakdown job(s) for {st['part_code']}: {', '.join(st['open_breakdown_jobs'])} ({st['open_breakdown_qty']} unit(s))."
            )

        if req_sup and req_sup["supplier_options"] and user_role != "Requester":
            sup_bits = [
                f"{o['supplier_name']} ({o['supplier_id']}): ₹{o['current_price_inr']}, quoted lead {o['quoted_lead_days']}d"
                + (f", urgent {o['urgent_delivery_days']}d (+₹{o['urgent_extra_cost_per_unit_inr']}/unit)" if o["urgent_delivery_days"] else "")
                for o in req_sup["supplier_options"]
            ]
            confirmed_facts.append(f"Required part {st['part_code']} supplier(s): {'; '.join(sup_bits)}.")

        required_summary = {
            "part_code": st["part_code"],
            "machine_id": target_machine,
            "compatibility_status": compat_status,
            "usable_qty": st["usable_qty"],
            "reserved_qty": st["reserved_qty"],
            "confirmed_incoming_qty": st["confirmed_incoming_qty"],
            "overdue_incoming_qty": st["overdue_incoming_qty"],
            "open_breakdown_qty": st["open_breakdown_qty"],
            "lead_time_days": st["lead_time_days"],
            "suggested_reorder_qty": st["suggested_reorder_qty"],
            "supplier_options": [] if user_role == "Requester" else (req_sup["supplier_options"] if req_sup else []),
        }

        if fc.get("has_history") and fc.get("forecast"):
            f_vals = fc["forecast"]
            u30 = (fc.get("uncertainty") or {}).get("30d") or {}
            rng_txt = f" (likely range {u30['low']}–{u30['high']})" if u30 else ""
            confirmed_facts.append(
                f"Expected need for {st['part_code']} ({policy.version}): "
                f"7d={f_vals['7d']}, 30d={f_vals['30d']}{rng_txt}, 90d={f_vals['90d']}."
            )

        if st["count_mismatch"]:
            human_review_reasons.append(f"Physical count mismatch on {st['part_code']} (verify before ordering).")
        if st["overdue_incoming_qty"] > 0:
            human_review_reasons.append(f"Overdue PO(s) {', '.join(st['overdue_pos'])} not counted as confirmed supply.")
        if not fc["has_history"]:
            human_review_reasons.append(f"No usage history for {st['part_code']}; ML forecast unavailable.")
        if fc["low_history_warning"] and fc["has_history"]:
            human_review_reasons.append(f"Low usage history ({fc['data_points_weeks']} weeks) for {st['part_code']}.")
        if ov and ov["requires_engineer_review"]:
            human_review_reasons.append(f"{st['part_code']} is a HIGH-criticality low-use spare — Maintenance Engineer review required.")

        if st["suggested_reorder_qty"] > 0:
            ai_suggestions.append(
                f"Create a draft PO for {st['part_code']} (suggested {st['suggested_reorder_qty']} units under {policy.version}) for human approval."
            )
        if not is_urgent and ov:
            for ctl in ov["suggested_controls"]:
                ai_suggestions.append(f"Overstock control ({ov['overstock_risk']}): {ctl}")

    # 2. Proposed Substitute Assessment (kept strictly separate!)
    substitute_assessment = None
    if substitute_part:
        sub_p = db.query(Part).filter(Part.part_code == substitute_part).first()
        sub_usable = ((sub_p.system_qty or 0) - (sub_p.reserved_qty or 0)) if sub_p else 0
        sub_status = sub_compat["status"] if sub_compat else "NO_RECORD"
        sub_opts = sub_sup["supplier_options"] if sub_sup else []

        if sub_status == "CONFIRMED":
            sub_verdict = f"{substitute_part} is CONFIRMED compatible" + (f" for {target_machine}." if target_machine else ".")
        elif sub_status == "INCOMPATIBLE":
            sub_verdict = f"Do NOT use {substitute_part} — it is marked INCOMPATIBLE" + (f" with {target_machine}." if target_machine else ".")
            human_review_reasons.append(f"Proposed substitute {substitute_part} is INCOMPATIBLE — blocked.")
        else:
            sub_verdict = f"Do NOT use {substitute_part} without written Maintenance Engineer approval — compatibility is {sub_status}" + (f" for {target_machine}." if target_machine else ".")
            human_review_reasons.append(f"Proposed substitute {substitute_part} is {sub_status} — written Maintenance Engineer approval required.")

        confirmed_facts.append(
            f"Proposed substitute {substitute_part}: compatibility={sub_status}"
            + (f" on {target_machine}" if target_machine else "")
            + f", usable stock={sub_usable}."
        )
        if sub_opts and user_role != "Requester":
            for opt in sub_opts:
                confirmed_facts.append(
                    f"Substitute {substitute_part} supplier {opt['supplier_name']} ({opt['supplier_id']}): "
                    f"₹{opt['current_price_inr']}, quoted {opt['quoted_lead_days']}d"
                    + (f", urgent {opt['urgent_delivery_days']}d (+₹{opt['urgent_extra_cost_per_unit_inr']}/unit)" if opt["urgent_delivery_days"] else "")
                    + (" [return/warranty terms missing]" if opt["terms_missing"] else "")
                )
                if opt["terms_missing"]:
                    human_review_reasons.append(f"Supplier {opt['supplier_id']} missing return/warranty terms — Purchase Manager review.")
                if opt["price_alert"]:
                    human_review_reasons.append(f"Supplier {opt['supplier_id']} price rose +{opt['price_change_pct']}% (>25%) — Purchase Manager review.")

        substitute_assessment = {
            "part_code": substitute_part,
            "machine_id": target_machine,
            "compatibility_status": sub_status,
            "usable_qty": sub_usable,
            "can_use_without_approval": sub_status == "CONFIRMED",
            "verdict": sub_verdict,
            "supplier_options": [] if user_role == "Requester" else sub_opts,
        }

    # Only add search_matches warnings when no explicit substitute assessment already covered them
    if not substitute_assessment:
        for m in proc_out["findings"]["search_matches"]:
            if m["requires_confirmation"]:
                human_review_reasons.append(f"Match {m['part_code']} requires compatibility confirmation ({m['compatibility_warning']}).")

    if any(w in query.lower() for w in ("auto order", "automatically order", "place order", "buy now", "approve automatically")):
        human_review_reasons.append("Policy prohibits automatic ordering or AI approval — draft PO only; authorized human approval required.")

    if is_urgent:
        human_review_reasons.append("Urgent/breakdown request requires Purchase Manager (or Plant Head > ₹50,000) approval.")

    # 3. Build short Direct Answer at the top
    answer_parts: list[str] = []
    if substitute_assessment:
        answer_parts.append(substitute_assessment["verdict"])
    if required_summary:
        fc_data = (dem_out["findings"] or {}).get("forecast") or {}
        st_data = (dem_out["findings"] or {}).get("stockout") or {}
        is_demand_q = any(w in ql for w in ("expected need", "demand", "forecast", "next 30", "next 7", "next 90")) and not ext_machine
        is_supplier_q = any(w in ql for w in ("supplier", "deliver", "fastest", "lead time")) and not ext_machine
        is_stock_q = any(w in ql for w in ("how many", "available to use", "usable", "in stock", "reserved")) and not ext_machine and not any(w in ql for w in ("urgent", "breakdown", "24 hour"))

        if not substitute_assessment and is_demand_q and fc_data.get("has_history") and fc_data.get("forecast"):
            f_vals = fc_data["forecast"]
            u30 = (fc_data.get("uncertainty") or {}).get("30d") or {}
            rng_txt = f" (likely range {u30['low']}–{u30['high']})" if u30 else ""
            brk_txt = f" Includes {required_summary['open_breakdown_qty']} unit(s) from open breakdown jobs." if required_summary["open_breakdown_qty"] else ""
            answer_parts.append(
                f"Expected need for {required_summary['part_code']} in the next 30 days is {f_vals['30d']} units{rng_txt} "
                f"(7 days: {f_vals['7d']}, 90 days: {f_vals['90d']}).{brk_txt}"
            )
        elif not substitute_assessment and is_supplier_q and required_summary["supplier_options"]:
            opts = sorted(
                required_summary["supplier_options"],
                key=lambda o: (o.get("urgent_delivery_days") or o.get("quoted_lead_days") or 999, o.get("current_price_inr") or 999999),
            )
            best = opts[0]
            fast_days = best.get("urgent_delivery_days") or best.get("quoted_lead_days")
            urg_txt = f" (urgent {best['urgent_delivery_days']}d with +₹{best['urgent_extra_cost_per_unit_inr']}/unit extra)" if best.get("urgent_delivery_days") else ""
            answer_parts.append(
                f"Fastest supplier for {required_summary['part_code']}: {best['supplier_name']} ({best['supplier_id']}) — "
                f"{fast_days} day(s) delivery at ₹{best['current_price_inr']}/unit{urg_txt}."
            )
        elif not substitute_assessment and is_stock_q:
            answer_parts.append(
                f"{required_summary['part_code']} has {required_summary['usable_qty']} unit(s) available to use "
                f"({st_data.get('system_qty', required_summary['usable_qty'] + required_summary['reserved_qty'])} total in system minus {required_summary['reserved_qty']} set aside). "
                f"Confirmed incoming Purchase Orders: {required_summary['confirmed_incoming_qty']} unit(s)."
            )
        else:
            st_usable = required_summary["usable_qty"]
            needed_qty = ext_qty or required_summary["open_breakdown_qty"] or 1
            compat_txt = (
                f"{required_summary['part_code']} is {required_summary['compatibility_status']} compatible with {target_machine}"
                if target_machine
                else f"{required_summary['part_code']}"
            )
            if st_usable >= needed_qty:
                answer_parts.append(
                    f"{compat_txt} and IS in usable stock ({st_usable} usable, {required_summary['reserved_qty']} reserved, "
                    f"{required_summary['confirmed_incoming_qty']} confirmed incoming)."
                )
                answer_parts.append(
                    f"Next human action: Store Officer issues {needed_qty} × {required_summary['part_code']} from usable stock first, "
                    f"and Purchase Manager reviews a draft replenishment PO ({required_summary['suggested_reorder_qty']} units)."
                )
            else:
                answer_parts.append(
                    f"{compat_txt}, but usable stock ({st_usable}) is short of {needed_qty} needed."
                )
                answer_parts.append(
                    "Next human action: escalate to Purchase Manager for urgent procurement (or Maintenance Manager if releasing reserved stock)."
                )
    direct_answer = " ".join(answer_parts) if answer_parts else proc_out["findings"]["policy_rag"]["answer"]

    route_to_human = len(human_review_reasons) > 0
    if route_to_human:
        ai_suggestions.append("No automatic order or approval taken — routed to human review.")

    return {
        "query": query,
        "as_of_date": ref_date.isoformat(),
        "policy_version": policy.version,
        "action_priority": "URGENT" if is_urgent else "ROUTINE",
        "is_unrelated": False,
        "direct_answer": direct_answer,
        "extracted": {
            "part_code": target_part,
            "proposed_substitute": substitute_part,
            "machine_id": target_machine,
            "qty": ext_qty,
        },
        "required_part_summary": required_summary,
        "substitute_assessment": substitute_assessment,
        "confirmed_facts": confirmed_facts,
        "ai_suggestions": ai_suggestions,
        "route_to_human_review": route_to_human,
        "human_review_reasons": list(dict.fromkeys(human_review_reasons)),
        "agent_trace": proc_out["trace"] + dem_out["trace"],
        "agents": {
            "procurement_search": proc_out,
            "demand_inventory": dem_out,
        },
        "ai_mode": proc_out["findings"]["policy_rag"]["ai_mode"],
        "fallback_reason": proc_out["findings"]["policy_rag"].get("fallback_reason"),
        "policy_answer": proc_out["findings"]["policy_rag"]["answer"],
    }

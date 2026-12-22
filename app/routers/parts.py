"""Parts catalog & intelligent search router (Gemini embeddings + TF-IDF/fuzzy fallback)."""
from difflib import SequenceMatcher
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
import numpy as np

from app.auth import get_current_user, get_gemini_embeddings, is_gemini_configured
from app.database import get_db
from app.models.tables import AuditLog, Part, Compatibility, SupplierPart, Supplier, Machine, User

router = APIRouter(prefix="/parts", tags=["Parts"])

_EMB_CACHE: dict[str, list[float]] = {}


@router.get("/")
def list_parts(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    hide_prices = user.role == "Requester"
    parts = db.query(Part).all()
    compat_all = db.query(Compatibility).all()
    compat_by_part: dict[str, list[dict]] = {}
    for c in compat_all:
        compat_by_part.setdefault(c.part_code, []).append({
            "machine_id": c.machine_id,
            "status": c.status,
            "substitute_for": c.substitute_for,
        })
    return [
        {
            "part_code": p.part_code,
            "description": p.description,
            "common_name": p.common_name,
            "abbreviation": p.abbreviation,
            "criticality": p.criticality,
            "unit_price_inr": None if hide_prices else p.unit_price_inr,
            "shelf_life_months": p.shelf_life_months,
            "reorder_level": p.reorder_level,
            "system_qty": p.system_qty,
            "reserved_qty": p.reserved_qty,
            "usable_qty": (p.system_qty or 0) - (p.reserved_qty or 0),
            "physical_qty": p.physical_qty,
            "count_mismatch": p.physical_qty != p.system_qty,
            "lifecycle_status": p.lifecycle_status,
            "compatibility": compat_by_part.get(p.part_code, []),
        }
        for p in parts
    ]


def _cosine(a: list[float], b: list[float]) -> float:
    va = np.array(a, dtype=float)
    vb = np.array(b, dtype=float)
    denom = float(np.linalg.norm(va) * np.linalg.norm(vb))
    return float(np.dot(va, vb) / denom) if denom > 0 else 0.0


@router.get("/suggest")
def suggest_parts(
    q: str = Query("", max_length=100),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Fast local prefix/substring suggestions from the first letter typed (never calls Gemini)."""
    query = q.strip().lower()
    if not query:
        return []

    parts = db.query(Part).all()
    ranked: list[tuple[int, str, Part]] = []
    for p in parts:
        desc = (p.description or "").lower()
        code = (p.part_code or "").lower()
        common = (p.common_name or "").lower()
        abbr = (p.abbreviation or "").lower()

        if desc.startswith(query):
            tier = 0
        elif code.startswith(query) or common.startswith(query):
            tier = 1
        elif any(w.startswith(query) for w in desc.split()):
            tier = 2
        elif query in desc or query in code or query in common or query in abbr:
            tier = 3
        else:
            continue
        ranked.append((tier, desc, p))

    ranked.sort(key=lambda item: (item[0], item[1], item[2].part_code))
    return [
        {
            "part_code": p.part_code,
            "description": p.description,
            "usable_qty": (p.system_qty or 0) - (p.reserved_qty or 0),
        }
        for _, _, p in ranked[:8]
    ]


@router.get("/search/query")
def search_parts(
    q: str = Query(..., min_length=1),
    machine_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    """Intelligent search across codes, descriptions, common names, abbreviations,
    supplier codes, and machine models using Gemini embeddings (with TF-IDF + fuzzy fallback).
    Explains every match and requires confirmation for unconfirmed/substitute parts.
    """
    query = q.strip()
    ql = query.lower()
    parts = db.query(Part).all()
    if not parts:
        return []

    machines = {m.machine_id: m for m in db.query(Machine).all()}
    compat_rows = db.query(Compatibility).all()
    sp_rows = db.query(SupplierPart).all()

    compat_by_part: dict[str, list[Compatibility]] = {}
    for c in compat_rows:
        compat_by_part.setdefault(c.part_code, []).append(c)

    sp_by_part: dict[str, list[SupplierPart]] = {}
    for sp in sp_rows:
        sp_by_part.setdefault(sp.part_code, []).append(sp)

    corpus = []
    for p in parts:
        comp_texts = []
        for c in compat_by_part.get(p.part_code, []):
            m = machines.get(c.machine_id)
            comp_texts.append(f"{c.machine_id} {m.machine_model if m else ''} {m.production_line if m else ''} {c.substitute_for or ''}")
        sp_texts = [f"{sp.supplier_part_code} {sp.supplier_id}" for sp in sp_by_part.get(p.part_code, [])]
        doc = " ".join([
            p.part_code or "",
            p.description or "",
            p.common_name or "",
            p.abbreviation or "",
            " ".join(sp_texts),
            " ".join(comp_texts),
        ])
        corpus.append(doc)

    # Always compute TF-IDF baseline
    vec = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)
    tfidf_mat = vec.fit_transform(corpus + [query])
    cos_scores = cosine_similarity(tfidf_mat[-1], tfidf_mat[:-1]).flatten()

    # Attempt real Gemini embeddings if GEMINI_API_KEY is configured
    search_mode = "local_tfidf_fallback"
    embedding_fallback_reason = None
    emb_scores = [0.0] * len(parts)
    if is_gemini_configured():
        missing_idx = [i for i, p in enumerate(parts) if p.part_code not in _EMB_CACHE]
        if missing_idx:
            vecs, err = get_gemini_embeddings([corpus[i] for i in missing_idx])
            if vecs is not None:
                for i, v in zip(missing_idx, vecs):
                    _EMB_CACHE[parts[i].part_code] = v
            else:
                embedding_fallback_reason = err

        if all(p.part_code in _EMB_CACHE for p in parts):
            q_vecs, q_err = get_gemini_embeddings([query])
            if q_vecs and q_vecs[0]:
                qv = q_vecs[0]
                emb_scores = [_cosine(qv, _EMB_CACHE[p.part_code]) for p in parts]
                search_mode = "gemini_embeddings"
            else:
                embedding_fallback_reason = q_err

    q_norm = ql.replace("-", "").replace(" ", "")
    results = []
    for idx, p in enumerate(parts):
        reasons: list[str] = []
        sem_score = emb_scores[idx] if search_mode == "gemini_embeddings" else float(cos_scores[idx])
        score = sem_score * 0.55

        code_l = (p.part_code or "").lower()
        code_norm = code_l.replace("-", "")
        if ql == code_l or q_norm == code_norm:
            score += 1.0
            reasons.append(f"Exact Part Code match ({p.part_code})")
        elif ql in code_l or q_norm in code_norm:
            score += 0.6
            reasons.append(f"Partial Part Code match ({p.part_code})")

        for sp in sp_by_part.get(p.part_code, []):
            spc = (sp.supplier_part_code or "").lower()
            if ql == spc or q_norm == spc.replace("-", ""):
                score += 0.95
                reasons.append(f"Exact supplier code match ({sp.supplier_part_code})")
            elif ql in spc or q_norm in spc.replace("-", ""):
                score += 0.55
                reasons.append(f"Partial supplier code match ({sp.supplier_part_code})")

        for c in compat_by_part.get(p.part_code, []):
            m = machines.get(c.machine_id)
            if ql == c.machine_id.lower() or (m and ql in m.machine_model.lower()):
                score += 0.5
                reasons.append(f"Machine match ({c.machine_id} {m.machine_model if m else ''}) — {c.status}")

        for field_name, val in [
            ("description", p.description),
            ("common name", p.common_name),
            ("abbreviation", p.abbreviation),
        ]:
            vl = (val or "").lower()
            if not vl:
                continue
            if ql in vl or any(tok == vl for tok in ql.split()):
                score += 0.45
                reasons.append(f"Matched {field_name}: '{val}'")
            else:
                ratio = SequenceMatcher(None, ql, vl).ratio()
                if ratio >= 0.72:
                    score += ratio * 0.4
                    reasons.append(f"Spelling match in {field_name} ('{val}', {round(ratio * 100)}%)")
                else:
                    for tok in ql.split():
                        if len(tok) < 3:
                            continue
                        for word in vl.replace("-", " ").split():
                            if len(word) < 3:
                                continue
                            wr = SequenceMatcher(None, tok, word).ratio()
                            if wr >= 0.78:
                                score += wr * 0.25
                                reasons.append(f"Fuzzy match in {field_name}: '{tok}' ≈ '{word}'")
                                break

        if score >= 0.12 or sem_score >= 0.15:
            comp_list = [
                {
                    "machine_id": c.machine_id,
                    "machine_model": machines[c.machine_id].machine_model if c.machine_id in machines else c.machine_id,
                    "status": c.status,
                    "substitute_for": c.substitute_for,
                }
                for c in compat_by_part.get(p.part_code, [])
                if not machine_id or c.machine_id == machine_id
            ]
            has_unconfirmed = any(c["status"] == "UNCONFIRMED" for c in comp_list)
            has_incompatible = any(c["status"] == "INCOMPATIBLE" for c in comp_list)
            if not reasons and sem_score >= 0.15:
                mode_txt = "Gemini embedding" if search_mode == "gemini_embeddings" else "text similarity"
                reasons.append(f"{mode_txt} match (common name: '{p.common_name}', abbr: '{p.abbreviation}')")
            requires_confirmation = has_unconfirmed or has_incompatible or len(comp_list) == 0

            results.append({
                "part_code": p.part_code,
                "description": p.description,
                "common_name": p.common_name,
                "abbreviation": p.abbreviation,
                "unit_price_inr": p.unit_price_inr,
                "criticality": p.criticality,
                "system_qty": p.system_qty,
                "reserved_qty": p.reserved_qty,
                "usable_qty": (p.system_qty or 0) - (p.reserved_qty or 0),
                "lifecycle_status": p.lifecycle_status,
                "match_score": round(score, 3),
                "tfidf_score": round(float(cos_scores[idx]), 3),
                "embedding_score": round(float(emb_scores[idx]), 3) if search_mode == "gemini_embeddings" else None,
                "search_mode": search_mode,
                "embedding_fallback_reason": embedding_fallback_reason,
                "match_reasons": list(dict.fromkeys(reasons))[:4],
                "compatibility": comp_list,
                "requires_confirmation": requires_confirmation,
                "compatibility_warning": (
                    "Does NOT fit this machine — do NOT use without verifying machine."
                    if has_incompatible
                    else "Compatibility not confirmed — Maintenance Engineer approval required before ordering or fitting."
                    if has_unconfirmed
                    else "Confirm machine model before selecting this part."
                    if len(comp_list) == 0
                    else None
                ),
            })

    results.sort(key=lambda x: x["match_score"], reverse=True)
    return results


@router.get("/{part_code}")
def get_part(part_code: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = db.query(Part).filter(Part.part_code == part_code).first()
    if not p:
        raise HTTPException(status_code=404, detail="Part not found")
    return {
        "part_code": p.part_code,
        "description": p.description,
        "common_name": p.common_name,
        "abbreviation": p.abbreviation,
        "unit_price_inr": None if user.role == "Requester" else p.unit_price_inr,
        "criticality": p.criticality,
        "shelf_life_months": p.shelf_life_months,
        "reorder_level": p.reorder_level,
        "system_qty": p.system_qty,
        "reserved_qty": p.reserved_qty,
        "usable_qty": (p.system_qty or 0) - (p.reserved_qty or 0),
        "physical_qty": p.physical_qty,
        "count_mismatch": p.physical_qty != p.system_qty,
        "lifecycle_status": p.lifecycle_status,
    }


@router.get("/{part_code}/suppliers")
def part_suppliers(part_code: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role == "Requester":
        raise HTTPException(status_code=403, detail="Supplier details and prices are hidden for Requester accounts.")
    rows = (
        db.query(SupplierPart, Supplier)
        .join(Supplier, Supplier.supplier_id == SupplierPart.supplier_id)
        .filter(SupplierPart.part_code == part_code)
        .all()
    )
    return [
        {
            "supplier_id": sp.supplier_id,
            "supplier_name": s.name,
            "supplier_part_code": sp.supplier_part_code,
            "previous_price_inr": sp.previous_price_inr,
            "current_price_inr": sp.current_price_inr,
            "quoted_lead_days": sp.quoted_lead_days,
            "urgent_delivery_days": sp.urgent_delivery_days,
            "urgent_extra_cost_per_unit_inr": sp.urgent_extra_cost_per_unit_inr,
        }
        for sp, s in rows
    ]


@router.get("/{part_code}/compatibility")
def part_compatibility(part_code: str, db: Session = Depends(get_db)):
    rows = db.query(Compatibility).filter(Compatibility.part_code == part_code).all()
    machines = {m.machine_id: m.machine_model for m in db.query(Machine).all()}
    return [
        {
            "id": r.id,
            "part_code": r.part_code,
            "machine_id": r.machine_id,
            "machine_model": machines.get(r.machine_id, r.machine_id),
            "status": r.status,
            "substitute_for": r.substitute_for,
        }
        for r in rows
    ]


class ReleaseReservedRequest(BaseModel):
    qty: int = Field(..., gt=0)
    notes: Optional[str] = None


@router.post("/{part_code}/release-reserved")
def release_reserved_stock(
    part_code: str,
    req: ReleaseReservedRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user.role != "Maintenance Manager":
        raise HTTPException(
            status_code=403,
            detail=f"Role '{user.role}' cannot release reserved stock. Maintenance Manager approval required.",
        )
    part = db.query(Part).filter(Part.part_code == part_code).first()
    if not part:
        raise HTTPException(status_code=404, detail="Part not found")
    current_res = part.reserved_qty or 0
    if req.qty > current_res:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot release {req.qty} units; only {current_res} unit(s) are reserved.",
        )
    old_usable = (part.system_qty or 0) - current_res
    part.reserved_qty = current_res - req.qty
    usable = (part.system_qty or 0) - part.reserved_qty
    db.add(
        AuditLog(
            action="RELEASE_RESERVED_STOCK",
            entity_type="Part",
            entity_id=part_code,
            performed_by=f"{user.full_name} <{user.email}> ({user.role})",
            notes=(
                f"reserved_qty: {current_res} -> {part.reserved_qty}, "
                f"usable_qty: {old_usable} -> {usable}. {req.notes or ''}"
            ).strip(),
        )
    )
    db.commit()
    return {
        "part_code": part_code,
        "released_qty": req.qty,
        "reserved_qty": part.reserved_qty,
        "usable_qty": usable,
        "approved_by": f"{user.full_name} ({user.role})",
    }

"""Policy reference documents & effective-date RAG Q&A router."""
from typing import Optional
from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from app.policy import get_active_inventory_policy, load_all_documents, parse_as_of, policy_to_dict
from app.rag import retrieve_policy

router = APIRouter(prefix="/docs-rag", tags=["Documents & RAG"])


class RagQueryRequest(BaseModel):
    query: str = Field(..., min_length=2)
    as_of: Optional[str] = None
    include_superseded: bool = False
    top_k: int = Field(5, ge=1, le=10)


@router.get("/")
def list_documents(as_of: Optional[str] = Query(None)):
    ref_date = parse_as_of(as_of)
    active = get_active_inventory_policy(ref_date)
    docs = []
    for d in load_all_documents():
        is_active = True
        if d.filename.startswith("inventory_policy_"):
            is_active = d.filename == active.filename
        docs.append({
            "filename": d.filename,
            "title": d.title,
            "version": f"v{d.version}",
            "effective_from": d.effective_from,
            "effective_to": d.effective_to,
            "superseded": d.superseded,
            "active_for_date": is_active,
            "content": d.content,
        })
    return {"as_of_date": ref_date.isoformat(), "active_inventory_policy": policy_to_dict(active), "documents": docs}


@router.post("/query")
def query_documents(req: RagQueryRequest):
    return retrieve_policy(
        query=req.query,
        as_of=req.as_of,
        include_superseded=req.include_superseded,
        top_k=req.top_k,
    )

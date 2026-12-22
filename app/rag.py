"""RAG retrieval over reference policy documents with effective-date selection and citations."""
from datetime import date
from typing import Optional

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from app.auth import call_gemini_with_status, is_gemini_configured
from app.policy import load_all_documents, parse_as_of


def _is_applicable(doc, ref_date: date, include_superseded: bool) -> bool:
    if include_superseded:
        return True
    eff_from = date.fromisoformat(doc.effective_from) if doc.effective_from else date.min
    eff_to = date.fromisoformat(doc.effective_to) if doc.effective_to else date.max
    return eff_from <= ref_date <= eff_to


def _chunk_docs(as_of: Optional[str] = None, include_superseded: bool = False) -> list[dict]:
    ref_date = parse_as_of(as_of)
    chunks: list[dict] = []
    for doc in load_all_documents():
        if not _is_applicable(doc, ref_date, include_superseded):
            continue
        section = doc.title
        for line in doc.content.splitlines():
            line_s = line.strip()
            if not line_s:
                continue
            if line_s.startswith("## "):
                section = line_s.lstrip("# ").strip()
                continue
            if line_s.startswith("# ") or line_s.startswith("Version "):
                continue
            chunks.append({
                "filename": doc.filename,
                "title": doc.title,
                "section": section,
                "version": f"v{doc.version}",
                "effective_from": doc.effective_from,
                "effective_to": doc.effective_to,
                "superseded": doc.superseded,
                "text": line_s.lstrip("- ").strip(),
            })
    return chunks


def retrieve_policy(
    query: str,
    as_of: Optional[str] = None,
    include_superseded: bool = False,
    top_k: int = 5,
) -> dict:
    ref_date = parse_as_of(as_of)
    chunks = _chunk_docs(as_of=as_of, include_superseded=include_superseded)
    if not chunks:
        return {
            "query": query,
            "as_of_date": ref_date.isoformat(),
            "ai_mode": "gemini" if is_gemini_configured() else "local_fallback",
            "answer": "No applicable reference documents found for this date.",
            "citations": [],
            "excluded_superseded": not include_superseded,
        }

    corpus = [f"{c['title']} {c['section']} {c['text']}" for c in chunks]
    vec = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, stop_words="english")
    mat = vec.fit_transform(corpus + [query])
    scores = cosine_similarity(mat[-1], mat[:-1]).flatten()

    MIN_RELEVANCE_SCORE = 0.08
    ranked = sorted(enumerate(scores), key=lambda x: x[1], reverse=True)
    citations = []
    for idx, sc in ranked[:top_k]:
        if sc < MIN_RELEVANCE_SCORE:
            break
        item = dict(chunks[idx])
        item["score"] = round(float(sc), 3)
        citations.append(item)

    if not citations:
        return {
            "query": query,
            "as_of_date": ref_date.isoformat(),
            "ai_mode": "local_fallback",
            "fallback_reason": None,
            "answer": "I could not find this in the company documents.",
            "citations": [],
            "fact_label": "CONFIRMED POLICY CITATIONS",
            "suggestion_label": "AI SUMMARY (verify against cited document)",
            "excluded_superseded": not include_superseded,
            "found_in_docs": False,
        }

    # Optional Gemini synthesis grounded strictly in retrieved excerpts
    context = "\n".join(
        f"[{c['filename']} | {c['version']} | eff {c['effective_from']}{' to ' + c['effective_to'] if c['effective_to'] else ''}]: {c['text']}"
        for c in citations
    )
    ai_mode = "local_fallback"
    fallback_reason = None
    answer = None
    if is_gemini_configured():
        prompt = (
            "You are SpareFlow's policy assistant. Answer ONLY using the cited excerpts below. "
            "Do not invent facts, never place or approve orders, and cite filenames, versions, and effective dates clearly.\n\n"
            f"Reference date: {ref_date.isoformat()}\n"
            f"Question: {query}\n\n"
            f"Excerpts:\n{context}\n\nConcise grounded answer:"
        )
        gem_ans, fallback_reason = call_gemini_with_status(prompt)
        if gem_ans:
            answer = gem_ans.strip()
            ai_mode = "gemini"

    if not answer:
        bullets = [f"• {c['text']} ({c['filename']}, {c['version']}, eff {c['effective_from'] or '—'})" for c in citations]
        answer = (
            f"Applicable policy answer as of {ref_date.isoformat()} (local fallback):\n"
            + "\n".join(bullets)
        )

    return {
        "query": query,
        "as_of_date": ref_date.isoformat(),
        "ai_mode": ai_mode,
        "fallback_reason": fallback_reason,
        "answer": answer,
        "citations": citations,
        "fact_label": "CONFIRMED POLICY CITATIONS",
        "suggestion_label": "AI SUMMARY (verify against cited document)",
        "excluded_superseded": not include_superseded,
    }

"""Knowledge Base ingestion, heading-aware chunking, and hybrid retrieval (cosine + keyword RRF)."""

from __future__ import annotations

import math
import re
import time
from dataclasses import dataclass
from typing import List, Optional, Tuple

import httpx
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.tracing import trace_span
from app.db.models import KBChunk
from app.services.llm_client import MeteredGeminiClient

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does", "for",
    "from", "how", "i", "in", "is", "it", "me", "my", "of", "on", "or", "tell",
    "that", "the", "this", "to", "what", "when", "where", "which", "who", "with",
    "you", "your", "about", "there",
}


@dataclass
class RetrievedChunk:
    chunk_id: str
    section_title: str
    chunk_text: str
    score: float
    cosine_score: float
    keyword_score: float


QUERY_SYNONYMS: dict[str, str] = {
    "money": "fee fees price pricing cost gst plan rupees inr payment",
    "price": "fee fees pricing cost gst plan rupees inr",
    "pricing": "fee fees price cost gst plan rupees inr",
    "cost": "fee fees price pricing gst plan rupees inr",
    "fee": "fees price pricing cost gst plan rupees inr",
    "fees": "fee price pricing cost gst plan rupees inr",
    "charge": "fee fees price pricing cost gst plan",
    "charges": "fee fees price pricing cost gst plan",
    "rupees": "fee price gst plan inr",
    "founder": "founded ceo instructor vijender",
    "owner": "founder founded ceo vijender",
    "ceo": "founder founded vijender",
    "duration": "weeks schedule timing hours",
    "timing": "schedule duration weeks weekday weekend ist",
    "courses": "programs curriculum accelerator mentorship",
    "course": "program programs curriculum accelerator mentorship",
}


def _expand_query(query: str) -> str:
    tokens = re.findall(r"[a-z0-9]+", query.lower())
    extras = [QUERY_SYNONYMS[t] for t in tokens if t in QUERY_SYNONYMS]
    if not extras:
        return query
    return f"{query} {' '.join(extras)}"


def _tokenize(text: str) -> List[str]:
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in STOPWORDS and len(t) > 1]


def cosine_similarity(a: List[float], b: List[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return max(0.0, dot / (na * nb))


def chunk_document(text: str, target_chars: int = 1600, overlap_chars: int = 260) -> List[Tuple[str, str]]:
    """Split markdown or Google Docs plain-text exports along headings with bounded overlap."""
    normalized = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    lines = normalized.splitlines()
    sections: List[Tuple[str, List[str]]] = []
    current_title = "Overview"
    current_buf: List[str] = []

    md_heading_re = re.compile(r"^(#{1,4})\s+(.+?)\s*$")
    numbered_heading_re = re.compile(r"^(\d{1,2})\.\s{1,4}([A-Z][A-Za-z0-9 &,'’\-()/]{3,72})\s*$")
    for line in lines:
        stripped = line.strip()
        m_md = md_heading_re.match(stripped)
        m_num = numbered_heading_re.match(stripped) if not m_md else None
        if m_md or m_num:
            if any(s.strip() for s in current_buf):
                sections.append((current_title, current_buf))
            current_title = m_md.group(2).strip() if m_md else f"{m_num.group(1)}. {m_num.group(2).strip()}"
            current_buf = []
        else:
            current_buf.append(line)
    if any(s.strip() for s in current_buf):
        sections.append((current_title, current_buf))

    chunks: List[Tuple[str, str]] = []
    for title, body_lines in sections:
        body = "\n".join(body_lines).strip()
        if not body:
            continue
        if len(body) <= target_chars:
            chunks.append((title, body))
            continue
        start = 0
        while start < len(body):
            end = min(len(body), start + target_chars)
            # Prefer breaking on paragraph or sentence boundary
            if end < len(body):
                for sep in ("\n\n", "\n", ". "):
                    idx = body.rfind(sep, start + target_chars // 2, end)
                    if idx != -1:
                        end = idx + len(sep)
                        break
            piece = body[start:end].strip()
            if piece:
                chunks.append((title, piece))
            if end >= len(body):
                break
            start = max(start + 1, end - overlap_chars)
    return chunks


def fetch_google_doc_text(doc_url: str, timeout: float = 15.0) -> str:
    """Convert a shared Google Docs URL to plain-text export and fetch it."""
    match = re.search(r"/document/d/([a-zA-Z0-9_-]+)", doc_url)
    if not match:
        raise ValueError("Invalid Google Docs URL. Expected /document/d/<DOC_ID>/...")
    doc_id = match.group(1)
    export_url = f"https://docs.google.com/document/d/{doc_id}/export?format=txt"
    with httpx.Client(timeout=timeout, follow_redirects=True) as client:
        resp = client.get(export_url)
        resp.raise_for_status()
        return resp.text


def ingest_text(
    db: Session,
    text: str,
    doc_source: str = "alumnx_kb",
    llm_client: Optional[MeteredGeminiClient] = None,
    replace_existing: bool = True,
) -> int:
    """Chunk, embed, and persist Knowledge Base text into `kb_chunks`."""
    client = llm_client or MeteredGeminiClient()
    pairs = chunk_document(text)
    if replace_existing:
        db.query(KBChunk).filter(KBChunk.doc_source == doc_source).delete()
        db.flush()

    pace_seconds = 2.1 if (client.has_live_key and client.is_custom_base_url and len(pairs) > 20) else 0.0
    for idx, (section_title, chunk_text) in enumerate(pairs):
        if idx > 0 and pace_seconds > 0:
            time.sleep(pace_seconds)
        embed_input = f"{section_title}\n{chunk_text}"
        vector = client.embed(embed_input, stage_name="kb_embedding")
        db.add(
            KBChunk(
                doc_source=doc_source,
                section_title=section_title,
                chunk_text=chunk_text,
                embedding_json=vector,
                chunk_index=idx,
            )
        )
    db.commit()
    return len(pairs)


def hybrid_search(
    db: Session,
    query: str,
    llm_client: MeteredGeminiClient,
    top_k: Optional[int] = None,
    conversation_id: Optional[str] = None,
    message_id: Optional[str] = None,
) -> List[RetrievedChunk]:
    """Hybrid retrieval combining vector cosine similarity and keyword overlap via weighted scoring."""
    settings = get_settings()
    k = top_k or settings.kb_top_k
    with trace_span(
        "kb.hybrid_search",
        run_type="retriever",
        inputs={"query": query, "top_k": k},
        metadata={"conversation_id": conversation_id, "message_id": message_id},
        tags=["rag", "kb_search"],
    ) as span:
        rows = db.query(KBChunk).all()
        if not rows:
            span.set_outputs({"documents": [], "chunk_count": 0})
            return []

        expanded_query = _expand_query(query)
        query_vec = llm_client.embed(
            expanded_query,
            stage_name="kb_embedding",
            db=db,
            conversation_id=conversation_id,
            message_id=message_id,
        )
        query_terms = set(_tokenize(expanded_query))

        scored: List[RetrievedChunk] = []
        for row in rows:
            doc_vec = row.embedding_json if isinstance(row.embedding_json, list) else []
            cos = cosine_similarity(query_vec, doc_vec)

            combined_text = f"{row.section_title} {row.chunk_text}"
            doc_terms = set(_tokenize(combined_text))
            if query_terms:
                overlap = len(query_terms & doc_terms) / len(query_terms)
                # Mild exact-phrase boost for program/founder names
                phrase_boost = 0.15 if query.strip().lower() in combined_text.lower() else 0.0
                kw = min(1.0, overlap + phrase_boost)
            else:
                kw = 0.0

            # Blend dense semantic match with lexical precision
            score = round(0.55 * cos + 0.45 * kw, 4)
            scored.append(
                RetrievedChunk(
                    chunk_id=row.id,
                    section_title=row.section_title,
                    chunk_text=row.chunk_text,
                    score=score,
                    cosine_score=round(cos, 4),
                    keyword_score=round(kw, 4),
                )
            )

        scored.sort(key=lambda c: c.score, reverse=True)
        top_chunks = scored[:k]
        span.set_outputs(
            {
                "documents": [
                    {
                        "page_content": c.chunk_text[:400],
                        "metadata": {
                            "section_title": c.section_title,
                            "score": c.score,
                            "cosine_score": c.cosine_score,
                            "keyword_score": c.keyword_score,
                        },
                    }
                    for c in top_chunks
                ],
                "chunk_count": len(top_chunks),
                "top_score": top_chunks[0].score if top_chunks else 0.0,
            }
        )
        return top_chunks


def has_sufficient_evidence(chunks: List[RetrievedChunk], min_score: Optional[float] = None) -> bool:
    threshold = min_score if min_score is not None else get_settings().kb_min_relevance_score
    if not chunks:
        return False
    return chunks[0].score >= threshold

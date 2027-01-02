"""Plain Python agent orchestrator with strict tool routing, metering, and memory."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.agent import prompts
from app.core.config import get_settings
from app.core.tracing import trace_span
from app.db.models import Conversation, Feedback, KBChunk, LLMCall, Message, ResumeProfile
from app.services.job_ranker import rank_jobs
from app.services.kb_service import has_sufficient_evidence, hybrid_search
from app.services.llm_client import LLMClientError, MeteredGeminiClient
from app.services.mcp_client import AlumnxJobsMCPClient, MCPConnectionError
from app.services.resume_parser import ParsedResume

VALID_ROUTES = {"kb_question", "job_search", "follow_up"}
VALID_SENTIMENTS = {"happy", "neutral", "not_happy"}


def _fallback_extract_profile(redacted_text: str) -> Dict[str, Any]:
    """Deterministic skill/experience extractor used if LLM extraction is unavailable."""
    known_skills = [
        "Python", "SQL", "FastAPI", "Django", "Flask", "React", "Next.js", "TypeScript",
        "JavaScript", "Node.js", "Docker", "Kubernetes", "AWS", "GCP", "Azure",
        "PyTorch", "TensorFlow", "Scikit-learn", "LangChain", "RAG", "LLM", "NLP",
        "Machine Learning", "Deep Learning", "Data Science", "PostgreSQL", "MongoDB",
        "Git", "Pandas", "NumPy", "Power BI", "Tableau", "Java", "C++", "Go", "REST API",
    ]
    low = redacted_text.lower()
    skills = [
        sk for sk in known_skills
        if re.search(r"(?<![a-z0-9])" + re.escape(sk.lower()) + r"(?![a-z0-9])", low)
    ]
    exp_match = re.search(r"(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)", low)
    years = float(exp_match.group(1)) if exp_match else 0.0

    roles: List[str] = []
    if any(s in skills for s in ("PyTorch", "TensorFlow", "LLM", "RAG", "NLP")):
        roles.append("AI Engineer")
    if any(s in skills for s in ("Machine Learning", "Data Science", "Pandas", "SQL")):
        roles.append("Data Scientist")
    if any(s in skills for s in ("React", "Next.js", "TypeScript", "JavaScript")):
        roles.append("Full Stack Developer")
    if not roles:
        roles.append("Software Engineer")

    return {
        "summary": f"Candidate with skills in {', '.join(skills[:6]) or 'software & analytics'} (~{years:g} yrs exp).",
        "skills": skills,
        "years_experience": years,
        "education": None,
        "target_roles": roles[:3],
        "preferred_location": "Remote" if "remote" in low else None,
    }


def _collect_message_usage(db: Session, message_id: str) -> Dict[str, Any]:
    calls = db.query(LLMCall).filter(LLMCall.message_id == message_id).all()
    stages = [
        {
            "stage": c.stage_name,
            "model": c.model_name,
            "input_tokens": int(c.input_tokens or 0),
            "output_tokens": int(c.output_tokens or 0),
            "cost_usd": round(float(c.estimated_cost_usd or 0.0), 8),
            "latency_ms": int(c.latency_ms or 0),
        }
        for c in calls
    ]
    return {
        "input_tokens": sum(s["input_tokens"] for s in stages),
        "output_tokens": sum(s["output_tokens"] for s in stages),
        "cost_usd": round(sum(s["cost_usd"] for s in stages), 8),
        "stages": stages,
    }


def _format_history_window(db: Session, conversation_id: str, limit_turns: int = 6) -> str:
    rows = (
        db.query(Message)
        .filter(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.desc())
        .limit(limit_turns * 2)
        .all()
    )
    rows.reverse()
    return "\n".join(f"{r.role.upper()}: {r.content[:600]}" for r in rows)


def _normalize_cache_key(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _get_kb_fingerprint(db: Session) -> str:
    """Hash current KB chunk IDs so re-syncing the KB invalidates cached replies."""
    ids = sorted(row[0] for row in db.query(KBChunk.id).all())
    if not ids:
        return ""
    return hashlib.sha256("|".join(ids).encode("utf-8")).hexdigest()[:16]


def _find_cached_kb_answer(db: Session, cache_key: str, kb_fp: str) -> Optional[Message]:
    if not cache_key or not kb_fp:
        return None
    recent_assistant = (
        db.query(Message)
        .filter(Message.role == "assistant")
        .order_by(Message.created_at.desc())
        .limit(200)
        .all()
    )
    for msg in recent_assistant:
        meta = msg.metadata_json or {}
        if (
            meta.get("kb_cache_key") == cache_key
            and meta.get("kb_fingerprint") == kb_fp
            and meta.get("grounded") is True
            and not meta.get("abstained")
            and msg.content
        ):
            return msg
    return None


class AgentOrchestrator:
    """Single orchestrator managing routing, KB RAG, resume/jobs MCP, memory, and sentiment."""

    def __init__(
        self,
        llm_client: Optional[MeteredGeminiClient] = None,
        mcp_client: Optional[AlumnxJobsMCPClient] = None,
    ) -> None:
        self.settings = get_settings()
        self.llm = llm_client or MeteredGeminiClient()
        self.mcp = mcp_client or AlumnxJobsMCPClient()

    def _route_intent(
        self, db: Session, conv: Conversation, user_msg: Message, recent_history: str
    ) -> Dict[str, Any]:
        prompt = (
            f"<conversation_summary>{conv.rolling_summary or 'None'}</conversation_summary>\n"
            f"<recent_history>\n{recent_history}\n</recent_history>\n"
            f"<latest_user_message>{user_msg.content}</latest_user_message>"
        )
        try:
            resp = self.llm.generate(
                prompt=prompt,
                stage_name="intent_routing",
                system_instruction=prompts.INTENT_ROUTER_SYSTEM,
                json_mode=True,
                temperature=0.0,
                max_output_tokens=150,
                db=db,
                conversation_id=conv.id,
                message_id=user_msg.id,
            )
            parsed = resp.parsed_json or {}
        except LLMClientError:
            parsed = {}

        route = str(parsed.get("route") or "kb_question").strip().lower()
        if route not in VALID_ROUTES:
            route = "kb_question"
        category = str(parsed.get("question_category") or "Programs & Courses").strip()
        keywords = [str(k).strip() for k in (parsed.get("keywords") or []) if str(k).strip()][:2]
        return {"route": route, "question_category": category, "keywords": keywords}

    def _maybe_update_summary(self, db: Session, conv: Conversation) -> None:
        total_msgs = db.query(Message).filter(Message.conversation_id == conv.id).count()
        if total_msgs < 6 or total_msgs % 4 != 0:
            return
        history = _format_history_window(db, conv.id, limit_turns=6)
        try:
            resp = self.llm.generate(
                prompt=f"Previous summary: {conv.rolling_summary or 'None'}\n\nRecent turns:\n{history}",
                stage_name="memory_summary",
                system_instruction=prompts.MEMORY_SUMMARY_SYSTEM,
                temperature=0.1,
                max_output_tokens=160,
                db=db,
                conversation_id=conv.id,
                message_id=None,
            )
            if resp.text:
                conv.rolling_summary = resp.text.strip()[:800]
        except LLMClientError:
            pass

    def handle_text_message(
        self, db: Session, conv: Conversation, user_text: str
    ) -> Dict[str, Any]:
        clean_text = user_text.strip()
        if not clean_text:
            raise ValueError("Message cannot be empty.")

        recent_before = _format_history_window(db, conv.id, limit_turns=self.settings.history_window_turns)
        routing_history = _format_history_window(db, conv.id, limit_turns=2)
        user_msg = Message(
            conversation_id=conv.id,
            role="user",
            content=clean_text,
            metadata_json={},
        )
        db.add(user_msg)
        db.flush()

        # Title from first user turn
        if conv.title == "New conversation":
            conv.title = (clean_text[:52] + "...") if len(clean_text) > 52 else clean_text

        with trace_span(
            "agent.text_message",
            run_type="chain",
            inputs={"user_message": clean_text},
            metadata={"conversation_id": conv.id, "user_id": conv.user_id},
            tags=["agent", "text_message"],
        ) as span:
            cache_key = _normalize_cache_key(clean_text)
            kb_fp = _get_kb_fingerprint(db)
            cached = _find_cached_kb_answer(db, cache_key, kb_fp)
            if cached is not None:
                cached_meta = cached.metadata_json or {}
                category = cached.question_category or "Programs & Courses"
                user_msg.question_category = category
                meta = {
                    "route": "kb_question",
                    "grounded": True,
                    "abstained": False,
                    "citations": cached_meta.get("citations") or [],
                    "kb_cache_key": cache_key,
                    "kb_fingerprint": kb_fp,
                    "cache_hit": True,
                }
                assistant_msg = Message(
                    conversation_id=conv.id,
                    role="assistant",
                    content=cached.content,
                    question_category=category,
                    metadata_json=meta,
                )
                db.add(assistant_msg)
                conv.updated_at = datetime.now(timezone.utc)
                db.commit()
                turn_usage = {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0, "stages": []}
                span.set_outputs(
                    {
                        "route": "kb_question",
                        "question_category": category,
                        "reply": cached.content[:1000],
                        "grounded": True,
                        "abstained": False,
                        "cache_hit": True,
                        "total_cost_usd": 0.0,
                    }
                )
                return {
                    "user_message": _serialize_message(user_msg, {}),
                    "assistant_message": _serialize_message(assistant_msg, turn_usage),
                    "conversation_title": conv.title,
                }

            routing = self._route_intent(db, conv, user_msg, routing_history)
            user_msg.question_category = routing["question_category"]

            # Create assistant message placeholder so all downstream LLM calls link cleanly to it
            assistant_msg = Message(
                conversation_id=conv.id,
                role="assistant",
                content="",
                question_category=routing["question_category"],
                metadata_json={},
            )
            db.add(assistant_msg)
            db.flush()

            meta: Dict[str, Any] = {"route": routing["route"]}
            latest_profile_row = (
                db.query(ResumeProfile)
                .filter(ResumeProfile.conversation_id == conv.id)
                .order_by(ResumeProfile.created_at.desc())
                .first()
            )

            if routing["route"] == "job_search":
                reply_text, job_meta = self._handle_keyword_job_search(
                    db, conv, assistant_msg, clean_text, routing["keywords"], latest_profile_row
                )
                meta.update(job_meta)
            elif routing["route"] == "follow_up":
                reply_text = self._handle_follow_up(
                    db, conv, assistant_msg, clean_text, recent_before, latest_profile_row
                )
            else:
                reply_text, kb_meta = self._handle_kb_question(
                    db, conv, assistant_msg, clean_text, recent_before, cache_key=cache_key, kb_fp=kb_fp
                )
                meta.update(kb_meta)

            assistant_msg.content = reply_text
            assistant_msg.metadata_json = meta
            conv.updated_at = datetime.now(timezone.utc)
            self._maybe_update_summary(db, conv)
            db.commit()

            # Re-link routing call usage summary onto response payload (keeps per-turn totals honest)
            turn_calls = db.query(LLMCall).filter(LLMCall.message_id.in_([user_msg.id, assistant_msg.id])).all()
            turn_usage = {
                "input_tokens": sum(int(c.input_tokens or 0) for c in turn_calls),
                "output_tokens": sum(int(c.output_tokens or 0) for c in turn_calls),
                "cost_usd": round(sum(float(c.estimated_cost_usd or 0.0) for c in turn_calls), 8),
                "stages": [
                    {
                        "stage": c.stage_name,
                        "model": c.model_name,
                        "input_tokens": int(c.input_tokens or 0),
                        "output_tokens": int(c.output_tokens or 0),
                        "cost_usd": round(float(c.estimated_cost_usd or 0.0), 8),
                        "latency_ms": int(c.latency_ms or 0),
                    }
                    for c in turn_calls
                ],
            }
            span.set_outputs(
                {
                    "route": routing["route"],
                    "question_category": routing["question_category"],
                    "reply": reply_text[:1000],
                    "grounded": meta.get("grounded"),
                    "abstained": meta.get("abstained"),
                    "jobs_returned": len(meta.get("jobs") or []),
                    "total_cost_usd": turn_usage["cost_usd"],
                }
            )
            return {
                "user_message": _serialize_message(user_msg, {}),
                "assistant_message": _serialize_message(assistant_msg, turn_usage),
                "conversation_title": conv.title,
            }

    def _handle_kb_question(
        self,
        db: Session,
        conv: Conversation,
        assistant_msg: Message,
        query: str,
        recent_history: str,
        cache_key: str = "",
        kb_fp: str = "",
    ) -> tuple[str, Dict[str, Any]]:
        chunks = hybrid_search(
            db=db,
            query=query,
            llm_client=self.llm,
            top_k=self.settings.kb_top_k,
            conversation_id=conv.id,
            message_id=assistant_msg.id,
        )
        if not has_sufficient_evidence(chunks, self.settings.kb_min_relevance_score):
            if not chunks:
                msg = (
                    "The Alumnx AI Labs Knowledge Base has not been loaded yet. "
                    "Once an admin syncs the official Knowledge Base document, I can answer strictly from it."
                )
            else:
                msg = (
                    "I couldn't find that information in the Alumnx AI Labs Knowledge Base. "
                    "I only answer from verified Knowledge Base documents so I don't make anything up. "
                    "Try asking about Alumnx programs, cohorts, founders, or upload your resume to explore matching jobs!"
                )
            return msg, {"grounded": False, "abstained": True, "citations": []}

        context_block = "\n\n".join(
            f"[Section: {c.section_title} | Relevance: {c.score:.2f}]\n{c.chunk_text}"
            for c in chunks
        )
        prompt = (
            f"<conversation_summary>{conv.rolling_summary or 'None'}</conversation_summary>\n"
            f"<recent_history>\n{recent_history}\n</recent_history>\n"
            f"<knowledge_base_context>\n{context_block}\n</knowledge_base_context>\n"
            f"<user_question>{query}</user_question>"
        )
        cacheable = False
        try:
            resp = self.llm.generate(
                prompt=prompt,
                stage_name="kb_synthesis",
                system_instruction=prompts.KB_GROUNDED_SYSTEM,
                temperature=0.15,
                max_output_tokens=600,
                db=db,
                conversation_id=conv.id,
                message_id=assistant_msg.id,
            )
            if resp.text:
                answer = resp.text
                cacheable = bool(cache_key and kb_fp)
            else:
                answer = "I couldn't generate an answer from the Knowledge Base right now."
        except LLMClientError as exc:
            answer = f"Sorry, I couldn't reach the language model right now ({exc})."

        citations = []
        seen_titles = set()
        for c in chunks:
            if c.score >= self.settings.kb_min_relevance_score and c.section_title not in seen_titles:
                seen_titles.add(c.section_title)
                citations.append(
                    {
                        "section_title": c.section_title,
                        "relevance": c.score,
                        "snippet": c.chunk_text[:180] + ("..." if len(c.chunk_text) > 180 else ""),
                    }
                )
        result_meta: Dict[str, Any] = {
            "grounded": True,
            "abstained": False,
            "citations": citations[:4],
        }
        if cacheable:
            result_meta["kb_cache_key"] = cache_key
            result_meta["kb_fingerprint"] = kb_fp
        return answer, result_meta

    def _handle_keyword_job_search(
        self,
        db: Session,
        conv: Conversation,
        assistant_msg: Message,
        query: str,
        keywords: List[str],
        profile_row: Optional[ResumeProfile],
    ) -> tuple[str, Dict[str, Any]]:
        search_terms = keywords or [query]
        raw_jobs: List[Dict[str, Any]] = []
        mcp_error: Optional[str] = None
        for kw in search_terms[:2]:
            try:
                raw_jobs.extend(self.mcp.search_jobs_by_keyword(kw))
            except MCPConnectionError as exc:
                mcp_error = str(exc)

        if not raw_jobs:
            if mcp_error:
                return (
                    f"I couldn't reach the Alumnx Jobs portal right now ({mcp_error}). "
                    "I won't invent job listings — please try again once the MCP link is configured and reachable.",
                    {"jobs": [], "mcp_error": mcp_error},
                )
            return (
                f"I searched Alumnx Jobs for {', '.join(search_terms)} but didn't find matching openings. "
                "Try a broader skill keyword or upload your PDF/Word resume for personalized matches!",
                {"jobs": []},
            )

        profile_dict = (
            {
                "skills": profile_row.extracted_skills or [],
                "years_experience": profile_row.years_experience,
                "target_roles": profile_row.target_roles or [],
                "summary": profile_row.summary or "",
                "preferred_location": profile_row.preferred_location,
            }
            if profile_row
            else {"skills": search_terms, "target_roles": search_terms, "summary": query}
        )
        ranked = rank_jobs(raw_jobs, profile_dict, top_n=5, min_score=30, require_relevance=True)
        if not ranked:
            return (
                f"I searched Alumnx Jobs for **{', '.join(search_terms)}**, but none of the current openings "
                "closely matched your skills or target role. Try a broader keyword or upload your resume!",
                {"jobs": [], "search_keywords": search_terms},
            )
        reply = (
            f"I found {len(ranked)} relevant role(s) on the Alumnx Jobs portal for "
            f"**{', '.join(search_terms)}**, ranked by skill overlap, relevance, experience, and location:"
        )
        return reply, {"jobs": ranked, "search_keywords": search_terms}

    def _handle_follow_up(
        self,
        db: Session,
        conv: Conversation,
        assistant_msg: Message,
        query: str,
        recent_history: str,
        profile_row: Optional[ResumeProfile],
    ) -> str:
        profile_note = ""
        if profile_row:
            profile_note = (
                f"\nUser Resume Summary: {profile_row.summary}\n"
                f"Extracted Skills: {', '.join(profile_row.extracted_skills or [])}\n"
                f"Target Roles: {', '.join(profile_row.target_roles or [])}"
            )
        prompt = (
            f"<conversation_summary>{conv.rolling_summary or 'None'}</conversation_summary>"
            f"{profile_note}\n"
            f"<recent_history>\n{recent_history}\n</recent_history>\n"
            f"<user_message>{query}</user_message>"
        )
        try:
            resp = self.llm.generate(
                prompt=prompt,
                stage_name="follow_up",
                system_instruction=prompts.FOLLOW_UP_SYSTEM,
                temperature=0.3,
                max_output_tokens=450,
                db=db,
                conversation_id=conv.id,
                message_id=assistant_msg.id,
            )
            return resp.text or "Happy to help! Ask about Alumnx programs or upload your resume to find matching jobs."
        except LLMClientError as exc:
            return f"Sorry, I hit a temporary issue replying ({exc})."

    def handle_resume_upload(
        self,
        db: Session,
        conv: Conversation,
        parsed: ParsedResume,
        user_note: str = "",
    ) -> Dict[str, Any]:
        """Extract profile from redacted resume text, query allowlisted MCP tools, and rank top 5 jobs."""
        user_content = user_note.strip() or f"Uploaded resume: {parsed.filename}"
        user_msg = Message(
            conversation_id=conv.id,
            role="user",
            content=user_content,
            question_category="Job Opportunities",
            metadata_json={
                "resume_attachment": {
                    "filename": parsed.filename,
                    "redacted_contacts": parsed.redaction_counts,
                }
            },
        )
        db.add(user_msg)
        db.flush()

        if conv.title == "New conversation":
            conv.title = f"Resume Review: {parsed.filename[:36]}"

        assistant_msg = Message(
            conversation_id=conv.id,
            role="assistant",
            content="",
            question_category="Job Opportunities",
            metadata_json={},
        )
        db.add(assistant_msg)
        db.flush()

        with trace_span(
            "agent.resume_upload",
            run_type="chain",
            inputs={
                "filename": parsed.filename,
                "redacted_text_preview": parsed.redacted_text[:500],
                "redaction_counts": parsed.redaction_counts,
            },
            metadata={"conversation_id": conv.id, "user_id": conv.user_id, "pii_redacted": True},
            tags=["agent", "resume_upload"],
        ) as span:
            # Stage 2B: Extract structured profile from REDACTED text only
            profile_data: Dict[str, Any] = {}
            try:
                extract_resp = self.llm.generate(
                    prompt=f"<resume_data>\n{parsed.redacted_text[:9000]}\n</resume_data>",
                    stage_name="resume_extraction",
                    system_instruction=prompts.RESUME_EXTRACT_SYSTEM,
                    json_mode=True,
                    temperature=0.1,
                    max_output_tokens=450,
                    db=db,
                    conversation_id=conv.id,
                    message_id=assistant_msg.id,
                )
                if extract_resp.parsed_json:
                    profile_data = extract_resp.parsed_json
            except LLMClientError:
                profile_data = {}

            if not profile_data.get("skills"):
                fallback = _fallback_extract_profile(parsed.redacted_text)
                for k, v in fallback.items():
                    if not profile_data.get(k):
                        profile_data[k] = v

            # Save non-PII structured profile ONLY (raw PDF/DOCX bytes are discarded!)
            profile_row = ResumeProfile(
                user_id=conv.user_id,
                conversation_id=conv.id,
                filename=parsed.filename,
                summary=str(profile_data.get("summary") or "")[:600],
                extracted_skills=[str(s) for s in (profile_data.get("skills") or [])][:20],
                years_experience=float(profile_data["years_experience"])
                if profile_data.get("years_experience") is not None
                else None,
                education=str(profile_data.get("education") or "")[:255] or None,
                target_roles=[str(r) for r in (profile_data.get("target_roles") or [])][:3],
                preferred_location=str(profile_data.get("preferred_location") or "")[:120] or None,
            )
            db.add(profile_row)
            db.flush()

            # Stage 3B: Query BOTH allowlisted read-only MCP tools with redacted text & target roles
            candidates: List[Dict[str, Any]] = []
            mcp_error: Optional[str] = None
            try:
                candidates.extend(self.mcp.search_jobs_by_resume(parsed.redacted_text))
            except MCPConnectionError as exc:
                mcp_error = str(exc)

            for role in (profile_row.target_roles or [])[:2]:
                try:
                    candidates.extend(self.mcp.search_jobs_by_keyword(role))
                except MCPConnectionError as exc:
                    mcp_error = mcp_error or str(exc)

            ranked = rank_jobs(
                candidates,
                {
                    "skills": profile_row.extracted_skills,
                    "years_experience": profile_row.years_experience,
                    "target_roles": profile_row.target_roles,
                    "summary": profile_row.summary,
                    "preferred_location": profile_row.preferred_location,
                },
                top_n=5,
                min_score=30,
                require_relevance=True,
            )

            skills_preview = ", ".join(profile_row.extracted_skills[:8]) or "your listed background"
            roles_preview = ", ".join(profile_row.target_roles[:3]) or "relevant AI/tech roles"
            redacted_total = sum(parsed.redaction_counts.values())
            privacy_note = (
                f" ({redacted_total} personal contact item(s) redacted before searching the portal; raw file not stored.)"
                if redacted_total > 0
                else " (Raw file parsed in memory and not stored.)"
            )

            if ranked:
                reply_text = (
                    f"Thanks for sharing **{parsed.filename}**! I analyzed your profile{privacy_note}\n\n"
                    f"**Key skills:** {skills_preview}\n"
                    f"**Target roles:** {roles_preview}\n\n"
                    f"Here are your **top {len(ranked)} ranked job matches** from the Alumnx Jobs portal:"
                )
            else:
                reason_tail = (
                    f"\n\n*Portal note:* {mcp_error}"
                    if mcp_error
                    else "\n\nNo closely matching roles are currently open on the Alumnx Jobs portal for your skill set."
                )
                reply_text = (
                    f"I analyzed **{parsed.filename}**{privacy_note}\n\n"
                    f"**Key skills:** {skills_preview}\n"
                    f"**Target roles:** {roles_preview}"
                    f"{reason_tail}\n\n"
                    "I never invent job links — once the portal is connected and returns results, matches will appear right here."
                )

            meta = {
                "route": "resume_upload",
                "profile": {
                    "filename": profile_row.filename,
                    "summary": profile_row.summary,
                    "skills": profile_row.extracted_skills,
                    "years_experience": profile_row.years_experience,
                    "education": profile_row.education,
                    "target_roles": profile_row.target_roles,
                    "preferred_location": profile_row.preferred_location,
                },
                "jobs": ranked,
                "redaction_counts": parsed.redaction_counts,
                "mcp_error": mcp_error,
            }
            assistant_msg.content = reply_text
            assistant_msg.metadata_json = meta
            conv.updated_at = datetime.now(timezone.utc)
            db.commit()

            usage = _collect_message_usage(db, assistant_msg.id)
            span.set_outputs(
                {
                    "skills_count": len(profile_row.extracted_skills or []),
                    "target_roles": profile_row.target_roles,
                    "jobs_ranked": len(ranked),
                    "mcp_error": mcp_error,
                    "total_cost_usd": usage["cost_usd"],
                }
            )
            return {
                "user_message": _serialize_message(user_msg, {}),
                "assistant_message": _serialize_message(assistant_msg, usage),
                "conversation_title": conv.title,
            }

    def evaluate_sentiment_if_missing(self, db: Session, message_id: str) -> Optional[Feedback]:
        """Async post-response evaluator: stores `ai_evaluated` ONLY when no human rating exists."""
        existing_human = (
            db.query(Feedback)
            .filter(Feedback.message_id == message_id, Feedback.source == "human_provided")
            .first()
        )
        if existing_human is not None:
            return None

        existing_ai = (
            db.query(Feedback)
            .filter(Feedback.message_id == message_id, Feedback.source == "ai_evaluated")
            .first()
        )
        if existing_ai is not None:
            return existing_ai

        msg = db.query(Message).filter(Message.id == message_id).first()
        if not msg or msg.role != "assistant":
            return None
        meta = msg.metadata_json or {}
        if meta.get("cache_hit") is True:
            return None
        conv = db.query(Conversation).filter(Conversation.id == msg.conversation_id).first()
        if not conv:
            return None

        history = _format_history_window(db, conv.id, limit_turns=3)
        outcome_hints = {
            "route": meta.get("route"),
            "grounded": meta.get("grounded"),
            "abstained": meta.get("abstained"),
            "jobs_returned": len(meta.get("jobs") or []),
            "has_error": bool(meta.get("mcp_error")),
        }
        with trace_span(
            "agent.sentiment_eval",
            run_type="chain",
            inputs={"message_id": message_id, "outcome_hints": outcome_hints},
            metadata={"conversation_id": conv.id},
            tags=["agent", "sentiment_eval"],
        ) as span:
            try:
                resp = self.llm.generate(
                    prompt=(
                        f"<assistant_outcome>{json.dumps(outcome_hints)}</assistant_outcome>\n"
                        f"<conversation_snippet>\n{history}\n</conversation_snippet>"
                    ),
                    stage_name="sentiment_eval",
                    system_instruction=prompts.SENTIMENT_EVAL_SYSTEM,
                    json_mode=True,
                    temperature=0.0,
                    max_output_tokens=180,
                    db=db,
                    conversation_id=conv.id,
                    message_id=msg.id,
                )
                parsed = resp.parsed_json or {}
            except LLMClientError:
                span.set_outputs({"skipped": True, "reason": "llm_error"})
                return None

            sentiment = str(parsed.get("sentiment") or "neutral").strip().lower()
            if sentiment not in VALID_SENTIMENTS:
                sentiment = "neutral"
            confidence = parsed.get("confidence")
            try:
                conf_float = max(0.0, min(1.0, float(confidence))) if confidence is not None else None
            except (TypeError, ValueError):
                conf_float = None

            row = Feedback(
                conversation_id=conv.id,
                message_id=msg.id,
                sentiment=sentiment,
                source="ai_evaluated",
                confidence=conf_float,
                rationale=str(parsed.get("rationale") or "")[:255] or None,
            )
            db.add(row)
            db.commit()
            span.set_outputs({"sentiment": sentiment, "confidence": conf_float})
            return row


def _iso_utc(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc).isoformat()
    return dt.astimezone(timezone.utc).isoformat()


def _serialize_message(msg: Message, usage: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": msg.id,
        "conversation_id": msg.conversation_id,
        "role": msg.role,
        "content": msg.content,
        "question_category": msg.question_category,
        "metadata": msg.metadata_json or {},
        "usage": usage,
        "created_at": _iso_utc(msg.created_at),
    }

"""Core automated test suite verifying security invariants, ranking, RAG, metering, and analytics."""

from __future__ import annotations

import io
import os
import sys
import zipfile
from pathlib import Path

import pytest
from sqlalchemy.exc import IntegrityError

# Ensure backend/ is importable
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ["DEMO_MODE"] = "true"
os.environ["GEMINI_API_KEY"] = ""
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["JWT_SECRET"] = "test-secret-key-for-pytest-only-32plus-bytes"
os.environ["KB_MIN_RELEVANCE_SCORE"] = "0.28"

from app.agent.orchestrator import AgentOrchestrator
from app.core.config import get_settings
from app.core.pricing import estimate_cost_usd
from app.core.security import (
    SlidingWindowRateLimiter,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from app.db.database import get_session_factory, init_db, reset_db_engine
from app.db.models import Conversation, Feedback, LLMCall, Message, User
from app.services.analytics_service import get_dashboard_analytics
from app.services.job_ranker import rank_jobs
from app.services.kb_service import chunk_document, has_sufficient_evidence, hybrid_search, ingest_text
from app.services.llm_client import MeteredGeminiClient
from app.services.mcp_client import (
    AlumnxJobsMCPClient,
    MCPToolNotAllowedError,
    _normalize_jobs_payload,
)
from app.services.resume_parser import (
    ResumeValidationError,
    parse_resume_bytes,
    redact_contact_details,
)


def _make_minimal_docx(paragraphs: list[str]) -> bytes:
    """Create a valid in-memory .docx archive for testing."""
    try:
        from docx import Document

        doc = Document()
        for p in paragraphs:
            doc.add_paragraph(p)
        buf = io.BytesIO()
        doc.save(buf)
        return buf.getvalue()
    except ImportError:
        pass

    body_xml = "".join(
        f'<w:p><w:r><w:t>{p}</w:t></w:r></w:p>' for p in paragraphs
    )
    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{body_xml}</w:body></w:document>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="xml" ContentType="application/xml"/></Types>',
        )
        zf.writestr("word/document.xml", document_xml)
    return buf.getvalue()


@pytest.fixture()
def db_session():
    get_settings.cache_clear()
    reset_db_engine("sqlite:///:memory:")
    init_db()
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


# -------------------- Security & MCP Allowlist --------------------

def test_mcp_blocks_post_job_and_unknown_tools():
    client = AlumnxJobsMCPClient(mcp_url="https://example.invalid/mcp/test")
    with pytest.raises(MCPToolNotAllowedError):
        client.call_tool("post_job", {"title": "Fake Job"})
    with pytest.raises(MCPToolNotAllowedError):
        client.call_tool("delete_job", {"id": "123"})


def test_mcp_payload_normalization():
    raw = {
        "content": [
            {
                "type": "text",
                "text": '[{"title":"AI Engineer","company":"Acme AI","location":"Remote","skills":["Python","RAG"],"url":"https://alumnx.com/jobs/1"}]',
            }
        ]
    }
    jobs = _normalize_jobs_payload(raw)
    assert len(jobs) == 1
    assert jobs[0]["title"] == "AI Engineer"
    assert jobs[0]["url"] == "https://alumnx.com/jobs/1"
    assert "RAG" in jobs[0]["skills"]

    md_resume = {
        "content": [
            {
                "type": "text",
                "text": (
                    "Here are jobs matching your resume's skills and experience:\n\n"
                    "1. **Data Engineer** at Kutlerri.ai\n"
                    "   Experience: 2+ yrs | Location: India | Skills: Data Engineering, SQL, Python, Data Pipelines\n"
                    "   Apply: https://alumnx.com/jobs/db5d083d\n\n"
                    "2. **Senior AI Engineer (Microsoft Security)**\n"
                    "   Mode: hybrid | Location: India | Experience: 6+ yrs\n"
                    "   Apply: https://alumnx.com/jobs/46653489"
                ),
            }
        ]
    }
    md_jobs = _normalize_jobs_payload(md_resume)
    assert len(md_jobs) == 2
    assert md_jobs[0]["company"] == "Kutlerri.ai"
    assert md_jobs[0]["url"] == "https://alumnx.com/jobs/db5d083d"
    assert "SQL" in md_jobs[0]["skills"]
    assert md_jobs[1]["location"] == "India (hybrid)"
    assert md_jobs[1]["experience"] == "6+ yrs"
    assert md_jobs[1]["url"] == "https://alumnx.com/jobs/46653489"


def test_auth_hashing_jwt_and_rate_limiter():
    pw_hash = hash_password("supersecret123")
    assert verify_password("supersecret123", pw_hash)
    assert not verify_password("wrong", pw_hash)

    token = create_access_token("u-1", "learner@example.com", is_admin=True)
    decoded = decode_access_token(token)
    assert decoded["sub"] == "u-1"
    assert decoded["is_admin"] is True

    limiter = SlidingWindowRateLimiter(limit_per_minute=2)
    assert limiter.allow("1.2.3.4") is True
    assert limiter.allow("1.2.3.4") is True
    assert limiter.allow("1.2.3.4") is False
    assert limiter.allow("5.6.7.8") is True


# -------------------- Resume Parsing & PII Redaction --------------------

def test_resume_pii_redaction():
    sample = (
        "Jane Doe\n"
        "Email: jane.doe@example.org\n"
        "Phone: +91 98765 43210\n"
        "LinkedIn: https://linkedin.com/in/janedoe\n"
        "Address: 123 MG Road, Bengaluru\n"
        "Skills: Python, FastAPI, PostgreSQL, RAG, PyTorch\n"
        "Experience: 2020-2024 (3 years building LLM agents and REST APIs)."
    )
    redacted, counts = redact_contact_details(sample)
    assert "jane.doe@example.org" not in redacted
    assert "98765 43210" not in redacted
    assert "linkedin.com" not in redacted
    assert "123 MG Road" not in redacted
    assert "2020-2024" in redacted  # Year ranges must NOT be redacted as phones!
    assert counts["emails"] == 1
    assert counts["phones"] == 1
    assert counts["urls"] == 1
    assert "Python" in redacted and "RAG" in redacted


def test_docx_parsing_in_memory_and_validation_rejections():
    docx_bytes = _make_minimal_docx([
        "Synthetic Test Candidate",
        "Email: candidate@example.com | Phone: +1 555 234 5678",
        "Skills: Python, SQL, Machine Learning, FastAPI, Docker, RAG",
        "Experience: 2 years developing backend APIs and AI pipelines.",
    ])
    parsed = parse_resume_bytes("synthetic_resume.docx", docx_bytes)
    assert "candidate@example.com" not in parsed.redacted_text
    assert "FastAPI" in parsed.redacted_text

    with pytest.raises(ResumeValidationError):
        parse_resume_bytes("malware.exe", b"MZ\x90\x00")
    with pytest.raises(ResumeValidationError):
        parse_resume_bytes("empty.pdf", b"")


# -------------------- Job Re-Ranking --------------------

def test_job_ranker_deduplicates_scores_and_preserves_links():
    profile = {
        "skills": ["Python", "RAG", "FastAPI", "PostgreSQL"],
        "years_experience": 3.0,
        "target_roles": ["AI Engineer"],
        "summary": "Backend and AI Engineer building RAG agents with Python and FastAPI.",
        "preferred_location": "Remote",
    }
    candidates = [
        {
            "title": "AI Engineer",
            "company": "Alpha AI",
            "location": "Remote",
            "experience": "2+ years",
            "skills": ["Python", "RAG", "FastAPI"],
            "description": "Build RAG pipelines and FastAPI services.",
            "url": "https://alumnx.com/jobs/ai-1",
        },
        # Duplicate URL should be dropped
        {
            "title": "AI Engineer (Duplicate)",
            "company": "Alpha AI",
            "location": "Remote",
            "skills": ["Python"],
            "url": "https://alumnx.com/jobs/ai-1",
        },
        {
            "title": "Graphic Designer",
            "company": "Beta Studio",
            "location": "Mumbai",
            "experience": "7+ years",
            "skills": ["Photoshop", "Illustrator", "Figma"],
            "description": "Print layout and branding.",
            "url": "https://alumnx.com/jobs/design-9",
        },
    ]
    ranked = rank_jobs(candidates, profile, top_n=5)
    assert len(ranked) == 2
    assert ranked[0]["url"] == "https://alumnx.com/jobs/ai-1"
    assert ranked[0]["match_score"] > ranked[1]["match_score"]
    assert "RAG" in ranked[0]["matched_skills"]
    assert "Photoshop" in ranked[1]["missing_skills"]


def test_job_ranker_normalizes_skill_aliases_and_filters_irrelevant():
    frontend_profile = {
        "skills": ["React.js", "JavaScript", "TypeScript", "Next.js", "HTML5", "CSS3", "Tailwind CSS"],
        "years_experience": 1.0,
        "target_roles": ["Frontend Developer", "React Developer"],
        "summary": "Frontend engineer specializing in React.js and TypeScript web apps.",
        "preferred_location": "Hyderabad",
    }
    candidates = [
        {
            "title": "Software Development Engineer Intern",
            "company": "Heizen",
            "location": "Hyderabad, India",
            "skills": ["JavaScript", "TypeScript", "Next.js", "Python", "React"],
            "url": "https://alumnx.com/jobs/heizen-1",
        },
        {
            "title": "TV Partner Engineer, YouTube",
            "company": "Google (YouTube)",
            "location": "Bengaluru, India",
            "skills": ["JavaScript", "HTML", "CSS"],
            "url": "https://alumnx.com/jobs/google-1",
        },
        {
            "title": "AI Automation Engineer",
            "company": "DataBeat",
            "location": "Hyderabad, India",
            "skills": ["Python", "SQL"],
            "url": "https://alumnx.com/jobs/databeat-1",
        },
        {
            "title": "Founder's Office (AI-Native Operations)",
            "company": "Bolna",
            "location": "Bengaluru, India",
            "skills": ["Operations", "Strategy"],
            "url": "https://alumnx.com/jobs/bolna-1",
        },
    ]
    ranked = rank_jobs(candidates, frontend_profile, top_n=5, min_score=30, require_relevance=True)
    titles = [j["title"] for j in ranked]
    assert "Software Development Engineer Intern" in titles
    assert "TV Partner Engineer, YouTube" in titles
    assert "AI Automation Engineer" not in titles
    assert "Founder's Office (AI-Native Operations)" not in titles

    heizen = next(j for j in ranked if j["company"] == "Heizen")
    assert "React" in heizen["matched_skills"]
    assert "React" not in heizen["missing_skills"]
    assert "Python" in heizen["missing_skills"]

    google = next(j for j in ranked if j["company"] == "Google (YouTube)")
    assert {"JavaScript", "HTML", "CSS"} <= set(google["matched_skills"])
    assert google["missing_skills"] == []


# -------------------- Knowledge Base Chunking & Hybrid Search --------------------

def test_kb_chunking_retrieval_and_abstention(db_session):
    sample_kb = (
        "# Programs Overview\n"
        "The test apprenticeship program runs for 12 weeks online and focuses on LLM agents.\n\n"
        "# Cohort Schedule\n"
        "Next placeholder cohort opens in March with mentorship sessions on weekends.\n"
    )
    chunks = chunk_document(sample_kb)
    assert len(chunks) == 2

    llm = MeteredGeminiClient()
    count = ingest_text(db_session, sample_kb, doc_source="test_kb", llm_client=llm)
    assert count == 2

    hits = hybrid_search(db_session, "LLM agents apprenticeship duration", llm_client=llm)
    assert has_sufficient_evidence(hits, min_score=0.25)
    assert hits[0].section_title == "Programs Overview"

    off_topic = hybrid_search(db_session, "quantum submarine recipe mars", llm_client=llm)
    assert not has_sufficient_evidence(off_topic, min_score=0.45)


# -------------------- Pricing, Metering, Constraints & Analytics --------------------

def test_pricing_calculation():
    cost = estimate_cost_usd(
        "gemini-2.5-flash",
        input_tokens=1_000_000,
        output_tokens=1_000_000,
        pricing_table={"gemini-2.5-flash": {"input": 0.15, "output": 0.60}},
    )
    assert cost == pytest.approx(0.75)


def test_db_feedback_check_constraint(db_session):
    user = User(email="u@example.com", password_hash=hash_password("pass123"))
    db_session.add(user)
    db_session.flush()
    conv = Conversation(user_id=user.id, title="Test")
    db_session.add(conv)
    db_session.flush()
    msg = Message(conversation_id=conv.id, role="assistant", content="Hi")
    db_session.add(msg)
    db_session.flush()

    bad = Feedback(
        conversation_id=conv.id,
        message_id=msg.id,
        sentiment="happy",
        source="unknown_source",  # Violates CHECK constraint!
    )
    db_session.add(bad)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_end_to_end_orchestrator_metering_and_reconciliation(db_session):
    user = User(email="demo@example.com", full_name="Demo User", password_hash=hash_password("pass123"))
    db_session.add(user)
    db_session.commit()

    conv = Conversation(user_id=user.id, title="New conversation")
    db_session.add(conv)
    db_session.commit()

    llm = MeteredGeminiClient()
    ingest_text(
        db_session,
        "# Programs\nThe example AI engineering cohort covers Python, RAG, and deployment.",
        doc_source="test_kb",
        llm_client=llm,
    )

    class StubMCP(AlumnxJobsMCPClient):
        def call_tool(self, tool_name, arguments):
            self._assert_allowed(tool_name)
            return [
                {
                    "title": "AI Engineer",
                    "company": "Alumnx Partner",
                    "location": "Remote",
                    "skills": ["Python", "RAG", "FastAPI"],
                    "description": "Build production AI agents.",
                    "url": "https://alumnx.com/jobs/stub-1",
                }
            ]

    orch = AgentOrchestrator(llm_client=llm, mcp_client=StubMCP(mcp_url="https://stub"))

    # 1. KB question (should leave no human rating -> AI sentiment eval creates ai_evaluated)
    res1 = orch.handle_text_message(db_session, conv, "Tell me about the AI engineering cohort with Python and RAG")
    a1_id = res1["assistant_message"]["id"]
    assert res1["assistant_message"]["usage"]["input_tokens"] > 0
    stages = {s["stage"] for s in res1["assistant_message"]["usage"]["stages"]}
    assert "intent_routing" in stages
    assert "kb_embedding" in stages  # Embedding calls MUST be metered!

    ai_fb = orch.evaluate_sentiment_if_missing(db_session, a1_id)
    assert ai_fb is not None and ai_fb.source == "ai_evaluated"

    # 2. Resume upload (redacted before MCP + ranked jobs + human feedback overrides AI eval)
    docx_bytes = _make_minimal_docx([
        "Test Candidate",
        "Email: secret@example.com | Phone: +91 90000 11111",
        "Skills: Python, RAG, FastAPI, Docker",
        "Experience: 2 years building AI agents.",
    ])
    parsed = parse_resume_bytes("resume.docx", docx_bytes)
    res2 = orch.handle_resume_upload(db_session, conv, parsed)
    a2_id = res2["assistant_message"]["id"]
    assert len(res2["assistant_message"]["metadata"]["jobs"]) == 1
    assert res2["assistant_message"]["metadata"]["jobs"][0]["url"] == "https://alumnx.com/jobs/stub-1"
    assert res2["assistant_message"]["metadata"]["redaction_counts"]["emails"] == 1

    # Add explicit human rating on message 2; AI eval must NOT create duplicate
    db_session.add(
        Feedback(
            conversation_id=conv.id,
            message_id=a2_id,
            sentiment="happy",
            source="human_provided",
            confidence=1.0,
        )
    )
    db_session.commit()
    assert orch.evaluate_sentiment_if_missing(db_session, a2_id) is None

    # 3. Verify analytics cleanly differentiate Human Provided vs AI Evaluated + reconcile ledger
    analytics = get_dashboard_analytics(db_session, days=30)
    assert analytics["reconciliation"]["matches_dashboard"] is True
    assert analytics["sentiment"]["by_source"]["human_provided"]["total"] == 1
    assert analytics["sentiment"]["by_source"]["ai_evaluated"]["total"] == 1
    assert analytics["kpis"]["total_conversations"] == 1
    assert analytics["kpis"]["total_queries"] == 2
    assert analytics["kpis"]["total_tokens"] == analytics["reconciliation"]["ledger_total_tokens"]


# -------------------- LangSmith Tracing Helper --------------------

def test_langsmith_tracing_noop_and_span_recording(monkeypatch):
    from contextlib import contextmanager
    from app.core import tracing

    # Disabled by default in test env -> safe no-op
    monkeypatch.delenv("LANGSMITH_TRACING", raising=False)
    monkeypatch.delenv("LANGSMITH_API_KEY", raising=False)
    get_settings.cache_clear()
    assert tracing.is_langsmith_enabled() is False

    with tracing.trace_span("test.noop", inputs={"a": 1}) as span:
        span.set_outputs({"b": 2})
        span.add_metadata({"k": "v"})
    assert span.outputs == {"b": 2}
    assert span.metadata == {"k": "v"}

    # Active path with mocked LangSmith SDK trace context manager
    recorded: dict = {}

    class FakeRun:
        def __init__(self):
            self.extra = {"metadata": {}}
            self.ended_with = None

        def end(self, outputs=None, error=None):
            self.ended_with = {"outputs": outputs, "error": error}

    fake_run = FakeRun()

    @contextmanager
    def fake_ls_trace(**kwargs):
        recorded["kwargs"] = kwargs
        yield fake_run

    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setenv("LANGSMITH_API_KEY", "lsv2_test_placeholder")
    monkeypatch.setenv("LANGSMITH_PROJECT", "test-alumnx-proj")
    monkeypatch.setattr(tracing, "_LANGSMITH_INSTALLED", True)
    monkeypatch.setattr(tracing, "_ls_trace", fake_ls_trace)
    get_settings.cache_clear()

    assert tracing.is_langsmith_enabled() is True
    with tracing.trace_span("gemini.intent_routing", run_type="llm", inputs={"prompt": "hi"}) as span:
        span.add_metadata({"ls_model_name": "gemini-3.1-flash-lite"})
        span.set_outputs({"text": "ok", "usage_metadata": {"input_tokens": 5, "output_tokens": 2, "total_tokens": 7}})

    assert recorded["kwargs"]["name"] == "gemini.intent_routing"
    assert recorded["kwargs"]["run_type"] == "llm"
    assert recorded["kwargs"]["project_name"] == "test-alumnx-proj"
    assert fake_run.extra["metadata"]["ls_model_name"] == "gemini-3.1-flash-lite"
    assert fake_run.ended_with["outputs"]["usage_metadata"]["total_tokens"] == 7
    assert fake_run.ended_with["error"] is None

    # Clean up cached settings
    get_settings.cache_clear()

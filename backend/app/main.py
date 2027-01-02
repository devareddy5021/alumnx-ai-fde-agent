"""FastAPI entry point for the Alumnx AI Labs Conversational Agent."""

from __future__ import annotations

from contextlib import asynccontextmanager
import re
import secrets
from typing import Any, Dict, List, Optional
import uuid

from fastapi import (
    BackgroundTasks,
    Depends,
    FastAPI,
    File,
    Form,
    Header,
    HTTPException,
    Query,
    Request,
    UploadFile,
    status,
)
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.agent.orchestrator import AgentOrchestrator, _collect_message_usage, _iso_utc
from app.core.config import get_settings
from app.core.security import (
    AuthError,
    SlidingWindowRateLimiter,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from app.core.tracing import configure_langsmith_env, is_langsmith_enabled
from app.db.database import get_db, get_session_factory, init_db
from app.db.models import Conversation, Feedback, KBChunk, LLMCall, Message, ResumeProfile, User
from app.services.analytics_service import get_dashboard_analytics
from app.services.kb_service import fetch_google_doc_text, ingest_text
from app.services.resume_parser import ResumeValidationError, parse_resume_bytes

settings = get_settings()
rate_limiter = SlidingWindowRateLimiter(limit_per_minute=settings.rate_limit_per_minute)


def _seed_admin_if_configured() -> None:
    if not settings.admin_email or not settings.admin_password:
        return
    db = get_session_factory()()
    try:
        existing = db.query(User).filter(User.email == settings.admin_email).first()
        if not existing:
            db.add(
                User(
                    email=settings.admin_email,
                    full_name="Alumnx Admin",
                    password_hash=hash_password(settings.admin_password),
                    is_admin=True,
                )
            )
            db.commit()
    finally:
        db.close()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    configure_langsmith_env()
    init_db()
    _seed_admin_if_configured()
    yield


app = FastAPI(
    title="Alumnx AI Labs Conversational Agent API",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# -------------------- Schemas --------------------

class RegisterRequest(BaseModel):
    email: str = Field(min_length=4, max_length=255)
    password: str = Field(min_length=6, max_length=128)
    full_name: str = Field(default="Learner", max_length=160)


class LoginRequest(BaseModel):
    email: str
    password: str


class CreateUserRequest(BaseModel):
    full_name: str = Field(min_length=1, max_length=160)
    email: Optional[str] = Field(default=None, max_length=255)


class CreateConversationRequest(BaseModel):
    title: str = Field(default="New conversation", max_length=200)


class SendMessageRequest(BaseModel):
    content: str = Field(min_length=1, max_length=4000)


class FeedbackRequest(BaseModel):
    sentiment: str = Field(pattern="^(happy|neutral|not_happy)$")


class KBIngestRequest(BaseModel):
    text: Optional[str] = None
    doc_url: Optional[str] = None
    doc_source: str = "alumnx_kb"


# -------------------- Auth & Rate-Limit Dependencies --------------------

def _enforce_rate_limit(request: Request) -> None:
    client_ip = request.client.host if request.client else "unknown"
    if not rate_limiter.allow(client_ip):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded. Please wait a moment and try again.",
        )


DEFAULT_GUEST_EMAIL = "guest@alumnx.local"


def _get_or_create_default_user(db: Session) -> User:
    """Return the shared default user so the app works without login or signup."""
    user = db.query(User).filter(User.email == DEFAULT_GUEST_EMAIL).first()
    if user:
        return user
    user = User(
        email=DEFAULT_GUEST_EMAIL,
        full_name="Guest",
        password_hash=hash_password(secrets.token_urlsafe(32)),
        is_admin=False,
    )
    db.add(user)
    try:
        db.commit()
        db.refresh(user)
        return user
    except IntegrityError:
        db.rollback()
        existing = db.query(User).filter(User.email == DEFAULT_GUEST_EMAIL).first()
        if existing:
            return existing
        raise


def get_current_user(
    authorization: Optional[str] = Header(default=None),
    x_user_id: Optional[str] = Header(default=None, alias="X-User-Id"),
    db: Session = Depends(get_db),
) -> User:
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()
        try:
            payload = decode_access_token(token)
            user = db.query(User).filter(User.id == payload.get("sub")).first()
            if user:
                return user
        except AuthError:
            pass
    if x_user_id:
        selected = (
            db.query(User)
            .filter(User.id == x_user_id.strip(), User.is_admin.is_(False))
            .first()
        )
        if selected:
            return selected
    return _get_or_create_default_user(db)


def require_admin(user: User = Depends(get_current_user)) -> User:
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="Admin access required.")
    return user


def _get_owned_conversation(db: Session, conv_id: str, user: User) -> Conversation:
    conv = db.query(Conversation).filter(Conversation.id == conv_id).first()
    if not conv or conv.user_id != user.id:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return conv


def _bg_evaluate_sentiment(message_id: str) -> None:
    db = get_session_factory()()
    try:
        orchestrator = AgentOrchestrator()
        orchestrator.evaluate_sentiment_if_missing(db, message_id)
    finally:
        db.close()


# -------------------- Health & Auth Routes --------------------

@app.get("/api/health")
def health_check(db: Session = Depends(get_db)) -> Dict[str, Any]:
    kb_count = db.query(KBChunk).count()
    return {
        "status": "ok",
        "demo_mode": settings.demo_mode,
        "gemini_configured": bool(settings.gemini_api_key),
        "gemini_model_id": settings.gemini_model_id,
        "mcp_configured": bool(settings.alumnx_mcp_url),
        "langsmith_tracing": is_langsmith_enabled(),
        "kb_chunks": kb_count,
    }


@app.post("/api/auth/register")
def register(payload: RegisterRequest, db: Session = Depends(get_db)) -> Dict[str, Any]:
    email = payload.email.strip().lower()
    if "@" not in email:
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    user = User(
        email=email,
        full_name=payload.full_name.strip() or "Learner",
        password_hash=hash_password(payload.password),
        is_admin=False,
    )
    db.add(user)
    db.commit()
    token = create_access_token(user.id, user.email, user.is_admin)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {"id": user.id, "email": user.email, "full_name": user.full_name, "is_admin": user.is_admin},
    }


@app.post("/api/auth/login")
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> Dict[str, Any]:
    email = payload.email.strip().lower()
    user = db.query(User).filter(User.email == email).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    token = create_access_token(user.id, user.email, user.is_admin)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {"id": user.id, "email": user.email, "full_name": user.full_name, "is_admin": user.is_admin},
    }


@app.get("/api/auth/me")
def me(user: User = Depends(get_current_user)) -> Dict[str, Any]:
    return {"id": user.id, "email": user.email, "full_name": user.full_name, "is_admin": user.is_admin}


@app.get("/api/users")
def list_users(db: Session = Depends(get_db)) -> List[Dict[str, Any]]:
    """List non-admin users for password-free demo profile switching."""
    _get_or_create_default_user(db)
    users = (
        db.query(User)
        .filter(User.is_admin.is_(False))
        .order_by(User.created_at.desc())
        .all()
    )
    return [
        {"id": u.id, "email": u.email, "full_name": u.full_name, "is_admin": u.is_admin}
        for u in users
    ]


@app.post("/api/users", status_code=201)
def create_user(payload: CreateUserRequest, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Create a new learner user without a password or signup flow."""
    full_name = payload.full_name.strip()
    if not full_name:
        raise HTTPException(status_code=400, detail="Please enter a name.")
    raw_email = (payload.email or "").strip().lower()
    if raw_email:
        if "@" not in raw_email:
            raise HTTPException(status_code=400, detail="Please enter a valid email address.")
        if db.query(User).filter(User.email == raw_email).first():
            raise HTTPException(status_code=409, detail="A user with this email already exists.")
        email = raw_email
    else:
        slug = re.sub(r"[^a-z0-9]+", "-", full_name.lower()).strip("-") or "user"
        email = f"{slug[:40]}-{uuid.uuid4().hex[:6]}@alumnx.local"

    user = User(
        email=email,
        full_name=full_name,
        password_hash=hash_password(secrets.token_urlsafe(32)),
        is_admin=False,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return {"id": user.id, "email": user.email, "full_name": user.full_name, "is_admin": user.is_admin}


# -------------------- Profile & Resume Data Routes --------------------

@app.get("/api/profile")
def get_profile(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Return the signed-in user's account info and extracted (non-PII) resume profiles."""
    conv_count = db.query(Conversation).filter(Conversation.user_id == user.id).count()
    profiles = (
        db.query(ResumeProfile)
        .filter(ResumeProfile.user_id == user.id)
        .order_by(ResumeProfile.created_at.desc())
        .all()
    )
    return {
        "user": {
            "id": user.id,
            "email": user.email,
            "full_name": user.full_name,
            "is_admin": user.is_admin,
            "created_at": _iso_utc(user.created_at),
        },
        "conversation_count": conv_count,
        "resume_profiles": [
            {
                "id": p.id,
                "conversation_id": p.conversation_id,
                "filename": p.filename,
                "summary": p.summary,
                "extracted_skills": p.extracted_skills or [],
                "years_experience": p.years_experience,
                "education": p.education,
                "target_roles": p.target_roles or [],
                "preferred_location": p.preferred_location,
                "created_at": _iso_utc(p.created_at),
            }
            for p in profiles
        ],
    }


@app.delete("/api/profile/resumes/{profile_id}")
def delete_resume_profile(
    profile_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, str]:
    profile = (
        db.query(ResumeProfile)
        .filter(ResumeProfile.id == profile_id, ResumeProfile.user_id == user.id)
        .first()
    )
    if not profile:
        raise HTTPException(status_code=404, detail="Resume profile not found.")
    db.delete(profile)
    db.commit()
    return {"status": "deleted", "id": profile_id}


@app.delete("/api/profile/resumes")
def delete_all_resume_profiles(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    count = (
        db.query(ResumeProfile)
        .filter(ResumeProfile.user_id == user.id)
        .delete(synchronize_session=False)
    )
    db.commit()
    return {"status": "deleted", "count": count}


# -------------------- Conversation & Chat Routes --------------------

@app.get("/api/conversations")
def list_conversations(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    convs = (
        db.query(Conversation)
        .filter(Conversation.user_id == user.id)
        .order_by(Conversation.updated_at.desc())
        .all()
    )
    results = []
    for c in convs:
        calls = db.query(LLMCall).filter(LLMCall.conversation_id == c.id).all()
        results.append(
            {
                "id": c.id,
                "title": c.title,
                "updated_at": c.updated_at.isoformat() if c.updated_at else None,
                "total_tokens": sum(int(x.input_tokens or 0) + int(x.output_tokens or 0) for x in calls),
                "total_cost_usd": round(sum(float(x.estimated_cost_usd or 0.0) for x in calls), 8),
            }
        )
    return results


@app.post("/api/conversations", status_code=201)
def create_conversation(
    payload: CreateConversationRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    conv = Conversation(user_id=user.id, title=payload.title.strip() or "New conversation")
    db.add(conv)
    db.commit()
    return {
        "id": conv.id,
        "title": conv.title,
        "updated_at": conv.updated_at.isoformat() if conv.updated_at else None,
        "total_tokens": 0,
        "total_cost_usd": 0.0,
    }


@app.get("/api/conversations/{conv_id}")
def get_conversation_detail(
    conv_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    conv = _get_owned_conversation(db, conv_id, user)
    messages = (
        db.query(Message)
        .filter(Message.conversation_id == conv.id)
        .order_by(Message.created_at.asc())
        .all()
    )
    human_fb_map = {
        f.message_id: f.sentiment
        for f in db.query(Feedback)
        .filter(Feedback.conversation_id == conv.id, Feedback.source == "human_provided")
        .all()
    }
    calls = db.query(LLMCall).filter(LLMCall.conversation_id == conv.id).all()
    calls_by_msg: Dict[str, List[LLMCall]] = {}
    for c in calls:
        if c.message_id:
            calls_by_msg.setdefault(c.message_id, []).append(c)

    serialized_messages = []
    prev_user_id: Optional[str] = None
    for m in messages:
        if m.role == "user":
            prev_user_id = m.id
            usage = {}
        else:
            turn_calls = list(calls_by_msg.get(m.id, []))
            if prev_user_id:
                turn_calls = list(calls_by_msg.get(prev_user_id, [])) + turn_calls
                prev_user_id = None
            stages = [
                {
                    "stage": c.stage_name,
                    "model": c.model_name,
                    "input_tokens": int(c.input_tokens or 0),
                    "output_tokens": int(c.output_tokens or 0),
                    "cost_usd": round(float(c.estimated_cost_usd or 0.0), 8),
                    "latency_ms": int(c.latency_ms or 0),
                }
                for c in turn_calls
            ]
            usage = {
                "input_tokens": sum(s["input_tokens"] for s in stages),
                "output_tokens": sum(s["output_tokens"] for s in stages),
                "cost_usd": round(sum(s["cost_usd"] for s in stages), 8),
                "stages": stages,
            }
        serialized_messages.append(
            {
                "id": m.id,
                "conversation_id": m.conversation_id,
                "role": m.role,
                "content": m.content,
                "question_category": m.question_category,
                "metadata": m.metadata_json or {},
                "human_feedback": human_fb_map.get(m.id),
                "usage": usage,
                "created_at": _iso_utc(m.created_at),
            }
        )

    return {
        "id": conv.id,
        "title": conv.title,
        "rolling_summary": conv.rolling_summary,
        "totals": {
            "input_tokens": sum(int(x.input_tokens or 0) for x in calls),
            "output_tokens": sum(int(x.output_tokens or 0) for x in calls),
            "total_tokens": sum(int(x.input_tokens or 0) + int(x.output_tokens or 0) for x in calls),
            "cost_usd": round(sum(float(x.estimated_cost_usd or 0.0) for x in calls), 8),
        },
        "messages": serialized_messages,
    }


@app.delete("/api/conversations/{conv_id}")
def delete_conversation(
    conv_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, str]:
    """One-click delete removing chat messages, token logs, feedback, and resume profile summary."""
    conv = _get_owned_conversation(db, conv_id, user)
    db.delete(conv)
    db.commit()
    return {"status": "deleted", "id": conv_id}


@app.post("/api/conversations/{conv_id}/messages")
def send_message(
    conv_id: str,
    payload: SendMessageRequest,
    background_tasks: BackgroundTasks,
    _rl: None = Depends(_enforce_rate_limit),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    conv = _get_owned_conversation(db, conv_id, user)
    orchestrator = AgentOrchestrator()
    try:
        result = orchestrator.handle_text_message(db, conv, payload.content)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    assistant_id = result["assistant_message"]["id"]
    background_tasks.add_task(_bg_evaluate_sentiment, assistant_id)
    return result


@app.post("/api/conversations/{conv_id}/resume")
async def upload_resume(
    conv_id: str,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    note: str = Form(default=""),
    _rl: None = Depends(_enforce_rate_limit),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    conv = _get_owned_conversation(db, conv_id, user)
    data = await file.read()
    try:
        parsed = parse_resume_bytes(
            filename=file.filename or "",
            data=data,
            content_type=file.content_type or "",
        )
    except ResumeValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    orchestrator = AgentOrchestrator()
    result = orchestrator.handle_resume_upload(db, conv, parsed, user_note=note)
    background_tasks.add_task(_bg_evaluate_sentiment, result["assistant_message"]["id"])
    return result


@app.post("/api/messages/{message_id}/feedback")
def submit_feedback(
    message_id: str,
    payload: FeedbackRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    msg = db.query(Message).filter(Message.id == message_id).first()
    if not msg or msg.role != "assistant":
        raise HTTPException(status_code=404, detail="Assistant message not found.")
    _get_owned_conversation(db, msg.conversation_id, user)

    existing = (
        db.query(Feedback)
        .filter(Feedback.message_id == msg.id, Feedback.source == "human_provided")
        .first()
    )
    if existing:
        existing.sentiment = payload.sentiment
    else:
        existing = Feedback(
            conversation_id=msg.conversation_id,
            message_id=msg.id,
            sentiment=payload.sentiment,
            source="human_provided",
            confidence=1.0,
            rationale="Explicit user feedback",
        )
        db.add(existing)
    db.commit()
    return {
        "message_id": msg.id,
        "sentiment": existing.sentiment,
        "source": "human_provided",
    }


@app.delete("/api/messages/{message_id}/feedback")
def clear_feedback(
    message_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Allow users to undo/clear their explicit Human Provided rating."""
    msg = db.query(Message).filter(Message.id == message_id).first()
    if not msg or msg.role != "assistant":
        raise HTTPException(status_code=404, detail="Assistant message not found.")
    _get_owned_conversation(db, msg.conversation_id, user)

    deleted = (
        db.query(Feedback)
        .filter(Feedback.message_id == msg.id, Feedback.source == "human_provided")
        .delete(synchronize_session=False)
    )
    db.commit()
    return {"message_id": msg.id, "cleared": deleted > 0}


# -------------------- Admin Analytics & KB Sync Routes --------------------

@app.get("/api/admin/analytics")
def admin_analytics(
    days: int = Query(default=30, ge=1, le=365),
    source: Optional[str] = Query(default=None, pattern="^(human_provided|ai_evaluated)$"),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    return get_dashboard_analytics(db, days=days, source_filter=source)


@app.post("/api/admin/kb/ingest")
def admin_ingest_kb(
    payload: KBIngestRequest,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    if not payload.text and not payload.doc_url:
        raise HTTPException(status_code=400, detail="Provide either 'text' or 'doc_url'.")
    try:
        content = payload.text if payload.text else fetch_google_doc_text(payload.doc_url or "")
        count = ingest_text(db, text=content, doc_source=payload.doc_source, replace_existing=True)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"KB ingestion failed: {exc}") from exc
    return {"status": "ingested", "chunks": count, "doc_source": payload.doc_source}

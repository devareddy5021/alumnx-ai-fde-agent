"""Relational schema enforcing strict source & sentiment separation.

Tables:
  1. users           — per-user authentication & admin role flag
  2. conversations   — chat sessions with rolling memory summary
  3. messages        — user & assistant turns, question category, citations/jobs JSON
  4. llm_calls       — stage-wise token & USD cost ledger (incl. embedding calls!)
  5. feedback        — explicit human_provided vs async ai_evaluated sentiment
  6. resume_profiles — extracted structured skills/experience (NO raw PDF/DOCX stored)
  7. kb_chunks       — Alumnx Knowledge Base chunks + JSON-encoded embedding vector
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
)
from sqlalchemy.orm import relationship

from app.db.database import Base


def _uuid() -> str:
    return str(uuid.uuid4())


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id = Column(String(36), primary_key=True, default=_uuid)
    email = Column(String(255), unique=True, index=True, nullable=False)
    full_name = Column(String(160), nullable=False, default="User")
    password_hash = Column(String(255), nullable=False)
    is_admin = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    conversations = relationship(
        "Conversation", back_populates="user", cascade="all, delete-orphan"
    )
    resume_profiles = relationship(
        "ResumeProfile", back_populates="user", cascade="all, delete-orphan"
    )


class Conversation(Base):
    __tablename__ = "conversations"

    id = Column(String(36), primary_key=True, default=_uuid)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    title = Column(String(200), nullable=False, default="New conversation")
    rolling_summary = Column(Text, nullable=False, default="")
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)

    user = relationship("User", back_populates="conversations")
    messages = relationship(
        "Message",
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="Message.created_at",
    )
    llm_calls = relationship(
        "LLMCall", back_populates="conversation", cascade="all, delete-orphan"
    )
    feedback_items = relationship(
        "Feedback", back_populates="conversation", cascade="all, delete-orphan"
    )
    resume_profiles = relationship(
        "ResumeProfile", back_populates="conversation", cascade="all, delete-orphan"
    )


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint("role IN ('user', 'assistant')", name="ck_messages_role"),
    )

    id = Column(String(36), primary_key=True, default=_uuid)
    conversation_id = Column(
        String(36), ForeignKey("conversations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    role = Column(String(20), nullable=False)
    content = Column(Text, nullable=False)
    question_category = Column(String(64), nullable=True, index=True)
    metadata_json = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    conversation = relationship("Conversation", back_populates="messages")
    llm_calls = relationship("LLMCall", back_populates="message", cascade="all, delete-orphan")
    feedback_items = relationship(
        "Feedback", back_populates="message", cascade="all, delete-orphan"
    )


class LLMCall(Base):
    __tablename__ = "llm_calls"

    id = Column(String(36), primary_key=True, default=_uuid)
    conversation_id = Column(
        String(36), ForeignKey("conversations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    message_id = Column(
        String(36), ForeignKey("messages.id", ondelete="CASCADE"), index=True, nullable=True
    )
    stage_name = Column(String(64), nullable=False, index=True)
    model_name = Column(String(120), nullable=False)
    input_tokens = Column(Integer, nullable=False, default=0)
    output_tokens = Column(Integer, nullable=False, default=0)
    estimated_cost_usd = Column(Numeric(12, 8, asdecimal=False), nullable=False, default=0.0)
    latency_ms = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow, index=True)

    conversation = relationship("Conversation", back_populates="llm_calls")
    message = relationship("Message", back_populates="llm_calls")


class Feedback(Base):
    __tablename__ = "feedback"
    __table_args__ = (
        CheckConstraint(
            "sentiment IN ('happy', 'neutral', 'not_happy')", name="ck_feedback_sentiment"
        ),
        CheckConstraint(
            "source IN ('human_provided', 'ai_evaluated')", name="ck_feedback_source"
        ),
    )

    id = Column(String(36), primary_key=True, default=_uuid)
    conversation_id = Column(
        String(36), ForeignKey("conversations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    message_id = Column(
        String(36), ForeignKey("messages.id", ondelete="CASCADE"), index=True, nullable=False
    )
    sentiment = Column(String(20), nullable=False, index=True)
    source = Column(String(24), nullable=False, index=True)
    confidence = Column(Float, nullable=True)
    rationale = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    conversation = relationship("Conversation", back_populates="feedback_items")
    message = relationship("Message", back_populates="feedback_items")


class ResumeProfile(Base):
    """Stores extracted non-PII career profile ONLY. Raw PDF/DOCX bytes are never persisted."""

    __tablename__ = "resume_profiles"

    id = Column(String(36), primary_key=True, default=_uuid)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    conversation_id = Column(
        String(36), ForeignKey("conversations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    filename = Column(String(255), nullable=False)
    summary = Column(Text, nullable=False, default="")
    extracted_skills = Column(JSON, nullable=False, default=list)
    years_experience = Column(Float, nullable=True)
    education = Column(String(255), nullable=True)
    target_roles = Column(JSON, nullable=False, default=list)
    preferred_location = Column(String(120), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    user = relationship("User", back_populates="resume_profiles")
    conversation = relationship("Conversation", back_populates="resume_profiles")


class KBChunk(Base):
    __tablename__ = "kb_chunks"

    id = Column(String(36), primary_key=True, default=_uuid)
    doc_source = Column(String(255), nullable=False, default="alumnx_kb")
    section_title = Column(String(255), nullable=False, default="General")
    chunk_text = Column(Text, nullable=False)
    embedding_json = Column(JSON, nullable=False, default=list)
    chunk_index = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

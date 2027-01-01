"""Metered Gemini LLM & Embedding client.

Every call — including embedding calls — records input/output tokens, latency,
model ID, and estimated USD cost in the `llm_calls` ledger.
Model IDs come strictly from environment configuration.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import httpx
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.pricing import approximate_token_count, estimate_cost_usd
from app.core.tracing import trace_span
from app.db.models import LLMCall


class LLMClientError(Exception):
    """Raised when the Gemini API cannot complete a request."""


@dataclass
class MeteredResponse:
    text: str
    model_name: str
    stage_name: str
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: float
    latency_ms: int
    usage_record_id: Optional[str] = None
    parsed_json: Optional[Dict[str, Any]] = None
    raw_usage: Dict[str, Any] = field(default_factory=dict)


def _deterministic_embedding(text: str, dims: int = 64) -> List[float]:
    """Lightweight bag-of-words hashed embedding for offline/demo mode."""
    vec = [0.0] * dims
    tokens = re.findall(r"[a-z0-9+#.]+", text.lower())
    if not tokens:
        return vec
    for tok in tokens:
        digest = hashlib.sha256(tok.encode("utf-8")).digest()
        idx = int.from_bytes(digest[:2], "big") % dims
        sign = 1.0 if digest[2] % 2 == 0 else -1.0
        vec[idx] += sign
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [round(v / norm, 6) for v in vec]


def _extract_json_object(text: str) -> Optional[Dict[str, Any]]:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        data = json.loads(cleaned)
        return data if isinstance(data, dict) else None
    except ValueError:
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if not match:
            return None
        try:
            data = json.loads(match.group(0))
            return data if isinstance(data, dict) else None
        except ValueError:
            return None


class MeteredGeminiClient:
    """Thin REST wrapper around Gemini generateContent & embedContent with metering."""

    DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com"

    def __init__(self, timeout_seconds: float = 25.0) -> None:
        self.settings = get_settings()
        self.timeout_seconds = timeout_seconds

    @property
    def models_base_url(self) -> str:
        base = (self.settings.gemini_base_url or self.DEFAULT_BASE_URL).strip().rstrip("/")
        if base.endswith("/v1beta/models"):
            return base
        if base.endswith("/v1beta"):
            return f"{base}/models"
        return f"{base}/v1beta/models"

    @property
    def is_custom_base_url(self) -> bool:
        return not self.models_base_url.startswith(self.DEFAULT_BASE_URL)

    def _auth_headers(self) -> Dict[str, str]:
        return {
            "Content-Type": "application/json",
            "x-goog-api-key": self.settings.gemini_api_key,
        }

    @property
    def has_live_key(self) -> bool:
        return bool(self.settings.gemini_api_key)

    def _record_usage(
        self,
        db: Optional[Session],
        conversation_id: Optional[str],
        message_id: Optional[str],
        stage_name: str,
        model_name: str,
        input_tokens: int,
        output_tokens: int,
        latency_ms: int,
    ) -> tuple[float, Optional[str]]:
        cost = estimate_cost_usd(
            model_name=model_name,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            pricing_table=self.settings.model_pricing,
        )
        record_id: Optional[str] = None
        if db is not None and conversation_id is not None:
            row = LLMCall(
                conversation_id=conversation_id,
                message_id=message_id,
                stage_name=stage_name,
                model_name=model_name,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                estimated_cost_usd=cost,
                latency_ms=latency_ms,
            )
            db.add(row)
            db.flush()
            record_id = row.id
        return cost, record_id

    def generate(
        self,
        prompt: str,
        stage_name: str,
        system_instruction: str = "",
        json_mode: bool = False,
        temperature: float = 0.2,
        max_output_tokens: int = 900,
        db: Optional[Session] = None,
        conversation_id: Optional[str] = None,
        message_id: Optional[str] = None,
    ) -> MeteredResponse:
        model_id = self.settings.gemini_model_id
        start = time.monotonic()

        with trace_span(
            f"gemini.{stage_name}",
            run_type="llm",
            inputs={
                "system_instruction": system_instruction[:2000],
                "prompt": prompt[:6000],
                "json_mode": json_mode,
                "temperature": temperature,
            },
            metadata={
                "ls_provider": "google_genai",
                "ls_model_name": model_id,
                "stage_name": stage_name,
                "conversation_id": conversation_id,
                "message_id": message_id,
                "demo_mode": not self.has_live_key,
            },
            tags=["gemini", stage_name],
        ) as span:
            if not self.has_live_key:
                if not self.settings.demo_mode:
                    raise LLMClientError(
                        "GEMINI_API_KEY is not configured. Set it in your environment or enable DEMO_MODE=true for local testing."
                    )
                text = self._demo_response(stage_name, prompt, json_mode)
                in_tok = approximate_token_count(system_instruction + prompt)
                out_tok = approximate_token_count(text)
                latency_ms = int((time.monotonic() - start) * 1000)
                cost, rec_id = self._record_usage(
                    db, conversation_id, message_id, stage_name, model_id, in_tok, out_tok, latency_ms
                )
                span.set_outputs(
                    {
                        "text": text[:6000],
                        "usage_metadata": {
                            "input_tokens": in_tok,
                            "output_tokens": out_tok,
                            "total_tokens": in_tok + out_tok,
                        },
                    }
                )
                span.add_metadata({"estimated_cost_usd": cost, "latency_ms": latency_ms})
                return MeteredResponse(
                    text=text,
                    model_name=model_id,
                    stage_name=stage_name,
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                    estimated_cost_usd=cost,
                    latency_ms=latency_ms,
                    usage_record_id=rec_id,
                    parsed_json=_extract_json_object(text) if json_mode else None,
                )

            url = f"{self.models_base_url}/{model_id}:generateContent"
            headers = self._auth_headers()
            payload: Dict[str, Any] = {
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {
                    "temperature": temperature,
                    "maxOutputTokens": max_output_tokens,
                },
            }
            if system_instruction:
                payload["systemInstruction"] = {"parts": [{"text": system_instruction}]}
            if json_mode:
                payload["generationConfig"]["responseMimeType"] = "application/json"
            if model_id.startswith("gemini-3") and self.settings.gemini_thinking_level:
                payload["generationConfig"]["thinkingConfig"] = {
                    "thinkingLevel": self.settings.gemini_thinking_level
                }

            last_err: Optional[Exception] = None
            data: Dict[str, Any] = {}
            for attempt in range(2):
                try:
                    with httpx.Client(timeout=self.timeout_seconds) as client:
                        resp = client.post(url, json=payload, headers=headers)
                    if resp.status_code in {429, 500, 502, 503, 504} and attempt == 0:
                        time.sleep(1.0)
                        continue
                    if resp.status_code >= 400:
                        raise LLMClientError(f"Gemini API error ({resp.status_code}): {resp.text[:300]}")
                    data = resp.json()
                    break
                except (httpx.HTTPError, ValueError) as exc:
                    last_err = exc
                    if attempt == 0:
                        time.sleep(0.8)
                        continue
                    raise LLMClientError(f"Gemini request failed: {last_err}") from exc

            latency_ms = int((time.monotonic() - start) * 1000)
            candidates = data.get("candidates") or []
            parts = ((candidates[0].get("content") or {}).get("parts") or []) if candidates else []
            text = "".join(p.get("text", "") for p in parts).strip()

            usage = data.get("usageMetadata") or {}
            in_tok = int(usage.get("promptTokenCount") or approximate_token_count(system_instruction + prompt))
            cand_tok = int(usage.get("candidatesTokenCount") or approximate_token_count(text))
            thought_tok = int(usage.get("thoughtsTokenCount") or 0)
            out_tok = cand_tok + thought_tok

            cost, rec_id = self._record_usage(
                db, conversation_id, message_id, stage_name, model_id, in_tok, out_tok, latency_ms
            )
            span.set_outputs(
                {
                    "text": text[:6000],
                    "usage_metadata": {
                        "input_tokens": in_tok,
                        "output_tokens": out_tok,
                        "total_tokens": in_tok + out_tok,
                    },
                }
            )
            span.add_metadata(
                {
                    "estimated_cost_usd": cost,
                    "latency_ms": latency_ms,
                    "thinking_tokens": thought_tok,
                }
            )
            return MeteredResponse(
                text=text,
                model_name=model_id,
                stage_name=stage_name,
                input_tokens=in_tok,
                output_tokens=out_tok,
                estimated_cost_usd=cost,
                latency_ms=latency_ms,
                usage_record_id=rec_id,
                parsed_json=_extract_json_object(text) if json_mode else None,
                raw_usage=usage,
            )

    def embed(
        self,
        text: str,
        stage_name: str = "kb_embedding",
        db: Optional[Session] = None,
        conversation_id: Optional[str] = None,
        message_id: Optional[str] = None,
    ) -> List[float]:
        model_id = self.settings.gemini_embed_model_id
        start = time.monotonic()
        in_tok = approximate_token_count(text)

        with trace_span(
            f"gemini.{stage_name}",
            run_type="embedding",
            inputs={"text_preview": text[:500], "char_count": len(text)},
            metadata={
                "ls_provider": "google_genai",
                "ls_model_name": model_id,
                "stage_name": stage_name,
                "conversation_id": conversation_id,
                "message_id": message_id,
                "demo_mode": not self.has_live_key,
            },
            tags=["embedding", stage_name],
        ) as span:
            if not self.has_live_key:
                vec = _deterministic_embedding(text)
                latency_ms = int((time.monotonic() - start) * 1000)
                cost, _ = self._record_usage(
                    db, conversation_id, message_id, stage_name, model_id, in_tok, 0, latency_ms
                )
                span.set_outputs(
                    {
                        "dimensions": len(vec),
                        "usage_metadata": {
                            "input_tokens": in_tok,
                            "output_tokens": 0,
                            "total_tokens": in_tok,
                        },
                    }
                )
                span.add_metadata({"estimated_cost_usd": cost, "latency_ms": latency_ms})
                return vec

            url = f"{self.models_base_url}/{model_id}:embedContent"
            headers = self._auth_headers()
            payload: Dict[str, Any] = {
                "model": f"models/{model_id}",
                "content": {"parts": [{"text": text[:6000]}]},
            }
            if model_id.startswith("gemini-embedding") and self.settings.gemini_embed_dimensions > 0:
                payload["outputDimensionality"] = self.settings.gemini_embed_dimensions
            last_err: Optional[Exception] = None
            values: List[float] = []
            for attempt in range(2):
                try:
                    with httpx.Client(timeout=self.timeout_seconds) as client:
                        resp = client.post(url, json=payload, headers=headers)
                    if resp.status_code in {429, 500, 502, 503, 504} and attempt == 0:
                        time.sleep(2.0 if resp.status_code == 429 else 1.0)
                        continue
                    if resp.status_code >= 400:
                        raise LLMClientError(f"Gemini embed error ({resp.status_code}): {resp.text[:200]}")
                    values = (resp.json().get("embedding") or {}).get("values") or []
                    break
                except (httpx.HTTPError, ValueError) as exc:
                    last_err = exc
                    if attempt == 0:
                        time.sleep(1.0)
                        continue
                    raise LLMClientError(f"Gemini embedding request failed: {last_err}") from exc

            latency_ms = int((time.monotonic() - start) * 1000)
            cost, _ = self._record_usage(
                db, conversation_id, message_id, stage_name, model_id, in_tok, 0, latency_ms
            )
            span.set_outputs(
                {
                    "dimensions": len(values),
                    "usage_metadata": {
                        "input_tokens": in_tok,
                        "output_tokens": 0,
                        "total_tokens": in_tok,
                    },
                }
            )
            span.add_metadata({"estimated_cost_usd": cost, "latency_ms": latency_ms})
            return [float(v) for v in values]

    @staticmethod
    def _demo_response(stage_name: str, prompt: str, json_mode: bool) -> str:
        latest_match = re.search(
            r"<latest_user_message>(.*?)</latest_user_message>", prompt, flags=re.DOTALL | re.IGNORECASE
        )
        low = (latest_match.group(1) if latest_match else prompt).lower()
        if stage_name == "intent_routing" and json_mode:
            if re.search(r"\b(?:job|jobs|hiring|role|roles|vacancy|career|opening|openings|internship)\b", low):
                return json.dumps({
                    "route": "job_search",
                    "question_category": "Job Opportunities",
                    "keywords": ["AI Engineer", "Python"],
                })
            if re.search(r"^(?:hi|hello|hey|thanks|thank you)\b", low.strip()):
                return json.dumps({
                    "route": "follow_up",
                    "question_category": "General & Greetings",
                    "keywords": [],
                })
            if re.search(r"\b(?:cohort|admission|apply|batch|date|dates)\b", low):
                cat = "Admissions & Cohorts"
            elif re.search(r"\b(?:founder|founders|about|team)\b", low):
                cat = "About Alumnx"
            else:
                cat = "Programs & Courses"
            return json.dumps({"route": "kb_question", "question_category": cat, "keywords": []})

        if stage_name == "sentiment_eval" and json_mode:
            if any(w in low for w in ["great", "awesome", "thanks", "helpful", "love", "perfect"]):
                return json.dumps({"sentiment": "happy", "confidence": 0.86, "rationale": "Positive tone detected"})
            if any(w in low for w in ["bad", "wrong", "useless", "disappointed", "frustrated", "not working"]):
                return json.dumps({"sentiment": "not_happy", "confidence": 0.84, "rationale": "Negative frustration cues"})
            return json.dumps({"sentiment": "neutral", "confidence": 0.72, "rationale": "Informational query"})

        if stage_name == "memory_summary":
            return "User explored Alumnx AI Labs information and/or requested job guidance."

        if stage_name == "kb_synthesis":
            return (
                "Based on the retrieved Knowledge Base excerpt (DEMO_MODE), please configure "
                "GEMINI_API_KEY for full synthesized answers grounded strictly in the official Alumnx KB."
            )

        return "DEMO_MODE response: configure GEMINI_API_KEY for live Gemini generation."

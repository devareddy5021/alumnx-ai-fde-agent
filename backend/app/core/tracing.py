"""Optional LangSmith observability helper.

Safe, zero-overhead no-op when `LANGSMITH_TRACING=false` or `LANGSMITH_API_KEY` is unset.
Never replaces the `llm_calls` database ledger used for `/admin` cost reconciliation.
Only pass redacted/non-PII payloads to spans.
"""

from __future__ import annotations

import os
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Dict, Iterator, Optional

from app.core.config import get_settings

try:
    import langsmith as _langsmith  # type: ignore[import-not-found]
    from langsmith.run_helpers import trace as _ls_trace  # type: ignore[import-not-found]

    _LANGSMITH_INSTALLED = True
except ImportError:
    _langsmith = None
    _ls_trace = None
    _LANGSMITH_INSTALLED = False


def langsmith_installed() -> bool:
    return _LANGSMITH_INSTALLED


def is_langsmith_enabled() -> bool:
    """True only when LangSmith tracing is explicitly enabled AND an API key is set."""
    settings = get_settings()
    if not (settings.langsmith_tracing and settings.langsmith_api_key):
        return False
    return _LANGSMITH_INSTALLED


def configure_langsmith_env() -> bool:
    """Mirror Settings values into process env vars so the LangSmith SDK picks them up."""
    settings = get_settings()
    if settings.langsmith_tracing and settings.langsmith_api_key:
        os.environ["LANGSMITH_TRACING"] = "true"
        os.environ["LANGSMITH_API_KEY"] = settings.langsmith_api_key
        os.environ["LANGSMITH_PROJECT"] = settings.langsmith_project
        if settings.langsmith_endpoint:
            os.environ["LANGSMITH_ENDPOINT"] = settings.langsmith_endpoint
        return _LANGSMITH_INSTALLED
    return False


@dataclass
class SpanHandle:
    """Lightweight handle for recording outputs/usage inside a traced span."""

    _run: Any = None
    outputs: Dict[str, Any] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def set_outputs(self, outputs: Dict[str, Any]) -> None:
        self.outputs.update(outputs)

    def add_metadata(self, extra: Dict[str, Any]) -> None:
        self.metadata.update(extra)
        if self._run is not None:
            try:
                existing = dict(getattr(self._run, "extra", None) or {})
                meta = dict(existing.get("metadata") or {})
                meta.update(extra)
                existing["metadata"] = meta
                self._run.extra = existing
            except Exception:
                pass


@contextmanager
def trace_span(
    name: str,
    *,
    run_type: str = "chain",
    inputs: Optional[Dict[str, Any]] = None,
    metadata: Optional[Dict[str, Any]] = None,
    tags: Optional[list[str]] = None,
) -> Iterator[SpanHandle]:
    """Context manager emitting a nested LangSmith span when enabled, else a no-op."""
    if not is_langsmith_enabled() or _ls_trace is None:
        yield SpanHandle()
        return

    settings = get_settings()
    safe_meta = {"app_env": settings.app_env, **(metadata or {})}
    try:
        ctx = _ls_trace(
            name=name,
            run_type=run_type,
            inputs=inputs or {},
            metadata=safe_meta,
            tags=tags or [],
            project_name=settings.langsmith_project,
        )
    except Exception:
        yield SpanHandle()
        return

    handle = SpanHandle()
    with ctx as run:
        handle._run = run
        try:
            yield handle
        except Exception as exc:
            try:
                run.end(error=str(exc))
            except Exception:
                pass
            raise
        else:
            if handle.outputs:
                try:
                    run.end(outputs=handle.outputs)
                except Exception:
                    pass

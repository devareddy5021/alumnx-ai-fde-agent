"""Read-only Alumnx Jobs MCP client with a hard-coded tool allowlist.

CRITICAL RULE:
Only `search_jobs_by_resume` and `search_jobs_by_keyword` may ever be invoked.
`post_job` (and any other mutating/unknown tool) is strictly blocked BEFORE any network call.
"""

from __future__ import annotations

import json
import re
import time
from typing import Any, Dict, List, Optional

import httpx

from app.core.config import get_settings
from app.core.tracing import trace_span

ALLOWED_MCP_TOOLS = frozenset({"search_jobs_by_resume", "search_jobs_by_keyword"})


class MCPToolNotAllowedError(PermissionError):
    """Raised whenever code attempts to call a tool outside the read-only allowlist."""


class MCPConnectionError(RuntimeError):
    """Raised when the Alumnx Jobs MCP server is unconfigured, unreachable, or errors."""


_MD_JOB_HEADER_RE = re.compile(
    r"^\s*\d+\.\s+\*\*(.+?)\*\*(?:\s+at\s+(.+?))?\s*$"
)
_APPLY_URL_RE = re.compile(r"(?:Apply|Link|URL)\s*:\s*(https?://\S+)", re.IGNORECASE)


def _parse_markdown_jobs(text: str) -> List[Dict[str, Any]]:
    """Parse Alumnx Jobs MCP markdown-formatted job listings into normalized dicts."""
    lines = text.splitlines()
    jobs: List[Dict[str, Any]] = []
    current: Optional[Dict[str, Any]] = None

    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            continue

        header_match = _MD_JOB_HEADER_RE.match(line)
        if header_match:
            if current and (current.get("title") or current.get("url")):
                jobs.append(_normalize_single_job(current))
            title = header_match.group(1).strip()
            company = (header_match.group(2) or "").strip()
            current = {
                "title": title,
                "company": company or "Alumnx Jobs Portal",
                "location": "",
                "experience": "",
                "description": "",
                "skills": [],
                "url": "",
            }
            continue

        if current is None:
            continue

        url_match = _APPLY_URL_RE.search(line)
        if url_match:
            current["url"] = url_match.group(1).strip().rstrip(".,)")
            continue

        # Parse pipe-separated metadata lines: Mode: hybrid | Location: India | Experience: 2+ yrs | Skills: Python, SQL
        segments = [seg.strip() for seg in line.split("|") if seg.strip()]
        extra_desc: List[str] = []
        mode_val = ""
        for seg in segments:
            low = seg.lower()
            if low.startswith("mode:"):
                mode_val = seg.split(":", 1)[1].strip()
            elif low.startswith("location:"):
                loc = seg.split(":", 1)[1].strip()
                current["location"] = f"{loc} ({mode_val})" if mode_val and mode_val.lower() not in loc.lower() else loc
            elif low.startswith("experience:"):
                current["experience"] = seg.split(":", 1)[1].strip()
            elif low.startswith("company:"):
                current["company"] = seg.split(":", 1)[1].strip()
            elif low.startswith("skills:"):
                sk_str = seg.split(":", 1)[1].strip()
                current["skills"] = [s.strip() for s in sk_str.split(",") if s.strip()]
            elif low == "india" and current["location"]:
                continue
            else:
                extra_desc.append(seg)

        if mode_val and not current["location"]:
            current["location"] = mode_val
        if extra_desc:
            prev = current["description"]
            current["description"] = f"{prev} {' '.join(extra_desc)}".strip()

    if current and (current.get("title") or current.get("url")):
        jobs.append(_normalize_single_job(current))
    return jobs


def _normalize_jobs_payload(payload: Any) -> List[Dict[str, Any]]:
    """Normalize MCP tool outputs (JSON string, markdown text, list, or content blocks)."""
    if payload is None:
        return []

    if isinstance(payload, str):
        try:
            parsed = json.loads(payload)
            return _normalize_jobs_payload(parsed)
        except ValueError:
            return _parse_markdown_jobs(payload)

    if isinstance(payload, dict):
        # MCP standard response wraps results in `content: [{type: "text", text: "..."}]`
        if "content" in payload and isinstance(payload["content"], list):
            jobs: List[Dict[str, Any]] = []
            for block in payload["content"]:
                if isinstance(block, dict) and block.get("type") == "text":
                    jobs.extend(_normalize_jobs_payload(block.get("text")))
            return jobs
        for key in ("jobs", "results", "data", "items"):
            if key in payload and isinstance(payload[key], list):
                return _normalize_jobs_payload(payload[key])
        if payload.get("title") or payload.get("url") or payload.get("link"):
            return [_normalize_single_job(payload)]
        return []

    if isinstance(payload, list):
        return [_normalize_single_job(item) for item in payload if isinstance(item, dict)]

    return []


def _normalize_single_job(item: Dict[str, Any]) -> Dict[str, Any]:
    url = str(
        item.get("url")
        or item.get("link")
        or item.get("job_url")
        or item.get("apply_url")
        or ""
    ).strip()
    skills_raw = item.get("skills") or item.get("required_skills") or item.get("tags") or []
    if isinstance(skills_raw, str):
        skills = [s.strip() for s in skills_raw.split(",") if s.strip()]
    elif isinstance(skills_raw, list):
        skills = [str(s).strip() for s in skills_raw if str(s).strip()]
    else:
        skills = []

    return {
        "title": str(item.get("title") or item.get("role") or "Untitled Role").strip(),
        "company": str(item.get("company") or item.get("organization") or "Alumnx Jobs Portal").strip(),
        "location": str(item.get("location") or item.get("work_mode") or "Not specified").strip(),
        "experience": str(item.get("experience") or item.get("experience_level") or "").strip(),
        "description": str(item.get("description") or item.get("summary") or "").strip(),
        "skills": skills,
        "url": url,
    }


class AlumnxJobsMCPClient:
    """Safe, read-only JSON-RPC client for the Alumnx Jobs MCP server."""

    def __init__(
        self,
        mcp_url: Optional[str] = None,
        timeout_seconds: Optional[float] = None,
    ) -> None:
        settings = get_settings()
        self.mcp_url = (mcp_url if mcp_url is not None else settings.alumnx_mcp_url).strip()
        self.timeout_seconds = timeout_seconds or settings.mcp_timeout_seconds

    def _assert_allowed(self, tool_name: str) -> None:
        if tool_name not in ALLOWED_MCP_TOOLS:
            raise MCPToolNotAllowedError(
                f"Blocked MCP tool '{tool_name}'. Only read-only search tools "
                f"{sorted(ALLOWED_MCP_TOOLS)} are permitted."
            )

    def call_tool(self, tool_name: str, arguments: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Invoke an allowlisted MCP tool via HTTP JSON-RPC with strict timeout & 1 retry."""
        self._assert_allowed(tool_name)

        if not self.mcp_url:
            raise MCPConnectionError(
                "ALUMNX_MCP_URL is not configured. Add your personal MCP link to the backend .env file."
            )

        safe_args = {
            k: (v[:500] if k == "resumeText" and isinstance(v, str) else v)
            for k, v in arguments.items()
        }
        with trace_span(
            f"mcp.{tool_name}",
            run_type="tool",
            inputs={"tool_name": tool_name, "arguments": safe_args},
            metadata={"read_only_allowlist": True},
            tags=["mcp", tool_name],
        ) as span:
            rpc_body = {
                "jsonrpc": "2.0",
                "id": int(time.time() * 1000),
                "method": "tools/call",
                "params": {
                    "name": tool_name,
                    "arguments": arguments,
                },
            }
            headers = {
                "Content-Type": "application/json",
                "Accept": "application/json, text/event-stream",
            }

            last_err: Optional[Exception] = None
            for attempt in range(2):
                try:
                    with httpx.Client(timeout=self.timeout_seconds) as client:
                        resp = client.post(self.mcp_url, json=rpc_body, headers=headers)
                    if resp.status_code in {429, 500, 502, 503, 504} and attempt == 0:
                        time.sleep(0.6)
                        continue
                    if resp.status_code >= 400:
                        raise MCPConnectionError(
                            f"Alumnx Jobs MCP returned HTTP {resp.status_code}."
                        )

                    raw_text = resp.text.strip()
                    # Support SSE-framed JSON-RPC responses (data: {...})
                    if "data:" in raw_text and not raw_text.startswith("{"):
                        json_lines = [
                            ln[5:].strip() for ln in raw_text.splitlines() if ln.startswith("data:")
                        ]
                        data = json.loads(json_lines[-1]) if json_lines else {}
                    else:
                        data = resp.json()

                    if data.get("error"):
                        raise MCPConnectionError(f"MCP error: {data['error']}")
                    jobs = _normalize_jobs_payload(data.get("result"))
                    span.set_outputs({"job_count": len(jobs)})
                    return jobs
                except (httpx.HTTPError, ValueError) as exc:
                    last_err = exc
                    if attempt == 0:
                        time.sleep(0.5)
                        continue
                    raise MCPConnectionError(f"Failed to reach Alumnx Jobs MCP: {last_err}") from exc

            span.set_outputs({"job_count": 0})
            return []

    def search_jobs_by_keyword(self, keyword: str, top_n: int = 10) -> List[Dict[str, Any]]:
        clean_kw = " ".join(keyword.strip().split()[:6])
        if not clean_kw:
            return []
        return self.call_tool("search_jobs_by_keyword", {"keyword": clean_kw, "topN": top_n})

    def search_jobs_by_resume(self, redacted_resume_text: str, top_n: int = 10) -> List[Dict[str, Any]]:
        return self.call_tool(
            "search_jobs_by_resume",
            {"resumeText": redacted_resume_text, "topN": top_n},
        )

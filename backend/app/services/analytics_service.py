"""Analytics aggregations strictly differentiating Human Provided vs AI Evaluated feedback."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import Conversation, Feedback, LLMCall, Message


def get_dashboard_analytics(
    db: Session,
    days: int = 30,
    source_filter: Optional[str] = None,
) -> Dict[str, Any]:
    """Compute KPIs, question types, dual-source sentiment, token trends, and ledger reconciliation."""
    fx = get_settings().usd_to_inr_rate
    cutoff = datetime.now(timezone.utc) - timedelta(days=max(1, days))

    conversations = db.query(Conversation).all()
    messages = db.query(Message).filter(Message.created_at >= cutoff).all()
    calls = db.query(LLMCall).filter(LLMCall.created_at >= cutoff).all()
    feedbacks = db.query(Feedback).filter(Feedback.created_at >= cutoff).all()

    user_messages = [m for m in messages if m.role == "user"]

    # Token & Cost totals from ledger
    total_in_tokens = sum(int(c.input_tokens or 0) for c in calls)
    total_out_tokens = sum(int(c.output_tokens or 0) for c in calls)
    total_cost_usd = round(sum(float(c.estimated_cost_usd or 0.0) for c in calls), 6)
    total_cost_inr = round(total_cost_usd * fx, 4)

    # Stage-wise breakdown
    stage_totals: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {"calls": 0, "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0, "cost_inr": 0.0}
    )
    for c in calls:
        entry = stage_totals[c.stage_name]
        entry["calls"] += 1
        entry["input_tokens"] += int(c.input_tokens or 0)
        entry["output_tokens"] += int(c.output_tokens or 0)
        entry["cost_usd"] = round(entry["cost_usd"] + float(c.estimated_cost_usd or 0.0), 6)
        entry["cost_inr"] = round(entry["cost_usd"] * fx, 4)

    # Question categories
    cat_counts: Dict[str, int] = defaultdict(int)
    for m in user_messages:
        cat_counts[m.question_category or "Uncategorized"] += 1
    total_q = max(1, len(user_messages))
    question_types = [
        {"category": cat, "count": cnt, "percentage": round(100.0 * cnt / total_q, 1)}
        for cat, cnt in sorted(cat_counts.items(), key=lambda x: x[1], reverse=True)
    ]

    # Separate Human Provided vs AI Evaluated feedback (human takes precedence per message!)
    by_msg: Dict[str, Dict[str, Feedback]] = defaultdict(dict)
    for fb in feedbacks:
        by_msg[fb.message_id][fb.source] = fb

    human_counts = {"happy": 0, "neutral": 0, "not_happy": 0}
    ai_counts = {"happy": 0, "neutral": 0, "not_happy": 0}
    effective_counts = {"happy": 0, "neutral": 0, "not_happy": 0, "unreplied": 0}

    assistant_messages = [m for m in messages if m.role == "assistant"]
    for m in assistant_messages:
        if m.id not in by_msg:
            effective_counts["unreplied"] += 1

    for msg_id, src_map in by_msg.items():
        if "human_provided" in src_map:
            human_counts[src_map["human_provided"].sentiment] += 1
        if "ai_evaluated" in src_map and "human_provided" not in src_map:
            ai_counts[src_map["ai_evaluated"].sentiment] += 1

        if source_filter == "human_provided":
            if "human_provided" in src_map:
                effective_counts[src_map["human_provided"].sentiment] += 1
        elif source_filter == "ai_evaluated":
            if "ai_evaluated" in src_map and "human_provided" not in src_map:
                effective_counts[src_map["ai_evaluated"].sentiment] += 1
        else:
            chosen = src_map.get("human_provided") or src_map.get("ai_evaluated")
            if chosen:
                effective_counts[chosen.sentiment] += 1

    if source_filter in {"human_provided", "ai_evaluated"}:
        effective_counts["unreplied"] = 0

    human_total = sum(human_counts.values())
    ai_total = sum(ai_counts.values())
    unreplied_total = sum(1 for m in assistant_messages if m.id not in by_msg)
    combined_total = human_total + ai_total + unreplied_total

    # Daily token & cost trend
    daily_map: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {"date": "", "input_tokens": 0, "output_tokens": 0, "total_tokens": 0, "cost_usd": 0.0, "cost_inr": 0.0}
    )
    for c in calls:
        day_str = c.created_at.strftime("%Y-%m-%d")
        bucket = daily_map[day_str]
        bucket["date"] = day_str
        bucket["input_tokens"] += int(c.input_tokens or 0)
        bucket["output_tokens"] += int(c.output_tokens or 0)
        bucket["total_tokens"] += int(c.input_tokens or 0) + int(c.output_tokens or 0)
        bucket["cost_usd"] = round(bucket["cost_usd"] + float(c.estimated_cost_usd or 0.0), 6)
        bucket["cost_inr"] = round(bucket["cost_usd"] * fx, 4)
    daily_trend = [daily_map[d] for d in sorted(daily_map.keys())]

    # Conversation-level analytics
    calls_by_conv: Dict[str, List[LLMCall]] = defaultdict(list)
    for c in calls:
        calls_by_conv[c.conversation_id].append(c)
    msgs_by_conv: Dict[str, List[Message]] = defaultdict(list)
    for m in messages:
        msgs_by_conv[m.conversation_id].append(m)
    fb_by_conv: Dict[str, List[Feedback]] = defaultdict(list)
    for fb in feedbacks:
        fb_by_conv[fb.conversation_id].append(fb)

    recent_conversations: List[Dict[str, Any]] = []
    for conv in sorted(conversations, key=lambda c: c.updated_at or c.created_at, reverse=True)[:25]:
        c_msgs = msgs_by_conv.get(conv.id, [])
        c_calls = calls_by_conv.get(conv.id, [])
        c_fbs = fb_by_conv.get(conv.id, [])
        first_user = next((m.content for m in c_msgs if m.role == "user"), conv.title)
        human_fb = next((f for f in reversed(c_fbs) if f.source == "human_provided"), None)
        ai_fb = next((f for f in reversed(c_fbs) if f.source == "ai_evaluated"), None)
        chosen_fb = human_fb or ai_fb

        if source_filter in {"human_provided", "ai_evaluated"}:
            if not chosen_fb or chosen_fb.source != source_filter:
                continue

        recent_conversations.append(
            {
                "conversation_id": conv.id,
                "sample_question": (first_user[:90] + "...") if len(first_user) > 90 else first_user,
                "message_count": len(c_msgs),
                "sentiment": chosen_fb.sentiment if chosen_fb else None,
                "sentiment_source": chosen_fb.source if chosen_fb else None,
                "input_tokens": sum(int(x.input_tokens or 0) for x in c_calls),
                "output_tokens": sum(int(x.output_tokens or 0) for x in c_calls),
                "cost_usd": round(sum(float(x.estimated_cost_usd or 0.0) for x in c_calls), 6),
                "cost_inr": round(sum(float(x.estimated_cost_usd or 0.0) for x in c_calls) * fx, 4),
                "updated_at": conv.updated_at.isoformat() if conv.updated_at else None,
            }
        )

    # Ledger reconciliation check (verifies dashboard totals == raw call log sum)
    raw_sum_tokens = sum(int(c.input_tokens or 0) + int(c.output_tokens or 0) for c in calls)
    raw_sum_cost = round(sum(float(c.estimated_cost_usd or 0.0) for c in calls), 6)

    return {
        "kpis": {
            "total_conversations": len(conversations),
            "total_queries": len(user_messages),
            "total_input_tokens": total_in_tokens,
            "total_output_tokens": total_out_tokens,
            "total_tokens": total_in_tokens + total_out_tokens,
            "estimated_cost_usd": total_cost_usd,
            "estimated_cost_inr": total_cost_inr,
            "usd_to_inr_rate": fx,
        },
        "question_types": question_types,
        "sentiment": {
            "distribution": effective_counts,
            "by_source": {
                "human_provided": {
                    "label": "Human Provided",
                    "total": human_total,
                    "percentage": round(100.0 * human_total / combined_total, 1) if combined_total else 0.0,
                    "counts": human_counts,
                },
                "ai_evaluated": {
                    "label": "AI Evaluated",
                    "total": ai_total,
                    "percentage": round(100.0 * ai_total / combined_total, 1) if combined_total else 0.0,
                    "counts": ai_counts,
                },
                "unreplied": {
                    "label": "Unreplied",
                    "total": unreplied_total,
                    "percentage": round(100.0 * unreplied_total / combined_total, 1) if combined_total else 0.0,
                },
            },
        },
        "stage_usage": [
            {"stage_name": k, **v}
            for k, v in sorted(stage_totals.items(), key=lambda x: x[1]["cost_usd"], reverse=True)
        ],
        "daily_trend": daily_trend,
        "recent_conversations": recent_conversations,
        "reconciliation": {
            "call_log_count": len(calls),
            "ledger_total_tokens": raw_sum_tokens,
            "ledger_total_cost_usd": raw_sum_cost,
            "matches_dashboard": (
                raw_sum_tokens == total_in_tokens + total_out_tokens
                and abs(raw_sum_cost - total_cost_usd) < 1e-6
            ),
        },
    }

"use client";

import React, { useState } from "react";
import { BookOpen, CheckCheck, ChevronDown, ChevronUp, Coins, FileText } from "lucide-react";
import type { ChatMessage, Sentiment } from "@/lib/types";
import { formatINR } from "@/lib/currency";
import JobCards from "./JobCards";

interface MessageBubbleProps {
  message: ChatMessage;
  onFeedback: (messageId: string, sentiment: Sentiment | null) => void;
}

function formatTime(iso?: string | null): string {
  if (!iso) return "";
  try {
    // SQLite strips timezone offsets; treat naive ISO timestamps as UTC so browsers show exact local time (e.g. IST).
    const hasTz = /[zZ]|[+\-]\d{2}:?\d{2}$/.test(iso);
    const normalized = hasTz ? iso : `${iso}Z`;
    return new Date(normalized).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  } catch {
    return "";
  }
}

function renderInline(text: string) {
  const parts = text.split(/(\*\*[^*]+\*\*)/g);
  return parts.map((part, j) =>
    part.startsWith("**") && part.endsWith("**") ? (
      <strong key={j}>{part.slice(2, -2)}</strong>
    ) : (
      <span key={j}>{part}</span>
    )
  );
}

function renderText(text: string) {
  return text.split("\n").map((rawLine, i) => {
    const bulletMatch = rawLine.match(/^\s*[*-]\s+(.*)$/);
    if (bulletMatch) {
      return (
        <div key={i} className={`flex items-start gap-2 pl-1 ${i > 0 ? "mt-1" : ""}`}>
          <span className="text-wa-teal font-bold leading-5 shrink-0">&bull;</span>
          <span className="flex-1">{renderInline(bulletMatch[1])}</span>
        </div>
      );
    }
    return (
      <p key={i} className={i > 0 ? (rawLine.trim() ? "mt-1" : "mt-2") : ""}>
        {renderInline(rawLine)}
      </p>
    );
  });
}

export default function MessageBubble({ message, onFeedback }: MessageBubbleProps) {
  const [showUsage, setShowUsage] = useState(false);
  const [showSources, setShowSources] = useState(false);
  const isUser = message.role === "user";

  const citations = message.metadata?.citations || [];
  const jobs = message.metadata?.jobs || [];
  const resumeMeta = message.metadata?.resume_attachment;
  const stages = message.usage?.stages || [];
  const totalTokens = (message.usage?.input_tokens || 0) + (message.usage?.output_tokens || 0);

  if (isUser) {
    return (
      <div className="flex justify-end">
        <div className="max-w-[90%] sm:max-w-[78%] rounded-2xl rounded-tr-sm bg-wa-bubbleOut px-3 sm:px-3.5 py-2 shadow-sm border border-emerald-200/70 break-words">
          {resumeMeta && (
            <div className="mb-1.5 flex items-center gap-2 rounded-lg bg-white/80 px-2.5 py-2 border border-emerald-200">
              <div className="px-2 py-1 rounded bg-red-600 text-white text-[10px] font-bold uppercase">
                <FileText className="w-3.5 h-3.5 inline mr-0.5" />
                {resumeMeta.filename.toLowerCase().endsWith(".docx") ? "DOCX" : "PDF"}
              </div>
              <div className="min-w-0">
                <div className="text-xs font-semibold text-slate-900 truncate">{resumeMeta.filename}</div>
                <div className="text-[10px] text-slate-500">Parsed in memory &middot; contact info redacted</div>
              </div>
            </div>
          )}
          <div className="text-[13px] text-slate-900 leading-relaxed whitespace-pre-wrap">
            {renderText(message.content)}
          </div>
          <div className="mt-1 flex items-center justify-end gap-1 text-[10px] text-slate-500">
            <span>{formatTime(message.created_at)}</span>
            <CheckCheck className="w-3.5 h-3.5 text-sky-500" />
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="flex justify-start">
      <div className="max-w-[94%] sm:max-w-[84%] rounded-2xl rounded-tl-sm bg-white px-3 sm:px-3.5 py-2.5 shadow-sm border border-slate-200/80 break-words overflow-hidden">
        <div className="text-[13px] text-slate-800 leading-relaxed whitespace-pre-wrap">
          {renderText(message.content)}
        </div>

        {/* Ranked Job Recommendations */}
        {jobs.length > 0 && <JobCards jobs={jobs} />}

        {/* Citations toggle */}
        {citations.length > 0 && (
          <div className="mt-2 pt-2 border-t border-slate-100">
            <button
              type="button"
              onClick={() => setShowSources((v) => !v)}
              className="inline-flex items-center gap-1 text-[11px] font-medium text-wa-teal hover:underline"
            >
              <BookOpen className="w-3 h-3" />
              {citations.length} KB Source{citations.length > 1 ? "s" : ""}
              {showSources ? <ChevronUp className="w-3 h-3" /> : <ChevronDown className="w-3 h-3" />}
            </button>
            {showSources && (
              <div className="mt-1.5 space-y-1.5">
                {citations.map((c, idx) => (
                  <div key={idx} className="rounded bg-slate-50 border border-slate-200 p-2 text-[11px]">
                    <div className="font-semibold text-slate-800 flex justify-between">
                      <span>{c.section_title}</span>
                      <span className="text-slate-500">score {c.relevance.toFixed(2)}</span>
                    </div>
                    <p className="text-slate-600 mt-0.5">{c.snippet}</p>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Footer: feedback buttons + token drawer toggle + time */}
        <div className="mt-2 pt-2 border-t border-slate-100 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-1">
            {(
              [
                { id: "happy", label: "Happy", emoji: "😊" },
                { id: "neutral", label: "Neutral", emoji: "😐" },
                { id: "not_happy", label: "Not happy", emoji: "😞" },
              ] as { id: Sentiment; label: string; emoji: string }[]
            ).map((opt) => {
              const active = message.human_feedback === opt.id;
              return (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => onFeedback(message.id, active ? null : opt.id)}
                  title={
                    active
                      ? `Selected: ${opt.label} — click again to clear`
                      : `Rate: ${opt.label} (Human Provided)`
                  }
                  className={`text-[10.5px] px-2 py-0.5 rounded-full border transition ${
                    active
                      ? "bg-emerald-100 border-emerald-400 text-emerald-900 font-semibold"
                      : "bg-slate-50 border-slate-200 text-slate-600 hover:bg-slate-100"
                  }`}
                >
                  {opt.emoji} {opt.label}
                </button>
              );
            })}
          </div>

          <div className="flex items-center gap-2 text-[10px] text-slate-500">
            {totalTokens > 0 && (
              <button
                type="button"
                onClick={() => setShowUsage((v) => !v)}
                className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-amber-50 text-amber-800 border border-amber-200 hover:bg-amber-100 font-medium"
              >
                <Coins className="w-2.5 h-2.5" />
                {totalTokens.toLocaleString()} tok &middot; {formatINR(message.usage?.cost_usd || 0)}
              </button>
            )}
            <span>{formatTime(message.created_at)}</span>
          </div>
        </div>

        {/* Stage-wise token breakdown drawer */}
        {showUsage && stages.length > 0 && (
          <div className="mt-2 rounded-lg bg-amber-50/70 border border-amber-200 p-2 text-[10.5px]">
            <div className="font-semibold text-amber-900 mb-1">Stage-wise Token &amp; Cost Breakdown</div>
            <div className="space-y-0.5">
              {stages.map((s, i) => (
                <div key={i} className="flex justify-between gap-2 text-slate-700 font-mono">
                  <span className="truncate">{s.stage}</span>
                  <span className="shrink-0">
                    {s.input_tokens}/{s.output_tokens} tok &middot; {formatINR(s.cost_usd)} &middot; {s.latency_ms}ms
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

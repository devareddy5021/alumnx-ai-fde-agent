"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { ArrowLeft, CheckCircle2, Database, Loader2, Upload } from "lucide-react";
import AdminCharts from "@/components/AdminCharts";
import { api } from "@/lib/api";
import { formatINRValue } from "@/lib/currency";
import type { AnalyticsResponse, FeedbackSource } from "@/lib/types";

export default function AdminPage() {
  const [days, setDays] = useState(30);
  const [source, setSource] = useState<FeedbackSource | "">("");
  const [data, setData] = useState<AnalyticsResponse | null>(null);
  const [error, setError] = useState("");
  const [docUrl, setDocUrl] = useState("");
  const [kbStatus, setKbStatus] = useState("");
  const [syncingKb, setSyncingKb] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  const loadAnalytics = useCallback(async () => {
    setError("");
    try {
      const resp = await api.getAdminAnalytics(days, source || undefined);
      setData(resp);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load analytics.");
    }
  }, [days, source]);

  useEffect(() => {
    loadAnalytics();
  }, [loadAnalytics]);

  const handleSyncKB = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!docUrl.trim() || syncingKb) return;
    setSyncingKb(true);
    setKbStatus("Syncing Knowledge Base from Google Doc...");
    try {
      const res = await api.ingestKB({ doc_url: docUrl.trim() });
      setKbStatus(`Synced ${res.chunks} Knowledge Base chunks successfully (previous chunks replaced).`);
      setDocUrl("");
      void loadAnalytics();
    } catch (err) {
      setKbStatus(err instanceof Error ? err.message : "KB sync failed.");
    } finally {
      setSyncingKb(false);
    }
  };

  const handleUploadKBFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file || syncingKb) return;
    const lower = file.name.toLowerCase();
    if (!lower.endsWith(".txt") && !lower.endsWith(".md")) {
      setKbStatus("Please upload a .txt or .md Knowledge Base file.");
      return;
    }
    setSyncingKb(true);
    setKbStatus(`Uploading and embedding ${file.name}...`);
    try {
      const text = await file.text();
      if (!text.trim()) {
        setKbStatus("The uploaded file is empty.");
        return;
      }
      const res = await api.ingestKB({ text });
      setKbStatus(`Uploaded ${file.name}: synced ${res.chunks} Knowledge Base chunks (previous chunks replaced).`);
      void loadAnalytics();
    } catch (err) {
      setKbStatus(err instanceof Error ? err.message : "KB file upload failed.");
    } finally {
      setSyncingKb(false);
    }
  };

  return (
    <div className="min-h-screen bg-slate-100">
      <header className="bg-indigo-900 text-white px-6 py-4 shadow">
        <div className="max-w-7xl mx-auto flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">
              <Link href="/" className="text-indigo-200 hover:text-white text-xs inline-flex items-center gap-1">
                <ArrowLeft className="w-3.5 h-3.5" /> Chat
              </Link>
              <span className="opacity-40">|</span>
              <span className="text-xs text-indigo-200">Alumnx AI Labs</span>
            </div>
            <h1 className="text-xl font-bold mt-0.5">Agent Analytics Dashboard</h1>
            <p className="text-xs text-indigo-200">
              Question types, dual-source sentiment, stage-wise token usage &amp; estimated cost (INR &middot; 1 USD = ₹{data?.kpis.usd_to_inr_rate ?? 93.66})
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <select
              value={days}
              onChange={(e) => setDays(Number(e.target.value))}
              className="rounded-lg bg-white/15 border border-white/25 text-white text-xs px-3 py-1.5"
            >
              <option value={7} className="text-slate-900">Last 7 days</option>
              <option value={30} className="text-slate-900">Last 30 days</option>
              <option value={90} className="text-slate-900">Last 90 days</option>
            </select>
            <select
              value={source}
              onChange={(e) => setSource(e.target.value as FeedbackSource | "")}
              className="rounded-lg bg-white/15 border border-white/25 text-white text-xs px-3 py-1.5"
            >
              <option value="" className="text-slate-900">All Sources</option>
              <option value="human_provided" className="text-slate-900">Human Provided Only</option>
              <option value="ai_evaluated" className="text-slate-900">AI Evaluated Only</option>
            </select>
          </div>
        </div>
      </header>

      <main className="max-w-7xl mx-auto p-6 space-y-5">
        {error && (
          <div className="rounded-lg bg-red-50 border border-red-200 px-4 py-2 text-xs text-red-700">
            {error}
          </div>
        )}

        {!data ? (
          <div className="text-center py-12 text-sm text-slate-600">
            <Loader2 className="w-5 h-5 animate-spin inline mr-2" /> Loading analytics...
          </div>
        ) : (
          <>
            {/* KPI Strip */}
            <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
              {[
                { label: "Total Conversations", value: data.kpis.total_conversations.toLocaleString() },
                { label: "Total Queries", value: data.kpis.total_queries.toLocaleString() },
                { label: "Total Tokens", value: data.kpis.total_tokens.toLocaleString() },
                { label: "Estimated Cost", value: formatINRValue(data.kpis.estimated_cost_inr) },
                {
                  label: "Ledger Check",
                  value: data.reconciliation.matches_dashboard ? "Reconciled" : "Mismatch",
                  good: data.reconciliation.matches_dashboard,
                },
              ].map((kpi) => (
                <div key={kpi.label} className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
                  <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                    {kpi.label}
                  </div>
                  <div className="text-xl font-bold text-slate-900 mt-1 flex items-center gap-1.5">
                    {kpi.good && <CheckCircle2 className="w-4 h-4 text-emerald-600" />}
                    {kpi.value}
                  </div>
                </div>
              ))}
            </div>

            <AdminCharts data={data} />

            {/* Recent Conversations & Stage Usage */}
            <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
              <div className="lg:col-span-2 bg-white rounded-xl border border-slate-200 p-4 shadow-sm overflow-x-auto">
                <h3 className="text-sm font-bold text-slate-900 mb-3">Recent Conversations</h3>
                <table className="w-full text-xs">
                  <thead>
                    <tr className="text-left text-slate-500 border-b border-slate-200">
                      <th className="py-2 pr-3">Sample Question</th>
                      <th className="py-2 pr-3">Sentiment</th>
                      <th className="py-2 pr-3">Source</th>
                      <th className="py-2 pr-3">Tokens (In/Out)</th>
                      <th className="py-2">Cost</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {data.recent_conversations.map((c) => (
                      <tr key={c.conversation_id}>
                        <td className="py-2 pr-3 max-w-[240px] truncate text-slate-800">
                          {c.sample_question}
                        </td>
                        <td className="py-2 pr-3 capitalize">{c.sentiment?.replace("_", " ") || "—"}</td>
                        <td className="py-2 pr-3">
                          {c.sentiment_source === "human_provided" ? (
                            <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-emerald-100 text-emerald-800">
                              Human Provided
                            </span>
                          ) : c.sentiment_source === "ai_evaluated" ? (
                            <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-amber-100 text-amber-800">
                              AI Evaluated
                            </span>
                          ) : (
                            <span className="text-slate-400">Pending</span>
                          )}
                        </td>
                        <td className="py-2 pr-3 font-mono text-slate-600">
                          {c.input_tokens.toLocaleString()} / {c.output_tokens.toLocaleString()}
                        </td>
                        <td className="py-2 font-mono text-slate-800">{formatINRValue(c.cost_inr)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
                <h3 className="text-sm font-bold text-slate-900 mb-3">Stage-Wise Usage</h3>
                <div className="space-y-2 text-xs">
                  {data.stage_usage.map((s) => (
                    <div key={s.stage_name} className="rounded-lg bg-slate-50 border border-slate-200 p-2">
                      <div className="flex justify-between font-semibold text-slate-800">
                        <span className="font-mono">{s.stage_name}</span>
                        <span>{formatINRValue(s.cost_inr)}</span>
                      </div>
                      <div className="text-[10.5px] text-slate-500 mt-0.5 font-mono">
                        {s.calls} call(s) &middot; {s.input_tokens}/{s.output_tokens} tok
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            </div>

            {/* Knowledge Base Sync (Google Doc URL or File Upload) */}
            <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Database className="w-4 h-4 text-indigo-600" />
                  <h3 className="text-sm font-bold text-slate-900">Sync Alumnx Knowledge Base</h3>
                </div>
                <div>
                  <input
                    ref={fileRef}
                    type="file"
                    accept=".txt,.md,text/plain,text/markdown"
                    className="hidden"
                    onChange={handleUploadKBFile}
                  />
                  <button
                    type="button"
                    disabled={syncingKb}
                    onClick={() => fileRef.current?.click()}
                    className="px-3 py-1.5 rounded-lg border border-indigo-600 text-indigo-600 hover:bg-indigo-50 text-xs font-semibold inline-flex items-center gap-1.5 disabled:opacity-60"
                  >
                    <Upload className="w-3.5 h-3.5" /> Upload .txt / .md File
                  </button>
                </div>
              </div>
              <form onSubmit={handleSyncKB} className="flex flex-wrap gap-2">
                <input
                  type="url"
                  required
                  value={docUrl}
                  onChange={(e) => setDocUrl(e.target.value)}
                  placeholder="Or paste public Google Doc URL: https://docs.google.com/document/d/.../edit"
                  className="flex-1 min-w-[260px] rounded-lg border border-slate-300 px-3 py-2 text-xs"
                />
                <button
                  type="submit"
                  disabled={syncingKb || !docUrl.trim()}
                  className="px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-semibold disabled:opacity-60"
                >
                  {syncingKb ? "Syncing..." : "Ingest KB"}
                </button>
              </form>
              <p className="text-[11px] text-slate-500">
                Replaces previous Knowledge Base chunks and automatically clears cached KB answers.
              </p>
              {kbStatus && <p className="text-xs font-medium text-indigo-700">{kbStatus}</p>}
            </div>
          </>
        )}
      </main>
    </div>
  );
}

"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { ArrowLeft, CheckCircle2, Database, Loader2 } from "lucide-react";
import AdminCharts from "@/components/AdminCharts";
import AuthModal from "@/components/AuthModal";
import { api, getStoredToken, setStoredToken } from "@/lib/api";
import { formatINRValue } from "@/lib/currency";
import type { AnalyticsResponse, FeedbackSource, UserInfo } from "@/lib/types";

export default function AdminPage() {
  const [user, setUser] = useState<UserInfo | null>(null);
  const [checking, setChecking] = useState(true);
  const [days, setDays] = useState(30);
  const [source, setSource] = useState<FeedbackSource | "">("");
  const [data, setData] = useState<AnalyticsResponse | null>(null);
  const [error, setError] = useState("");
  const [docUrl, setDocUrl] = useState("");
  const [kbStatus, setKbStatus] = useState("");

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
    if (!getStoredToken()) {
      setChecking(false);
      return;
    }
    api
      .me()
      .then((u) => setUser(u))
      .catch(() => setStoredToken(null))
      .finally(() => setChecking(false));
  }, []);

  useEffect(() => {
    if (user?.is_admin) {
      loadAnalytics();
    }
  }, [user, loadAnalytics]);

  const handleSyncKB = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!docUrl.trim()) return;
    setKbStatus("Syncing Knowledge Base...");
    try {
      const res = await api.ingestKB({ doc_url: docUrl.trim() });
      setKbStatus(`Synced ${res.chunks} Knowledge Base chunks successfully.`);
      setDocUrl("");
    } catch (err) {
      setKbStatus(err instanceof Error ? err.message : "KB sync failed.");
    }
  };

  if (checking) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-100 text-sm text-slate-600">
        <Loader2 className="w-4 h-4 animate-spin mr-2" /> Checking admin session...
      </div>
    );
  }

  if (!user) {
    return (
      <AuthModal
        title="Alumnx Admin Analytics"
        subtitle="Sign in with an administrator account to inspect usage, sentiment, and token costs."
        onAuthenticated={setUser}
      />
    );
  }

  if (!user.is_admin) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-100 p-4">
        <div className="max-w-md bg-white rounded-xl border border-slate-200 p-6 shadow-sm text-center">
          <h1 className="font-bold text-slate-900 text-lg">Admin Access Required</h1>
          <p className="text-sm text-slate-600 mt-2">
            You are signed in as <strong>{user.email}</strong>, which does not have admin privileges.
          </p>
          <div className="mt-4 flex justify-center gap-3">
            <Link href="/" className="px-4 py-2 rounded-lg bg-wa-teal text-white text-sm font-semibold">
              Back to Chat
            </Link>
            <button
              type="button"
              onClick={() => {
                setStoredToken(null);
                setUser(null);
              }}
              className="px-4 py-2 rounded-lg bg-slate-200 text-slate-800 text-sm font-semibold"
            >
              Sign Out
            </button>
          </div>
        </div>
      </div>
    );
  }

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

            {/* Admin KB Sync */}
            <form onSubmit={handleSyncKB} className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
              <div className="flex items-center gap-2 mb-2">
                <Database className="w-4 h-4 text-indigo-600" />
                <h3 className="text-sm font-bold text-slate-900">Sync Alumnx Knowledge Base Google Doc</h3>
              </div>
              <div className="flex flex-wrap gap-2">
                <input
                  type="url"
                  value={docUrl}
                  onChange={(e) => setDocUrl(e.target.value)}
                  placeholder="https://docs.google.com/document/d/.../edit"
                  className="flex-1 min-w-[260px] rounded-lg border border-slate-300 px-3 py-2 text-xs"
                />
                <button
                  type="submit"
                  className="px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-semibold"
                >
                  Ingest KB
                </button>
              </div>
              {kbStatus && <p className="text-xs text-slate-600 mt-2">{kbStatus}</p>}
            </form>
          </>
        )}
      </main>
    </div>
  );
}

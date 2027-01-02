"use client";

import React from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { AnalyticsResponse } from "@/lib/types";

const SENTIMENT_COLORS = {
  happy: "#10B981",
  neutral: "#F59E0B",
  not_happy: "#EF4444",
  unreplied: "#94A3B8",
};

export default function AdminCharts({ data }: { data: AnalyticsResponse }) {
  const pieData = [
    { name: "Happy", value: data.sentiment.distribution.happy, color: SENTIMENT_COLORS.happy },
    { name: "Neutral", value: data.sentiment.distribution.neutral, color: SENTIMENT_COLORS.neutral },
    { name: "Not happy", value: data.sentiment.distribution.not_happy, color: SENTIMENT_COLORS.not_happy },
    { name: "Unreplied", value: data.sentiment.distribution.unreplied || 0, color: SENTIMENT_COLORS.unreplied },
  ].filter((d) => d.value > 0);

  const human = data.sentiment.by_source.human_provided;
  const ai = data.sentiment.by_source.ai_evaluated;
  const unreplied = data.sentiment.by_source.unreplied;

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {/* Question Types */}
        <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
          <h3 className="text-sm font-bold text-slate-900 mb-3">Question Types</h3>
          {data.question_types.length === 0 ? (
            <p className="text-xs text-slate-500 py-10 text-center">No questions recorded yet.</p>
          ) : (
            <div className="h-56">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={data.question_types} layout="vertical" margin={{ left: 10, right: 18 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                  <XAxis type="number" tick={{ fontSize: 11 }} />
                  <YAxis type="category" dataKey="category" width={115} tick={{ fontSize: 10 }} />
                  <Tooltip cursor={false} />
                  <Bar dataKey="count" fill="#4F46E5" activeBar={{ fill: "#4338CA" }} radius={[0, 6, 6, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>

        {/* Sentiment Donut */}
        <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
          <h3 className="text-sm font-bold text-slate-900 mb-3">Sentiment Distribution</h3>
          {pieData.length === 0 ? (
            <p className="text-xs text-slate-500 py-10 text-center">No feedback recorded yet.</p>
          ) : (
            <div className="h-56">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={pieData}
                    dataKey="value"
                    nameKey="name"
                    innerRadius={48}
                    outerRadius={78}
                    paddingAngle={3}
                  >
                    {pieData.map((entry) => (
                      <Cell key={entry.name} fill={entry.color} />
                    ))}
                  </Pie>
                  <Tooltip />
                  <Legend wrapperStyle={{ fontSize: 12 }} />
                </PieChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>

        {/* Feedback Source Differentiation */}
        <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
          <h3 className="text-sm font-bold text-slate-900 mb-1">Feedback Source Split</h3>
          <p className="text-[11px] text-slate-500 mb-4">
            Explicit user clicks are kept strictly separate from inferred sentiment.
          </p>

          <div className="space-y-4">
            <div>
              <div className="flex justify-between text-xs font-semibold mb-1">
                <span className="text-emerald-700">Human Provided</span>
                <span>
                  {human.total} ({human.percentage}%)
                </span>
              </div>
              <div className="w-full h-3 rounded-full bg-slate-100 overflow-hidden">
                <div
                  className="h-full bg-emerald-600 rounded-full"
                  style={{ width: `${human.percentage}%` }}
                />
              </div>
              <div className="text-[10.5px] text-slate-500 mt-1">
                Happy: {human.counts.happy} &middot; Neutral: {human.counts.neutral} &middot; Not happy:{" "}
                {human.counts.not_happy}
              </div>
            </div>

            <div>
              <div className="flex justify-between text-xs font-semibold mb-1">
                <span className="text-amber-700">AI Evaluated</span>
                <span>
                  {ai.total} ({ai.percentage}%)
                </span>
              </div>
              <div className="w-full h-3 rounded-full bg-slate-100 overflow-hidden">
                <div
                  className="h-full bg-amber-500 rounded-full"
                  style={{ width: `${ai.percentage}%` }}
                />
              </div>
              <div className="text-[10.5px] text-slate-500 mt-1">
                Happy: {ai.counts.happy} &middot; Neutral: {ai.counts.neutral} &middot; Not happy:{" "}
                {ai.counts.not_happy}
              </div>
            </div>

            {unreplied && (
              <div>
                <div className="flex justify-between text-xs font-semibold mb-1">
                  <span className="text-slate-600">Unreplied / Pending</span>
                  <span>
                    {unreplied.total} ({unreplied.percentage}%)
                  </span>
                </div>
                <div className="w-full h-3 rounded-full bg-slate-100 overflow-hidden">
                  <div
                    className="h-full bg-slate-400 rounded-full"
                    style={{ width: `${unreplied.percentage}%` }}
                  />
                </div>
                <div className="text-[10.5px] text-slate-500 mt-1">
                  No human click or AI sentiment yet
                </div>
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Daily Token & Cost Trend */}
      <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
        <h3 className="text-sm font-bold text-slate-900 mb-3">Token Usage &amp; Estimated Cost Trend</h3>
        {data.daily_trend.length === 0 ? (
          <p className="text-xs text-slate-500 py-8 text-center">No model calls logged in this window.</p>
        ) : (
          <div className="h-60">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={data.daily_trend}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                <XAxis dataKey="date" tick={{ fontSize: 11 }} />
                <YAxis yAxisId="left" tick={{ fontSize: 11 }} />
                <YAxis yAxisId="right" orientation="right" tick={{ fontSize: 11 }} tickFormatter={(v) => `₹${v}`} />
                <Tooltip formatter={(value, name) => (name === "Cost (INR)" ? `₹${Number(value).toFixed(4)}` : Number(value).toLocaleString())} />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                <Line
                  yAxisId="left"
                  type="monotone"
                  dataKey="total_tokens"
                  name="Total Tokens"
                  stroke="#4F46E5"
                  strokeWidth={2}
                />
                <Line
                  yAxisId="right"
                  type="monotone"
                  dataKey="cost_inr"
                  name="Cost (INR)"
                  stroke="#D97706"
                  strokeWidth={2}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        )}
      </div>
    </div>
  );
}

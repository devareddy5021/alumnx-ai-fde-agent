"use client";

import React, { useState } from "react";
import Link from "next/link";
import { BarChart3 } from "lucide-react";
import { api, setStoredToken } from "@/lib/api";
import type { UserInfo } from "@/lib/types";

interface AuthModalProps {
  onAuthenticated: (user: UserInfo) => void;
  title?: string;
  subtitle?: string;
  dashboardHref?: string;
}

export default function AuthModal({
  onAuthenticated,
  title = "Alumnx AI Labs Assistant",
  subtitle = "Sign in to keep your chat history, resume matches, and cost breakdowns across sessions.",
  dashboardHref,
}: AuthModalProps) {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const resp =
        mode === "login"
          ? await api.login(email, password)
          : await api.register(email, password, fullName || "Learner");
      setStoredToken(resp.access_token);
      onAuthenticated(resp.user);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center wa-wallpaper p-4">
      <div className="w-full max-w-md bg-white rounded-2xl shadow-xl border border-slate-200 overflow-hidden">
        <div className="bg-wa-header text-white px-6 py-5">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-full bg-white text-wa-header flex items-center justify-center font-bold text-lg">
              A
            </div>
            <div>
              <h1 className="font-bold text-lg leading-tight">{title}</h1>
              <p className="text-xs text-emerald-100 mt-0.5">Knowledge Base &middot; Resume Jobs &middot; Analytics</p>
            </div>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="p-6 space-y-4">
          <p className="text-sm text-slate-600">{subtitle}</p>

          <div className="grid grid-cols-2 rounded-lg bg-slate-100 p-1 text-sm font-medium">
            <button
              type="button"
              onClick={() => {
                setMode("login");
                setError("");
              }}
              className={`py-1.5 rounded-md transition ${
                mode === "login" ? "bg-white shadow text-wa-header" : "text-slate-600"
              }`}
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={() => {
                setMode("register");
                setError("");
              }}
              className={`py-1.5 rounded-md transition ${
                mode === "register" ? "bg-white shadow text-wa-header" : "text-slate-600"
              }`}
            >
              Create Account
            </button>
          </div>

          {mode === "register" && (
            <div>
              <label className="block text-xs font-semibold text-slate-600 mb-1">Full Name</label>
              <input
                type="text"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="Your name"
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-wa-teal"
              />
            </div>
          )}

          <div>
            <label className="block text-xs font-semibold text-slate-600 mb-1">Email</label>
            <input
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@example.com"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-wa-teal"
            />
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-600 mb-1">Password</label>
            <input
              type="password"
              required
              minLength={6}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Minimum 6 characters"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-wa-teal"
            />
          </div>

          {error && (
            <div className="rounded-lg bg-red-50 border border-red-200 px-3 py-2 text-xs text-red-700">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={loading}
            className="w-full bg-wa-teal hover:bg-wa-header text-white font-semibold py-2.5 rounded-lg text-sm transition disabled:opacity-60"
          >
            {loading ? "Please wait..." : mode === "login" ? "Sign In" : "Create Account"}
          </button>

          {dashboardHref && (
            <div className="pt-3 border-t border-slate-200">
              <Link
                href={dashboardHref}
                className="w-full bg-indigo-600 hover:bg-indigo-700 text-white font-semibold py-2.5 rounded-lg text-sm flex items-center justify-center gap-2 transition"
              >
                <BarChart3 className="w-4 h-4" />
                Switch to Admin Dashboard
              </Link>
            </div>
          )}
        </form>
      </div>
    </div>
  );
}

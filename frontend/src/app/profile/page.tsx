"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { ArrowLeft, Briefcase, FileText, Loader2, ShieldCheck, Trash2 } from "lucide-react";
import AuthModal from "@/components/AuthModal";
import { api, getStoredToken, setStoredToken } from "@/lib/api";
import type { ProfileResponse } from "@/lib/types";

function formatDate(iso?: string | null): string {
  if (!iso) return "";
  try {
    const hasTz = /[zZ]|[+\-]\d{2}:?\d{2}$/.test(iso);
    return new Date(hasTz ? iso : `${iso}Z`).toLocaleString([], {
      dateStyle: "medium",
      timeStyle: "short",
    });
  } catch {
    return "";
  }
}

export default function ProfilePage() {
  const [profile, setProfile] = useState<ProfileResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [needsAuth, setNeedsAuth] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setError("");
    setLoading(true);
    try {
      const data = await api.getProfile();
      setProfile(data);
      setNeedsAuth(false);
    } catch (err) {
      setStoredToken(null);
      setNeedsAuth(true);
      setError(err instanceof Error ? err.message : "");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!getStoredToken()) {
      setNeedsAuth(true);
      setLoading(false);
      return;
    }
    load();
  }, [load]);

  const handleDeleteOne = async (id: string) => {
    try {
      await api.deleteResumeProfile(id);
      setProfile((prev) =>
        prev
          ? { ...prev, resume_profiles: prev.resume_profiles.filter((p) => p.id !== id) }
          : prev
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not delete resume profile.");
    }
  };

  const handleDeleteAll = async () => {
    try {
      await api.deleteAllResumeProfiles();
      setProfile((prev) => (prev ? { ...prev, resume_profiles: [] } : prev));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not clear resume profiles.");
    }
  };

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-100 text-sm text-slate-600">
        <Loader2 className="w-4 h-4 animate-spin mr-2" /> Loading profile...
      </div>
    );
  }

  if (needsAuth || !profile) {
    return (
      <AuthModal
        title="Your Profile"
        subtitle="Sign in to view or delete your account info and extracted resume profiles."
        onAuthenticated={() => {
          void load();
        }}
      />
    );
  }

  return (
    <div className="min-h-screen bg-slate-100">
      <header className="bg-wa-header text-white px-6 py-4 shadow">
        <div className="max-w-4xl mx-auto flex items-center justify-between">
          <div>
            <Link
              href="/"
              className="text-emerald-100 hover:text-white text-xs inline-flex items-center gap-1"
            >
              <ArrowLeft className="w-3.5 h-3.5" /> Back to Chat
            </Link>
            <h1 className="text-xl font-bold mt-0.5">Profile &amp; Saved Resumes</h1>
          </div>
          <div className="w-10 h-10 rounded-full bg-white text-wa-header font-bold text-lg flex items-center justify-center">
            {profile.user.full_name.slice(0, 1).toUpperCase()}
          </div>
        </div>
      </header>

      <main className="max-w-4xl mx-auto p-6 space-y-5">
        {error && (
          <div className="rounded-lg bg-red-50 border border-red-200 px-4 py-2 text-xs text-red-700">
            {error}
          </div>
        )}

        {/* Account Card */}
        <section className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
          <h2 className="text-sm font-bold text-slate-900 mb-3">Account Details</h2>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 text-sm">
            <div>
              <div className="text-[11px] font-semibold uppercase text-slate-500">Full Name</div>
              <div className="font-semibold text-slate-900 mt-0.5">{profile.user.full_name}</div>
            </div>
            <div>
              <div className="text-[11px] font-semibold uppercase text-slate-500">Email</div>
              <div className="font-semibold text-slate-900 mt-0.5 break-all">{profile.user.email}</div>
            </div>
            <div>
              <div className="text-[11px] font-semibold uppercase text-slate-500">Chats Saved</div>
              <div className="font-semibold text-slate-900 mt-0.5">
                {profile.conversation_count}{" "}
                <span className="ml-1 text-[10px] font-bold px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800">
                  {profile.user.is_admin ? "Admin" : "Learner"}
                </span>
              </div>
            </div>
          </div>
        </section>

        {/* Privacy Notice */}
        <div className="rounded-xl bg-emerald-50 border border-emerald-200 px-4 py-3 text-xs text-emerald-900 flex items-start gap-2.5">
          <ShieldCheck className="w-4 h-4 text-emerald-700 mt-0.5 shrink-0" />
          <div>
            <strong>Privacy Guarantee:</strong> Raw PDF / Word resume files are parsed strictly in memory and{" "}
            <strong>never stored</strong>. Personal contact details (email, phone, social links) are redacted before
            searching Alumnx Jobs. Only the extracted career summary below is saved, and you can delete it anytime.
          </div>
        </div>

        {/* Saved Resume Profiles */}
        <section className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-sm font-bold text-slate-900">
              Saved Resume Profiles ({profile.resume_profiles.length})
            </h2>
            {profile.resume_profiles.length > 0 && (
              <button
                type="button"
                onClick={handleDeleteAll}
                className="text-xs font-semibold text-red-600 hover:text-red-800 inline-flex items-center gap-1"
              >
                <Trash2 className="w-3.5 h-3.5" /> Delete All
              </button>
            )}
          </div>

          {profile.resume_profiles.length === 0 ? (
            <div className="text-center py-8 text-xs text-slate-500">
              No resume profiles saved yet. Upload a PDF or Word (.docx) resume in{" "}
              <Link href="/" className="text-wa-teal font-semibold underline">
                Chat
              </Link>{" "}
              to extract your skills and discover matching jobs.
            </div>
          ) : (
            <div className="space-y-4">
              {profile.resume_profiles.map((rp) => (
                <div
                  key={rp.id}
                  className="rounded-xl border border-slate-200 bg-slate-50 p-4 space-y-2.5"
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-center gap-2 min-w-0">
                      <FileText className="w-4 h-4 text-wa-teal shrink-0" />
                      <div className="min-w-0">
                        <div className="text-sm font-bold text-slate-900 truncate">{rp.filename}</div>
                        <div className="text-[11px] text-slate-500">
                          {formatDate(rp.created_at)}
                          {rp.years_experience != null ? ` · ${rp.years_experience} yrs exp` : ""}
                          {rp.preferred_location ? ` · ${rp.preferred_location}` : ""}
                          {rp.education ? ` · ${rp.education}` : ""}
                        </div>
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => handleDeleteOne(rp.id)}
                      className="p-1.5 rounded-lg text-slate-400 hover:text-red-600 hover:bg-red-50 transition"
                      title="Delete this resume profile"
                    >
                      <Trash2 className="w-4 h-4" />
                    </button>
                  </div>

                  {rp.summary && <p className="text-xs text-slate-700 leading-relaxed">{rp.summary}</p>}

                  {rp.target_roles.length > 0 && (
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="text-[10.5px] font-semibold text-slate-500 inline-flex items-center gap-1">
                        <Briefcase className="w-3 h-3" /> Target roles:
                      </span>
                      {rp.target_roles.map((role) => (
                        <span
                          key={role}
                          className="text-[11px] font-medium px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-700 border border-indigo-200"
                        >
                          {role}
                        </span>
                      ))}
                    </div>
                  )}

                  {rp.extracted_skills.length > 0 && (
                    <div className="flex flex-wrap gap-1.5">
                      {rp.extracted_skills.map((skill) => (
                        <span
                          key={skill}
                          className="text-[10.5px] px-2 py-0.5 rounded bg-emerald-50 text-emerald-800 border border-emerald-200"
                        >
                          {skill}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </section>
      </main>
    </div>
  );
}

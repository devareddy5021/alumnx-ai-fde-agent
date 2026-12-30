"use client";

import React from "react";
import { Briefcase, ExternalLink } from "lucide-react";
import type { JobMatch } from "@/lib/types";

export default function JobCards({ jobs }: { jobs: JobMatch[] }) {
  if (!jobs.length) return null;

  return (
    <div className="mt-2.5 space-y-2">
      {jobs.map((job, idx) => (
        <div
          key={`${job.url || job.title}-${idx}`}
          className="rounded-lg border border-slate-200 bg-slate-50 p-2.5 hover:border-wa-teal/50 transition"
        >
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div className="flex items-start gap-2 min-w-0 flex-1">
              <div className="mt-0.5 p-1.5 rounded-md bg-emerald-100 text-wa-header shrink-0">
                <Briefcase className="w-3.5 h-3.5" />
              </div>
              <div className="min-w-0">
                <div className="font-semibold text-xs text-slate-900 break-words">{job.title}</div>
                <div className="text-[11px] text-slate-600 break-words">
                  {job.company} &middot; {job.location}
                </div>
              </div>
            </div>

            <div className="flex items-center gap-2 shrink-0">
              <span className="text-[10px] font-bold px-1.5 py-0.5 rounded-full bg-emerald-100 text-emerald-800">
                {job.match_score}% fit
              </span>
              {job.url && (
                <a
                  href={job.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 text-[11px] font-semibold text-blue-600 hover:text-blue-800"
                >
                  View Job <ExternalLink className="w-3 h-3" />
                </a>
              )}
            </div>
          </div>

          <p className="text-[11px] text-slate-700 mt-1.5">{job.reason}</p>

          {(job.matched_skills.length > 0 || job.missing_skills.length > 0) && (
            <div className="mt-1.5 flex flex-wrap gap-1">
              {job.matched_skills.slice(0, 4).map((s) => (
                <span
                  key={`m-${s}`}
                  className="text-[10px] px-1.5 py-0.5 rounded bg-emerald-50 text-emerald-700 border border-emerald-200"
                >
                  {s}
                </span>
              ))}
              {job.missing_skills.slice(0, 2).map((s) => (
                <span
                  key={`g-${s}`}
                  className="text-[10px] px-1.5 py-0.5 rounded bg-amber-50 text-amber-800 border border-amber-200"
                >
                  Gap: {s}
                </span>
              ))}
            </div>
          )}
        </div>
      ))}
    </div>
  );
}

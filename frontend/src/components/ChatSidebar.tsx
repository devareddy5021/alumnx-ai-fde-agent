"use client";

import React from "react";
import Link from "next/link";
import { BarChart3, LogOut, MessageSquarePlus, Trash2, UserCircle2, X } from "lucide-react";
import type { ConversationSummary, UserInfo } from "@/lib/types";
import { formatINR } from "@/lib/currency";

interface ChatSidebarProps {
  user: UserInfo;
  conversations: ConversationSummary[];
  activeId: string | null;
  mobileOpen?: boolean;
  onCloseMobile?: () => void;
  onSelect: (id: string) => void;
  onNew: () => void;
  onDelete: (id: string) => void;
  onLogout: () => void;
}

export default function ChatSidebar({
  user,
  conversations,
  activeId,
  mobileOpen = false,
  onCloseMobile,
  onSelect,
  onNew,
  onDelete,
  onLogout,
}: ChatSidebarProps) {
  return (
    <>
      {mobileOpen && (
        <div
          className="fixed inset-0 bg-black/40 z-30 md:hidden"
          onClick={onCloseMobile}
          aria-hidden="true"
        />
      )}
      <aside
        className={`fixed inset-y-0 left-0 z-40 w-[82vw] max-w-72 md:static md:w-72 bg-white border-r border-slate-200 flex flex-col shrink-0 transform transition-transform duration-200 ease-out ${
          mobileOpen ? "translate-x-0 shadow-2xl" : "-translate-x-full md:translate-x-0"
        }`}
      >
      <div className="h-14 bg-wa-panel px-3 flex items-center justify-between border-b border-slate-200">
        <Link
          href="/profile"
          title="View Profile & Saved Resumes"
          onClick={onCloseMobile}
          className="flex items-center gap-2.5 min-w-0 rounded-lg px-1.5 py-1 -ml-1.5 hover:bg-slate-200/70 transition"
        >
          <div className="w-8 h-8 rounded-full bg-wa-teal text-white font-bold text-sm flex items-center justify-center shrink-0">
            {user.full_name.slice(0, 1).toUpperCase()}
          </div>
          <div className="min-w-0">
            <div className="text-xs font-semibold text-slate-900 truncate">{user.full_name}</div>
            <div className="text-[10px] text-slate-500 truncate">{user.email}</div>
          </div>
        </Link>
        <div className="flex items-center gap-0.5 shrink-0">
          <Link
            href="/profile"
            title="Profile & Saved Resumes"
            onClick={onCloseMobile}
            className="p-1.5 rounded-full text-slate-600 hover:bg-slate-200"
          >
            <UserCircle2 className="w-4 h-4" />
          </Link>
          <button
            type="button"
            onClick={() => {
              onNew();
              onCloseMobile?.();
            }}
            title="New conversation"
            className="p-1.5 rounded-full text-slate-600 hover:bg-slate-200"
          >
            <MessageSquarePlus className="w-4 h-4" />
          </button>
          <button
            type="button"
            onClick={onLogout}
            title="Sign out"
            className="p-1.5 rounded-full text-slate-600 hover:bg-slate-200"
          >
            <LogOut className="w-4 h-4" />
          </button>
          {onCloseMobile && (
            <button
              type="button"
              onClick={onCloseMobile}
              title="Close menu"
              className="p-1.5 rounded-full text-slate-600 hover:bg-slate-200 md:hidden"
            >
              <X className="w-4 h-4" />
            </button>
          )}
        </div>
      </div>

      <div className="p-2 border-b border-slate-100">
        <button
          type="button"
          onClick={() => {
            onNew();
            onCloseMobile?.();
          }}
          className="w-full py-2 px-3 rounded-lg bg-wa-teal hover:bg-wa-header text-white text-xs font-semibold flex items-center justify-center gap-1.5 transition"
        >
          <MessageSquarePlus className="w-3.5 h-3.5" /> New Chat
        </button>
      </div>

      <div className="flex-1 overflow-y-auto divide-y divide-slate-100">
        {conversations.length === 0 ? (
          <div className="p-4 text-xs text-slate-500 text-center">
            No conversations yet. Start a new chat or upload your resume!
          </div>
        ) : (
          conversations.map((c) => {
            const isActive = c.id === activeId;
            return (
              <div
                key={c.id}
                onClick={() => {
                  onSelect(c.id);
                  onCloseMobile?.();
                }}
                className={`group px-3 py-2.5 cursor-pointer flex items-start justify-between gap-2 transition ${
                  isActive ? "bg-emerald-50 border-l-4 border-wa-teal" : "hover:bg-slate-50"
                }`}
              >
                <div className="min-w-0">
                  <div className="text-xs font-semibold text-slate-800 truncate">{c.title}</div>
                  <div className="text-[10px] text-slate-500 mt-0.5 font-mono">
                    {c.total_tokens.toLocaleString()} tok &middot; {formatINR(c.total_cost_usd)}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    onDelete(c.id);
                  }}
                  title="Delete chat & resume summary"
                  className="md:opacity-0 md:group-hover:opacity-100 p-1 rounded text-slate-400 hover:text-red-600 transition"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            );
          })
        )}
      </div>

      {user.is_admin && (
        <div className="p-2.5 border-t border-slate-200 bg-slate-50">
          <Link
            href="/admin"
            onClick={onCloseMobile}
            className="w-full py-2 px-3 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-semibold flex items-center justify-center gap-1.5 transition"
          >
            <BarChart3 className="w-3.5 h-3.5" /> Admin Analytics Dashboard
          </Link>
        </div>
      )}
    </aside>
    </>
  );
}

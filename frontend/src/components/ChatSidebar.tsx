"use client";

import React, { useState } from "react";
import Link from "next/link";
import { BarChart3, MessageSquarePlus, Trash2, UserCircle2, UserPlus, X } from "lucide-react";
import type { ConversationSummary, UserInfo } from "@/lib/types";
import { formatINR } from "@/lib/currency";

interface ChatSidebarProps {
  user: UserInfo;
  users: UserInfo[];
  conversations: ConversationSummary[];
  activeId: string | null;
  mobileOpen?: boolean;
  onCloseMobile?: () => void;
  onSelect: (id: string) => void;
  onNew: () => void;
  onDelete: (id: string) => void;
  onSwitchUser: (userId: string) => void;
  onAddUser: (fullName: string, email?: string) => Promise<void>;
  onDeleteUser: (userId: string) => Promise<void>;
}

export default function ChatSidebar({
  user,
  users,
  conversations,
  activeId,
  mobileOpen = false,
  onCloseMobile,
  onSelect,
  onNew,
  onDelete,
  onSwitchUser,
  onAddUser,
  onDeleteUser,
}: ChatSidebarProps) {
  const [showAddUser, setShowAddUser] = useState(false);
  const [newName, setNewName] = useState("");
  const [newEmail, setNewEmail] = useState("");
  const [addError, setAddError] = useState("");
  const [adding, setAdding] = useState(false);

  const handleCreateUser = async (e: React.FormEvent) => {
    e.preventDefault();
    const name = newName.trim();
    if (!name) {
      setAddError("Please enter a name.");
      return;
    }
    setAddError("");
    setAdding(true);
    try {
      await onAddUser(name, newEmail.trim() || undefined);
      setNewName("");
      setNewEmail("");
      setShowAddUser(false);
      onCloseMobile?.();
    } catch (err) {
      setAddError(err instanceof Error ? err.message : "Could not add user.");
    } finally {
      setAdding(false);
    }
  };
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

      <div className="p-2 space-y-2 border-b border-slate-100 bg-slate-50/70">
        <div className="flex items-center gap-1.5">
          <select
            aria-label="Switch user"
            value={user.id}
            onChange={(e) => {
              onSwitchUser(e.target.value);
              onCloseMobile?.();
            }}
            className="flex-1 min-w-0 rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-xs text-slate-800 focus:outline-none focus:ring-2 focus:ring-wa-teal"
          >
            {users.length === 0 ? (
              <option value={user.id}>{user.full_name}</option>
            ) : (
              users.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.full_name}
                </option>
              ))
            )}
          </select>
          <button
            type="button"
            onClick={() => {
              setShowAddUser((prev) => !prev);
              setAddError("");
            }}
            title="Add new user"
            className="px-2.5 py-1.5 rounded-lg border border-wa-teal text-wa-teal hover:bg-emerald-50 text-xs font-semibold flex items-center gap-1 shrink-0 transition"
          >
            <UserPlus className="w-3.5 h-3.5" /> Add
          </button>
          {user.email !== "guest@alumnx.local" && (
            <button
              type="button"
              onClick={() => {
                void onDeleteUser(user.id);
                onCloseMobile?.();
              }}
              title={`Delete user ${user.full_name}`}
              className="p-1.5 rounded-lg border border-red-200 text-red-600 hover:bg-red-50 shrink-0 transition"
            >
              <Trash2 className="w-3.5 h-3.5" />
            </button>
          )}
        </div>

        {showAddUser && (
          <form
            onSubmit={handleCreateUser}
            className="rounded-lg border border-slate-200 bg-white p-2.5 space-y-2 shadow-sm"
          >
            <input
              type="text"
              required
              autoFocus
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              placeholder="User name (e.g. Priya)"
              className="w-full rounded-md border border-slate-300 px-2.5 py-1.5 text-xs focus:outline-none focus:ring-2 focus:ring-wa-teal"
            />
            <input
              type="email"
              value={newEmail}
              onChange={(e) => setNewEmail(e.target.value)}
              placeholder="Email (optional)"
              className="w-full rounded-md border border-slate-300 px-2.5 py-1.5 text-xs focus:outline-none focus:ring-2 focus:ring-wa-teal"
            />
            {addError && <p className="text-[11px] text-red-600">{addError}</p>}
            <div className="flex gap-1.5">
              <button
                type="submit"
                disabled={adding}
                className="flex-1 py-1.5 rounded-md bg-wa-teal hover:bg-wa-header text-white text-xs font-semibold disabled:opacity-60"
              >
                {adding ? "Adding..." : "Create"}
              </button>
              <button
                type="button"
                onClick={() => {
                  setShowAddUser(false);
                  setAddError("");
                }}
                className="px-2.5 py-1.5 rounded-md bg-slate-200 hover:bg-slate-300 text-slate-700 text-xs font-semibold"
              >
                Cancel
              </button>
            </div>
          </form>
        )}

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

      <div className="p-2.5 border-t border-slate-200 bg-slate-50">
        <Link
          href="/admin"
          onClick={onCloseMobile}
          className="w-full py-2 px-3 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-semibold flex items-center justify-center gap-1.5 transition"
        >
          <BarChart3 className="w-3.5 h-3.5" /> Analytics Dashboard
        </Link>
      </div>
    </aside>
    </>
  );
}

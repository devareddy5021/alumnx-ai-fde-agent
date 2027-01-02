"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { Loader2, Menu, Paperclip, Send } from "lucide-react";
import ChatSidebar from "@/components/ChatSidebar";
import MessageBubble from "@/components/MessageBubble";
import { api, setActiveUserId, setStoredToken } from "@/lib/api";
import { formatINR } from "@/lib/currency";
import type { ChatMessage, ConversationSummary, Sentiment, UserInfo } from "@/lib/types";

export default function HomePage() {
  const [user, setUser] = useState<UserInfo | null>(null);
  const [users, setUsers] = useState<UserInfo[]>([]);
  const [checkingAuth, setCheckingAuth] = useState(true);
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [totals, setTotals] = useState({ input_tokens: 0, output_tokens: 0, total_tokens: 0, cost_usd: 0 });
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const endRef = useRef<HTMLDivElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const skipLoadIdRef = useRef<string | null>(null);

  const loadConversations = useCallback(async (selectFirst = false) => {
    const list = await api.listConversations();
    setConversations(list);
    if (selectFirst && list.length > 0) {
      setActiveId(list[0].id);
    }
  }, []);

  const loadDetail = useCallback(async (id: string) => {
    const detail = await api.getConversation(id);
    setMessages(detail.messages);
    setTotals(detail.totals);
  }, []);

  useEffect(() => {
    Promise.all([api.me(), api.listUsers()])
      .then(([u, allUsers]) => {
        setUser(u);
        setUsers(allUsers);
        setActiveUserId(u.id);
        return loadConversations(true);
      })
      .catch((err) => {
        setStoredToken(null);
        setError(err instanceof Error ? err.message : "Could not load assistant.");
      })
      .finally(() => setCheckingAuth(false));
  }, [loadConversations]);

  useEffect(() => {
    if (activeId && user) {
      if (skipLoadIdRef.current === activeId) {
        skipLoadIdRef.current = null;
        return;
      }
      loadDetail(activeId).catch((err) => setError(err.message));
    } else {
      setMessages([]);
      setTotals({ input_tokens: 0, output_tokens: 0, total_tokens: 0, cost_usd: 0 });
    }
  }, [activeId, user, loadDetail]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, sending]);

  const handleSwitchUser = async (userId: string) => {
    setError("");
    setStoredToken(null);
    setActiveUserId(userId);
    setActiveId(null);
    setMessages([]);
    setTotals({ input_tokens: 0, output_tokens: 0, total_tokens: 0, cost_usd: 0 });
    try {
      const [u, list] = await Promise.all([api.me(), api.listConversations()]);
      setUser(u);
      setConversations(list);
      setActiveId(list.length > 0 ? list[0].id : null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not switch user.");
    }
  };

  const handleAddUser = async (fullName: string, email?: string) => {
    setError("");
    const created = await api.createUser(fullName, email);
    setStoredToken(null);
    setActiveUserId(created.id);
    setUser(created);
    setUsers((prev) => [created, ...prev.filter((u) => u.id !== created.id)]);
    setConversations([]);
    setActiveId(null);
    setMessages([]);
    setTotals({ input_tokens: 0, output_tokens: 0, total_tokens: 0, cost_usd: 0 });
  };

  const handleDeleteUser = async (userId: string) => {
    setError("");
    try {
      await api.deleteUser(userId);
      setStoredToken(null);
      setActiveUserId(null);
      setActiveId(null);
      setMessages([]);
      setTotals({ input_tokens: 0, output_tokens: 0, total_tokens: 0, cost_usd: 0 });
      const [guest, allUsers, list] = await Promise.all([
        api.me(),
        api.listUsers(),
        api.listConversations(),
      ]);
      setUser(guest);
      setUsers(allUsers);
      setActiveUserId(guest.id);
      setConversations(list);
      setActiveId(list.length > 0 ? list[0].id : null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not delete user.");
    }
  };

  const handleNewChat = async () => {
    setError("");
    const conv = await api.createConversation();
    setConversations((prev) => [conv, ...prev]);
    setActiveId(conv.id);
    setMessages([]);
    return conv.id;
  };

  const handleDeleteChat = async (id: string) => {
    await api.deleteConversation(id);
    setConversations((prev) => prev.filter((c) => c.id !== id));
    if (activeId === id) {
      setActiveId(null);
    }
  };

  const ensureActiveConv = async (): Promise<string> => {
    if (activeId) return activeId;
    const conv = await api.createConversation();
    skipLoadIdRef.current = conv.id;
    setConversations((prev) => [conv, ...prev]);
    setActiveId(conv.id);
    return conv.id;
  };

  const handleSend = async (e: React.FormEvent) => {
    e.preventDefault();
    const text = input.trim();
    if (!text || sending) return;
    setInput("");
    setError("");

    const tempId = `temp-user-${Date.now()}`;
    const optimisticUser: ChatMessage = {
      id: tempId,
      conversation_id: activeId || "pending",
      role: "user",
      content: text,
      created_at: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, optimisticUser]);
    setSending(true);

    try {
      const convId = await ensureActiveConv();
      const resp = await api.sendMessage(convId, text);
      setMessages((prev) => [
        ...prev.filter((m) => m.id !== tempId),
        resp.user_message,
        resp.assistant_message,
      ]);
      // Hide "Thinking..." immediately once the answer renders; refresh totals in background
      setSending(false);
      void loadConversations(false);
      void loadDetail(convId);
    } catch (err) {
      setMessages((prev) => prev.filter((m) => m.id !== tempId));
      setInput(text);
      setError(err instanceof Error ? err.message : "Failed to send message.");
      setSending(false);
    }
  };

  const handleResumeChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    const ext = file.name.toLowerCase();
    if (!ext.endsWith(".pdf") && !ext.endsWith(".docx")) {
      setError("Please upload a PDF (.pdf) or Word (.docx) resume.");
      return;
    }
    if (file.size > 5 * 1024 * 1024) {
      setError("Resume exceeds the 5 MB limit.");
      return;
    }
    const note = input.trim();
    setInput("");
    setError("");

    const tempId = `temp-resume-${Date.now()}`;
    const optimisticResume: ChatMessage = {
      id: tempId,
      conversation_id: activeId || "pending",
      role: "user",
      content: note || `Uploaded resume: ${file.name}`,
      metadata: { resume_attachment: { filename: file.name } },
      created_at: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, optimisticResume]);
    setSending(true);

    try {
      const convId = await ensureActiveConv();
      const resp = await api.uploadResume(convId, file, note);
      setMessages((prev) => [
        ...prev.filter((m) => m.id !== tempId),
        resp.user_message,
        resp.assistant_message,
      ]);
      setSending(false);
      void loadConversations(false);
      void loadDetail(convId);
    } catch (err) {
      setMessages((prev) => prev.filter((m) => m.id !== tempId));
      setError(err instanceof Error ? err.message : "Resume upload failed.");
      setSending(false);
    }
  };

  const handleFeedback = async (messageId: string, sentiment: Sentiment | null) => {
    try {
      if (sentiment === null) {
        await api.clearFeedback(messageId);
      } else {
        await api.submitFeedback(messageId, sentiment);
      }
      setMessages((prev) =>
        prev.map((m) => (m.id === messageId ? { ...m, human_feedback: sentiment } : m))
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update feedback.");
    }
  };

  if (checkingAuth || !user) {
    return (
      <div className="h-screen flex items-center justify-center bg-slate-100 text-slate-600 text-sm">
        <Loader2 className="w-4 h-4 animate-spin mr-2" /> Loading Alumnx Assistant...
      </div>
    );
  }

  return (
    <div className="h-[100dvh] flex overflow-hidden bg-slate-200">
      <ChatSidebar
        user={user}
        users={users}
        conversations={conversations}
        activeId={activeId}
        mobileOpen={mobileMenuOpen}
        onCloseMobile={() => setMobileMenuOpen(false)}
        onSelect={setActiveId}
        onNew={handleNewChat}
        onDelete={handleDeleteChat}
        onSwitchUser={handleSwitchUser}
        onAddUser={handleAddUser}
        onDeleteUser={handleDeleteUser}
      />

      <main className="flex-1 flex flex-col min-w-0">
        {/* WhatsApp-style header */}
        <header className="h-14 bg-wa-header text-white px-2.5 sm:px-4 flex items-center justify-between gap-2 shadow-sm shrink-0">
          <div className="flex items-center gap-2 sm:gap-3 min-w-0">
            <button
              type="button"
              onClick={() => setMobileMenuOpen(true)}
              aria-label="Open chats menu"
              className="p-1.5 -ml-0.5 rounded-full hover:bg-white/15 md:hidden shrink-0"
            >
              <Menu className="w-5 h-5" />
            </button>
            <div className="w-8 h-8 sm:w-9 sm:h-9 rounded-full bg-white text-wa-header font-bold text-sm sm:text-base flex items-center justify-center shrink-0">
              A
            </div>
            <div className="min-w-0">
              <div className="font-semibold text-[13px] sm:text-sm truncate">Alumnx AI Assistant</div>
              <div className="text-[10.5px] sm:text-[11px] text-emerald-100 truncate">
                online<span className="hidden sm:inline"> &middot; Knowledge Base &amp; Jobs MCP</span>
              </div>
            </div>
          </div>

          <div className="flex items-center gap-1.5 sm:gap-2 text-[10px] sm:text-[11px] bg-black/20 px-2 sm:px-3 py-1 rounded-full font-mono shrink-0">
            <span>{totals.total_tokens.toLocaleString()} tok</span>
            <span className="opacity-60">|</span>
            <span>{formatINR(totals.cost_usd)}</span>
          </div>
        </header>

        {/* Message feed */}
        <section className="flex-1 overflow-y-auto overflow-x-hidden wa-wallpaper px-2.5 sm:px-8 py-3 sm:py-4 space-y-3">
          {messages.length === 0 && (
            <div className="max-w-lg mx-auto mt-10 bg-white/95 rounded-xl border border-slate-200 p-5 shadow-sm text-center">
              <h2 className="font-bold text-slate-900 text-base">Welcome to Alumnx AI Labs Assistant</h2>
              <p className="text-xs text-slate-600 mt-1.5 leading-relaxed">
                Ask about Alumnx programs, cohorts, and founders from the verified Knowledge Base — or
                attach your PDF / Word resume below to discover ranked matching jobs on the Alumnx Jobs portal.
              </p>
              <div className="mt-4 flex flex-wrap justify-center gap-2">
                {[
                  "What programs does Alumnx AI Labs offer?",
                  "Find AI Engineer jobs",
                  "Who founded Alumnx AI Labs?",
                ].map((q) => (
                  <button
                    key={q}
                    type="button"
                    onClick={() => setInput(q)}
                    className="text-xs px-3 py-1.5 rounded-full bg-emerald-50 hover:bg-emerald-100 text-wa-header border border-emerald-200 transition"
                  >
                    {q}
                  </button>
                ))}
              </div>
            </div>
          )}

          {messages.map((m) => (
            <MessageBubble key={m.id} message={m} onFeedback={handleFeedback} />
          ))}

          {sending && (
            <div className="flex justify-start">
              <div className="rounded-2xl rounded-tl-sm bg-white px-4 py-2.5 shadow-sm border border-slate-200 text-xs text-slate-500 flex items-center gap-2">
                <Loader2 className="w-3.5 h-3.5 animate-spin text-wa-teal" /> Thinking...
              </div>
            </div>
          )}
          <div ref={endRef} />
        </section>

        {error && (
          <div className="bg-red-50 border-t border-red-200 px-4 py-1.5 text-xs text-red-700 flex justify-between">
            <span>{error}</span>
            <button type="button" onClick={() => setError("")} className="font-semibold">
              Dismiss
            </button>
          </div>
        )}

        {/* Composer */}
        <form
          onSubmit={handleSend}
          className="bg-wa-panel px-3 py-2.5 border-t border-slate-200 flex items-center gap-2 shrink-0"
        >
          <input
            ref={fileRef}
            type="file"
            accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            className="hidden"
            onChange={handleResumeChange}
          />
          <button
            type="button"
            disabled={sending}
            onClick={() => fileRef.current?.click()}
            title="Upload PDF or Word (.docx) resume (max 5 MB)"
            className="p-2.5 rounded-full text-slate-600 hover:bg-slate-200 transition disabled:opacity-50"
          >
            <Paperclip className="w-5 h-5" />
          </button>

          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Message or attach PDF/DOCX..."
            className="flex-1 min-w-0 rounded-full bg-white border border-slate-200 px-3.5 sm:px-4 py-2.5 text-base sm:text-sm focus:outline-none focus:ring-2 focus:ring-wa-teal"
          />

          <button
            type="submit"
            disabled={sending || !input.trim()}
            className="p-2.5 rounded-full bg-wa-teal hover:bg-wa-header text-white transition disabled:opacity-50"
          >
            <Send className="w-4 h-4" />
          </button>
        </form>
      </main>
    </div>
  );
}

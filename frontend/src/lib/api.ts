import type {
  AnalyticsResponse,
  ChatMessage,
  ConversationDetail,
  ConversationSummary,
  FeedbackSource,
  ProfileResponse,
  Sentiment,
  UserInfo,
} from "./types";

function resolveApiBase(): string {
  const configured = process.env.NEXT_PUBLIC_API_URL;
  if (configured !== undefined) return configured.replace(/\/$/, "");
  if (typeof window !== "undefined") {
    const host = window.location.hostname;
    if (host === "localhost" || host === "127.0.0.1") {
      return "http://localhost:8000";
    }
    // Same-origin deployment (Vercel Services routes /api/* to FastAPI backend)
    return "";
  }
  return "";
}

const API_BASE = resolveApiBase();
const TOKEN_KEY = "alumnx_agent_token";
const ACTIVE_USER_KEY = "alumnx_active_user_id";

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token: string | null): void {
  if (typeof window === "undefined") return;
  if (token) window.localStorage.setItem(TOKEN_KEY, token);
  else window.localStorage.removeItem(TOKEN_KEY);
}

export function getActiveUserId(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(ACTIVE_USER_KEY);
}

export function setActiveUserId(userId: string | null): void {
  if (typeof window === "undefined") return;
  if (userId) window.localStorage.setItem(ACTIVE_USER_KEY, userId);
  else window.localStorage.removeItem(ACTIVE_USER_KEY);
}

async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getStoredToken();
  const activeUserId = getActiveUserId();
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (activeUserId) headers.set("X-User-Id", activeUserId);
  if (!(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const res = await fetch(`${API_BASE}${path}`, { ...init, headers });
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      if (data?.detail) detail = data.detail;
    } catch {
      // ignore non-JSON body
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  register: (email: string, password: string, full_name: string) =>
    apiFetch<{ access_token: string; user: UserInfo }>("/api/auth/register", {
      method: "POST",
      body: JSON.stringify({ email, password, full_name }),
    }),

  login: (email: string, password: string) =>
    apiFetch<{ access_token: string; user: UserInfo }>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),

  me: () => apiFetch<UserInfo>("/api/auth/me"),

  listUsers: () => apiFetch<UserInfo[]>("/api/users"),

  createUser: (full_name: string, email?: string) =>
    apiFetch<UserInfo>("/api/users", {
      method: "POST",
      body: JSON.stringify({ full_name, email: email?.trim() || undefined }),
    }),

  getProfile: () => apiFetch<ProfileResponse>("/api/profile"),

  deleteResumeProfile: (id: string) =>
    apiFetch<{ status: string; id: string }>(`/api/profile/resumes/${id}`, {
      method: "DELETE",
    }),

  deleteAllResumeProfiles: () =>
    apiFetch<{ status: string; count: number }>("/api/profile/resumes", {
      method: "DELETE",
    }),

  listConversations: () => apiFetch<ConversationSummary[]>("/api/conversations"),

  createConversation: (title = "New conversation") =>
    apiFetch<ConversationSummary>("/api/conversations", {
      method: "POST",
      body: JSON.stringify({ title }),
    }),

  getConversation: (id: string) => apiFetch<ConversationDetail>(`/api/conversations/${id}`),

  deleteConversation: (id: string) =>
    apiFetch<{ status: string }>(`/api/conversations/${id}`, { method: "DELETE" }),

  sendMessage: (convId: string, content: string) =>
    apiFetch<{
      user_message: ChatMessage;
      assistant_message: ChatMessage;
      conversation_title: string;
    }>(`/api/conversations/${convId}/messages`, {
      method: "POST",
      body: JSON.stringify({ content }),
    }),

  uploadResume: (convId: string, file: File, note = "") => {
    const form = new FormData();
    form.append("file", file);
    if (note) form.append("note", note);
    return apiFetch<{
      user_message: ChatMessage;
      assistant_message: ChatMessage;
      conversation_title: string;
    }>(`/api/conversations/${convId}/resume`, {
      method: "POST",
      body: form,
    });
  },

  submitFeedback: (messageId: string, sentiment: Sentiment) =>
    apiFetch<{ message_id: string; sentiment: Sentiment; source: FeedbackSource }>(
      `/api/messages/${messageId}/feedback`,
      {
        method: "POST",
        body: JSON.stringify({ sentiment }),
      }
    ),

  clearFeedback: (messageId: string) =>
    apiFetch<{ message_id: string; cleared: boolean }>(`/api/messages/${messageId}/feedback`, {
      method: "DELETE",
    }),

  getAdminAnalytics: (days = 30, source?: FeedbackSource) => {
    const qs = new URLSearchParams({ days: String(days) });
    if (source) qs.set("source", source);
    return apiFetch<AnalyticsResponse>(`/api/admin/analytics?${qs.toString()}`);
  },

  ingestKB: (payload: { text?: string; doc_url?: string }) =>
    apiFetch<{ status: string; chunks: number }>("/api/admin/kb/ingest", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
};

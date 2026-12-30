export type Sentiment = "happy" | "neutral" | "not_happy";
export type FeedbackSource = "human_provided" | "ai_evaluated";

export interface UserInfo {
  id: string;
  email: string;
  full_name: string;
  is_admin: boolean;
}

export interface StageUsage {
  stage: string;
  model: string;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
  latency_ms: number;
}

export interface MessageUsage {
  input_tokens?: number;
  output_tokens?: number;
  cost_usd?: number;
  stages?: StageUsage[];
}

export interface Citation {
  section_title: string;
  relevance: number;
  snippet: string;
}

export interface JobMatch {
  title: string;
  company: string;
  location: string;
  url: string;
  match_score: number;
  score_breakdown?: {
    skills: number;
    relevance: number;
    experience: number;
    location: number;
  };
  matched_skills: string[];
  missing_skills: string[];
  reason: string;
}

export interface ChatMessage {
  id: string;
  conversation_id: string;
  role: "user" | "assistant";
  content: string;
  question_category?: string | null;
  human_feedback?: Sentiment | null;
  metadata?: {
    route?: string;
    grounded?: boolean;
    abstained?: boolean;
    citations?: Citation[];
    jobs?: JobMatch[];
    resume_attachment?: { filename: string; redacted_contacts?: Record<string, number> };
    profile?: {
      filename: string;
      skills: string[];
      target_roles: string[];
      years_experience?: number | null;
    };
  };
  usage?: MessageUsage;
  created_at?: string | null;
}

export interface ConversationSummary {
  id: string;
  title: string;
  updated_at?: string | null;
  total_tokens: number;
  total_cost_usd: number;
}

export interface ConversationDetail {
  id: string;
  title: string;
  rolling_summary: string;
  totals: {
    input_tokens: number;
    output_tokens: number;
    total_tokens: number;
    cost_usd: number;
  };
  messages: ChatMessage[];
}

export interface ResumeProfileItem {
  id: string;
  conversation_id: string;
  filename: string;
  summary: string;
  extracted_skills: string[];
  years_experience?: number | null;
  education?: string | null;
  target_roles: string[];
  preferred_location?: string | null;
  created_at?: string | null;
}

export interface ProfileResponse {
  user: UserInfo & { created_at?: string | null };
  conversation_count: number;
  resume_profiles: ResumeProfileItem[];
}

export interface AnalyticsResponse {
  kpis: {
    total_conversations: number;
    total_queries: number;
    total_input_tokens: number;
    total_output_tokens: number;
    total_tokens: number;
    estimated_cost_usd: number;
    estimated_cost_inr: number;
    usd_to_inr_rate: number;
  };
  question_types: { category: string; count: number; percentage: number }[];
  sentiment: {
    distribution: { happy: number; neutral: number; not_happy: number; unreplied?: number };
    by_source: {
      human_provided: {
        label: string;
        total: number;
        percentage: number;
        counts: { happy: number; neutral: number; not_happy: number };
      };
      ai_evaluated: {
        label: string;
        total: number;
        percentage: number;
        counts: { happy: number; neutral: number; not_happy: number };
      };
      unreplied?: {
        label: string;
        total: number;
        percentage: number;
      };
    };
  };
  stage_usage: {
    stage_name: string;
    calls: number;
    input_tokens: number;
    output_tokens: number;
    cost_usd: number;
    cost_inr: number;
  }[];
  daily_trend: {
    date: string;
    input_tokens: number;
    output_tokens: number;
    total_tokens: number;
    cost_usd: number;
    cost_inr: number;
  }[];
  recent_conversations: {
    conversation_id: string;
    sample_question: string;
    message_count: number;
    sentiment: Sentiment | null;
    sentiment_source: FeedbackSource | null;
    input_tokens: number;
    output_tokens: number;
    cost_usd: number;
    cost_inr: number;
    updated_at: string | null;
  }[];
  reconciliation: {
    call_log_count: number;
    ledger_total_tokens: number;
    ledger_total_cost_usd: number;
    matches_dashboard: boolean;
  };
}

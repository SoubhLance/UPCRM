// Centralized types matching FastAPI backend schemas
export interface Customer {
  customer_id: number;
  name: string;
  email_addr?: string;
  phone?: string;
  gender?: string;
  age?: number;
  segment?: string;
  channel_preference?: string;
  favorite_category?: string;
  total_orders: number;
  total_spent: number;
  days_since_last_order: number;
  last_order_date?: string;
  communication_status?: string;
  last_contacted?: string;
}

export interface Campaign {
  campaign_id: number;
  campaign_name: string;
  segment?: string;
  channel?: string;
  status?: string;
  message?: string;
  sent_count: number;
  delivered_count: number;
  opened_count: number;
  clicked_count: number;
  failed_count: number;
  created_at?: string;
}

export interface IngestResult {
  status: string;
  added: number;
  skipped: number;
  skip_reasons: Record<string, number>;
  skipped_rows: { row: number; reason: string }[];
  total_in_db: number;
}

export interface CampaignCreate {
  campaign_name: string;
  segment: string;
  channel: string;
  message: string;
}

export interface Order {
  order_id: number;
  customer_id: number;
  purchase_date?: string;
  product_category?: string;
  product_price?: number;
  quantity?: number;
  total_amount: number;
  payment_method?: string;
  returned?: boolean;
}

export interface CampaignEvent {
  event_id: number;
  campaign_id: number;
  customer_id: number;
  channel: string;
  status: string;
  event_time?: string;
  message?: string;
  offer_code?: string;
  template_name?: string;
  customer_name?: string;
}

/** A plan of the copilot. The backend builds every part of it, the AI does not. */
export interface CopilotPlan {
  plan_id: string;
  /** In UTC. */
  expires_at: string;
  template_name: string;
  occasion: string;
  valid_until: string | null;
  /** An offer that was typed in the chat, only for this run. Empty: the offers of the template. */
  chat_offer: string | null;
  /** 25 and 25, if that is how 50% was typed. */
  percent_parts: number[];
  customers: {
    customer_id: number;
    group: OfferGroup;
    days_quiet: number;
    orders: number;
    offer: string;
  }[];
  /** Asked for, but emailed in the last 30 days. */
  left_out: number[];
  dry_run: boolean;
}

export interface ChatAnswer {
  /** Send it with the next message, so the copilot remembers this chat. */
  chat_id: string;
  /** Simple Markdown, see FormattedText. */
  text: string;
  plan: CopilotPlan | null;
}

export interface StartedPlan {
  /** Empty if something was different, then nothing started and there is a new plan. */
  run_id: string | null;
  changes: string[];
  new_plan: CopilotPlan | null;
}

export interface AppNotification {
  id: string;
  title: string;
  message: string;
  type: "success" | "info" | "warning" | "error";
  timestamp: Date;
  read: boolean;
}

export interface Analytics {
  kpis: {
    total_customers: number;
    active_customers: number;
    inactive_customers: number;
    total_campaigns: number;
    emails_sent: number;
    total_revenue: number;
    total_orders: number;
  };
  charts: {
    active_vs_inactive: { name: string; value: number }[];
    sales_trend: { date: string; revenue: number }[];
    campaign_performance: {
      name: string;
      Sent: number;
      Delivered: number;
      Opened: number;
      Clicked: number;
    }[];
    delivery_funnel: { stage: string; value: number }[];
    segment_distribution: { name: string; value: number }[];
    top_categories: { name: string; value: number }[];
  };
  recent_campaigns: Omit<Campaign, "campaign_id">[];
}

// Win-back agent
export type Risk = "high" | "medium" | "low";
export type BuyerType = "one_time" | "occasional" | "regular";

export interface AtRiskCustomer {
  customer_id: number;
  risk: Risk;
  group: OfferGroup;
  days_quiet: number;
  orders: number;
  buyer_type: BuyerType;
  last_email_status: string | null;
  /** In the last 30 days, so no run can be started for them. */
  recently_emailed: boolean;
}

export interface AtRiskPage {
  dry_run: boolean;
  total: number;
  /** How many customers one run can have. */
  max_chosen: number;
  customers: AtRiskCustomer[];
}

/** Decided by the backend, in agent/groups.py. */
export type OfferGroup = "critical" | "high" | "other";
export type Audience = "all" | OfferGroup;

/** What a new run needs: a template for an audience, or the customers with a template for each. */
export type NewRun =
  | { template_id: number; audience: Audience }
  | { customers: { customer_id: number; template_id: number }[] };

export type Offer =
  | { type: "percent"; percent: number }
  | { type: "free_delivery"; above: number }
  | { type: "money_off"; amount: number; above: number };

/** What an admin fills in. */
export interface TemplateFields {
  name: string;
  /** The occasion and the theme note go to the AI, the offers never do. */
  occasion: string;
  theme_note: string;
  offers: Record<OfferGroup, Offer>;
  /** A day like "2026-12-25". */
  valid_until: string | null;
}

export interface OfferTemplate extends TemplateFields {
  template_id: number;
  /** The offers in words, for example "30% off". */
  offer_texts: Record<OfferGroup, string>;
  expired: boolean;
  archived: boolean;
}

export interface OfferTemplateList {
  dry_run: boolean;
  max_percent_off: number;
  templates: OfferTemplate[];
}

export interface AgentRun {
  run_id: string;
  /** stopped: steps are left, but nothing is running them, for example after a restart. */
  status: "working" | "waiting" | "stopped" | "finished" | "cancelled";
  started_at: string;
  /** An admin ID or "terminal". */
  started_by: string;
  cancelled_by: string | null;
  /** All names if there are more templates. Empty for runs from before there were templates. */
  template_name: string | null;
  /** True only while the terminal holds the run. */
  open_in_terminal: boolean;
  draft_count: number;
  decided_count: number;
  summary: Record<string, number> | null;
}

export interface AgentRunList {
  dry_run: boolean;
  runs: AgentRun[];
}

/** What is wrong with a text. The rules and the words come from the backend. */
export interface TextIssue {
  /** Empty if it is not about certain words. */
  word: string;
  text: string;
  places: { field: "subject" | "message"; start: number; end: number }[];
}

export interface AgentDraft {
  customer_id: number;
  days_quiet: number;
  orders: number;
  buyer_type: BuyerType;
  /** Empty for runs from before there were templates. */
  group: OfferGroup | null;
  /** In words, for example "30% off". */
  offer: string;
  template_id: number | null;
  template_name: string | null;
  /** The last day of the offer. */
  valid_until: string | null;
  /** The last day is over: it cannot be approved or sent any more. */
  offer_expired: boolean;
  subject: string;
  message: string;
  /** The whole email. It has {{first_name}}, never a real name. */
  body: string;
  /** template: the AI failed, so it is the standard text. standard: a person chose that text. */
  source: "llm" | "template" | "standard" | "edited";
  problems: string[];
  /** The same problems, explained. */
  issues: TextIssue[];
  /** How often the AI can write it again. */
  rewrites_left: number;
  decision: "approved" | "rejected" | null;
  reject_reason: string | null;
  email_status: string | null;
  email_reason: string | null;
}

export interface AgentRunDetail extends AgentRun {
  dry_run: boolean;
  /** Approved emails after this many are skipped. */
  test_address_count: number;
  /** The draft that needs an answer now. */
  current_customer_id: number | null;
  /** The draft that is being written again now. */
  rewriting_customer_id: number | null;
  audience: Audience | "chosen";
  templates: { name: string; occasion: string; valid_until: string | null }[];
  drafts: AgentDraft[];
}

export type DraftReply =
  | { action: "approve" }
  | { action: "reject"; reason: string }
  | { action: "edit"; subject?: string; message?: string }
  | { action: "write_again" }
  | { action: "standard_text" }
  | { action: "change_template"; template_id: number };

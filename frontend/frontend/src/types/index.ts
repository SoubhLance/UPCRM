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

export interface ChatResponse {
  response: string;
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
  days_quiet: number;
  orders: number;
  buyer_type: BuyerType;
  last_email_status: string | null;
}

export interface AtRiskPage {
  dry_run: boolean;
  total: number;
  customers: AtRiskCustomer[];
}

export interface AgentRun {
  run_id: string;
  /** stopped: steps are left, but nothing is running them, for example after a restart. */
  status: "working" | "waiting" | "stopped" | "finished" | "cancelled";
  started_at: string;
  /** An admin ID or "terminal". */
  started_by: string;
  cancelled_by: string | null;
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

export interface AgentDraft {
  customer_id: number;
  days_quiet: number;
  orders: number;
  buyer_type: BuyerType;
  subject: string;
  message: string;
  /** The whole email. It has {{first_name}}, never a real name. */
  body: string;
  problems: string[];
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
  drafts: AgentDraft[];
}

export type DraftReply =
  | { action: "approve" }
  | { action: "reject"; reason: string }
  | { action: "edit"; subject?: string; message?: string };

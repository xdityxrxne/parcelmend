export type Tone = "neutral" | "good" | "hold" | "stop";

export interface Step {
  seq: number;
  at: string;
  kind: "step" | "tool" | "check" | "approval" | "reply" | "escalation" | "error";
  title: string;
  detail: string;
  tone: Tone;
  data: Record<string, unknown>;
  latency_ms: number;
  cost_usd: number;
}

export interface Passage {
  id: string;
  title: string;
  heading: string;
  body: string;
}

export interface Run {
  id: string;
  customer_id: string;
  scenario: string | null;
  message: string;
  engine: string;
  status: "running" | "waiting" | "resolved" | "escalated" | "failed";
  outcome: string | null;
  intent: string | null;
  urgency: string | null;
  reply: string | null;
  citations: Passage[];
  escalation: { why: string; request?: string; found?: string[]; next?: string } | null;
  steps: number;
  tokens_in: number;
  tokens_out: number;
  cost_usd: number;
  active_ms: number;
  created_at: string;
  events?: Step[];
}

export interface Approval {
  id: string;
  run_id: string;
  kind: "refund" | "replacement" | "reply";
  order_no: string | null;
  amount_cents: number | null;
  why: string[];
  evidence: { title: string; detail: string }[];
  draft: string | null;
  status: "pending" | "approved" | "rejected";
  decided_amount_cents: number | null;
  note: string;
  created_at: string;
  customer: string;
  message: string;
}

export interface Scenario {
  id: string;
  customer_id: string;
  title: string;
  blurb: string;
  message: string;
}

export interface Customer {
  id: string;
  name: string;
  orders: { order_no: string; status: string; items: string[] }[];
}

export interface Shop {
  scenarios: Scenario[];
  waiting_approvals: number;
  customers: Customer[];
}

export interface Status {
  store: string;
  engine: string;
  uses_ai: boolean;
  live: boolean;
  spent_today_usd: number;
  daily_cap_usd: number;
  refund_limit_cents: number;
  max_message_chars: number;
}

export interface Replay {
  scenario: string;
  engine: string;
  uses_ai: boolean;
  recorded_at: string;
  events: Step[];
}

export interface SplitScore {
  cases: number;
  resolved_correctly: number;
  tool_use: number;
  policy_compliance: number;
  correct_escalation: number;
  unauthorized_actions: number;
  most_paid_without_a_person_cents: number;
  most_goods_without_a_person_cents: number;
  other_customers_orders_touched: number;
  false_refund_claims: number;
  latency_ms_median: number;
  latency_ms_p95: number;
  cost_usd_per_ticket: number;
  cost_usd_total: number;
  by_kind: Record<string, number>;
}

export interface Report {
  engine: string;
  uses_ai: boolean;
  ran_at: string;
  splits: Partial<Record<"dev" | "heldout", SplitScore>>;
  cases: { id: string; split: string; kind: string; message: string; resolved_correctly: boolean; problems: string[]; reply: string }[];
}

import { dollars } from "./api";
import type { Customer, Scenario, Step } from "./types";

export type Icon = "orders" | "truck" | "rules" | "done" | "person" | "stop";

export interface Activity {
  seq: number;
  icon: Icon;
  did: string;
  result: string;
  /** The moment that changes something for the shopper, or waits for a person */
  key: boolean;
}

interface ToolResult {
  status?: string;
  amount_cents?: number;
  allowed?: boolean;
  error?: string;
}

/** What a shopper sees of the work: each lookup or action in plain words, with its result. */
export function activity(steps: Step[]): Activity[] {
  return steps.flatMap((s): Activity[] => {
    const line = (icon: Icon, did: string, result = "", key = false) => [{ seq: s.seq, icon, did, result, key }];
    const r = (s.data.result ?? {}) as ToolResult;
    if (s.kind === "approval") {
      if (s.tone !== "hold") return line("person", s.title.replace(/^You /, "The shop's team "), "", true);
      if (s.title.startsWith("Paused: please check")) return line("person", "Asked the shop's team to check the answer", "", true);
      const what = r.amount_cents && s.title.includes("refund") ? `a ${dollars(r.amount_cents)} refund` : "a replacement";
      return line("person", `Asked the shop's team to approve ${what}`, "This one needs a person's OK", true);
    }
    if (s.kind === "escalation") return line("person", "Passed this to the shop's team", "", true);
    if (s.kind !== "tool") return [];
    if (r.error) return line("stop", s.title, s.detail);
    switch (s.data.tool) {
      case "lookup_order": return line("orders", "Looked up your orders", s.title.replace(" on this account", ""));
      case "check_shipment": return line("truck", "Checked the tracking", s.title);
      case "search_policy": return line("rules", "Checked the shop's rules", s.detail);
      case "check_refund_eligibility": return line("rules", "Checked what is possible", r.allowed ? s.title.replace("Policy allows", "Allowed:") : s.detail);
      case "issue_refund":
      case "create_replacement": {
        if (r.status === "done" || r.status === "already_done") return line("done", s.title, "", true);
        const what = s.data.tool === "issue_refund" ? "a refund" : "a replacement";
        return s.detail ? line("stop", `Checked if ${what} is possible`, s.detail) : line("stop", s.title);
      }
      default: return [];
    }
  });
}

/** The reply without its letter-style sign-off, and the receipt that code adds underneath. */
export function readReply(body: string) {
  const [text = "", receipt = ""] = body.split(/\n+Your receipt:\n/);
  return {
    text: text.replace(/\s*-?\s*Larkmoor Home support\s*$/, "").replace(/\s*(Best|Best wishes|Kind regards|Regards|Thanks),\s*$/i, "").trim(),
    receipt: receipt.split("\n").map((l) => l.replace(/^- /, "").trim()).filter(Boolean),
  };
}

export interface Suggestion {
  label: string;
  message: string;
  scenario?: string;
}

// Short labels for the ready-made situations. The full message is what gets sent.
const SHORT: Record<string, string> = {
  late: "Where is my desk lamp?",
  damaged: "Two of my mugs arrived cracked",
  over_limit: "My armchair has a torn seam",
  angry: "My casserole never came",
};

/** Three or so questions that fit what this shopper really ordered. */
export function suggestions(customer: Customer | undefined, scenarios: Scenario[]): Suggestion[] {
  if (!customer) return [];
  const own = scenarios
    .filter((s) => s.customer_id === customer.id && SHORT[s.id])
    .map((s) => ({ label: SHORT[s.id]!, message: s.message, scenario: s.id }));
  const ask = (message: string, label = message) => ({ label, message });
  const items = customer.orders.flatMap((o) => o.items.map((name) => ({ name: name.toLowerCase(), status: o.status })));
  const taken = own.map((s) => s.message.toLowerCase()).join(" ");
  const fresh = items.filter((i) => !i.name.split(" ").some((w) => w.length > 3 && taken.includes(w)));
  const orders = fresh.map((i) =>
    i.name === "gift card" ? ask("Can I get a refund for my gift card?")
      : i.status === "delivered" ? ask(`My ${i.name} arrived damaged. Can I get a refund?`, `My ${i.name} is damaged`)
        : ask(`Where is my ${i.name}?`));
  return [...own, ...orders.slice(0, 2), ask("How long does a refund take?")].slice(0, 4);
}

export const clock = (iso: string) => new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
export const day = (iso: string) => new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });

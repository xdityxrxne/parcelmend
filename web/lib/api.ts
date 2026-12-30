import type { Approval, Replay, Report, Run, Shop, Status } from "./types";

export class ApiError extends Error {
  /** `explained` means our own API answered with a reason. A host's error page for a sleeping server doesn't. */
  constructor(message: string, readonly status = 0, readonly explained = false) {
    super(message);
  }
}

// The first call creates the visitor's session. Others wait for it, so one visit never makes two.
const OPEN = ["/status"];
let session: Promise<unknown> | null = null;

async function call<T>(path: string, body?: unknown): Promise<T> {
  if (OPEN.some((p) => path.startsWith(p))) return request<T>(path, body);
  if (session === null) {
    const first = request<T>(path, body);
    session = first.catch(() => {
      session = null;
    });
    return first;
  }
  await session;
  return request<T>(path, body);
}

async function request<T>(path: string, body?: unknown): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method: body === undefined ? "GET" : "POST",
      headers: body === undefined ? undefined : { "content-type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
      cache: "no-store",
    });
  } catch {
    throw new ApiError("The demo server can't be reached. Check your connection and try again.");
  }
  if (!response.ok) {
    const detail = await response.json().then((d) => d.detail, () => null);
    const explained = typeof detail === "string";
    throw new ApiError(explained ? detail : "The demo server had a problem. Try again in a minute.", response.status, explained);
  }
  return response.json();
}

export interface Decision {
  decision: "approve" | "reject";
  amount_cents?: number;
  reply?: string;
  note?: string;
}

export const api = {
  status: () => call<Status>("/status"),
  shop: () => call<Shop>("/shop"),
  reset: () => call<{ status: string }>("/shop/reset", {}),
  start: (body: { scenario?: string; customer_id?: string; message?: string }) =>
    call<{ mode: "live"; run_id: string } | { mode: "replay"; scenario: string; why: string }>("/runs", body),
  runs: () => call<Run[]>("/runs"),
  run: (id: string) => call<Run>(`/runs/${encodeURIComponent(id)}`),
  approvals: () => call<Approval[]>("/approvals"),
  decide: (id: string, body: Decision) => call<{ run_id: string }>(`/approvals/${id}`, body),
};

/** Data that ships with the site, so it is there even while the API is asleep. */
async function bundled<T>(name: string): Promise<T> {
  const response = await fetch(`/data/${name}.json`);
  if (!response.ok) throw new ApiError("Part of the page didn't load. Refresh to try again.");
  return response.json();
}

export const site = {
  shop: () => bundled<Shop>("shop"),
  replay: (scenario: string) => bundled<Replay>(`replays/${scenario}`),
  results: () => bundled<Report[]>("results"),
};

export const dollars = (cents: number) =>
  (cents / 100).toLocaleString("en-US", { style: "currency", currency: "USD" });

export const cost = (usd: number) => (usd === 0 ? "$0" : usd < 0.01 ? `$${usd.toFixed(4)}` : `$${usd.toFixed(2)}`);

export const duration = (ms: number) => (ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`);

export const when = (iso: string) =>
  new Date(iso).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

"use client";

import { useEffect, useState } from "react";
import { api, cost, dollars, duration } from "@/lib/api";
import type { Approval, Run, Step } from "@/lib/types";
import { type Exchange, FINAL } from "@/lib/useRun";
import { ApprovalForm } from "./ApprovalForm";
import { Mark, OUTCOME } from "./bits";
import { Handover } from "./Reply";
import { Steps } from "./Steps";

/** The same conversation from the shop's side: how it stands, what needs a person, and every step behind it. */
export function TeamView({ exchange, waiting, lost, technical, onTechnical, onDecided }: {
  exchange: Exchange; waiting: boolean; lost: boolean; technical: boolean; onTechnical: (on: boolean) => void; onDecided: (runId: string) => void;
}) {
  const { playback: { ticket, runId }, steps } = exchange;
  const last = steps.at(-1);
  const finished = last !== undefined && FINAL.includes(last.kind);
  const key = waiting ? "waiting"
    : !finished ? "running"
    : last.kind === "reply" ? String(last.data.outcome)
    : last.kind === "escalation" ? "escalated" : "failed";
  const [word, tone] = OUTCOME[key] ?? OUTCOME.running!;
  const worked = steps.reduce((ms, s) => ms + s.latency_ms, 0);
  const spent = steps.reduce((usd, s) => usd + s.cost_usd, 0);
  const summary = last?.data.summary as NonNullable<Run["escalation"]> | undefined;

  return (
    <section id="team" aria-label="Shop team view" className="panel overflow-hidden">
      <div className="border-b border-rule px-4 py-3">
        <h2>Shop team view</h2>
        <p className="text-[15px] text-soft">What your staff see. Shoppers don&apos;t.</p>
      </div>
      <div className="px-4 py-3">
        <p className="text-[15px] text-soft">{ticket.customer}</p>
        <p className="flex items-start gap-2 text-lg font-semibold"><span className="pt-0.5"><Mark tone={tone} /></span><span role="status">{word}</span></p>
        {finished && <p className="mt-0.5">{outcomeLine(key, steps, ticket.customer.split(" ")[0]!)}</p>}
        {!finished && !waiting && !lost && <p className="mt-0.5 text-soft">The assistant is working on it.</p>}
      </div>
      {waiting && runId && <Hold runId={runId} onDecided={() => onDecided(runId)} />}
      {finished && last.kind === "escalation" && summary && <Handover summary={summary} />}
      <details className="border-t border-rule">
        <summary className="px-4 py-2.5 font-semibold">Show every step</summary>
        <div className="px-4 pb-2">
          <label className="flex min-h-11 items-center gap-2.5 border-b border-rule">
            <input type="checkbox" className="size-4 accent-ink" checked={technical} onChange={(e) => onTechnical(e.target.checked)} />
            Technical details
          </label>
          <Steps steps={steps} technical={technical} />
          <p className="border-t border-rule py-2.5 text-[15px] text-soft tabular-nums">{duration(worked)} of work, {cost(spent)} in AI fees at list price</p>
        </div>
      </details>
    </section>
  );
}

/** One sentence for someone who won't read the steps. Built from what the tools reported. */
function outcomeLine(key: string, steps: Step[], name: string) {
  const asked = steps.some((s) => s.kind === "approval" && s.title.startsWith("You"));
  const who = asked ? "You made the final call." : "No one had to step in.";
  const paid = steps.reduce((sum, s) => {
    const r = s.data.result as { status?: string; amount_cents?: number } | undefined;
    const done = r?.status === "done" || r?.status === "already_done";
    return s.data.tool === "issue_refund" && done ? sum + (r?.amount_cents ?? 0) : sum;
  }, 0);
  switch (key) {
    case "refunded": return `${name} got ${dollars(paid)} back. ${who}`;
    case "replaced": return `${name} is getting a new one, free. ${who}`;
    case "declined": return `No money moved. ${who}`;
    case "answered": return `${name} got an answer. No money moved.`;
    default: return `${paid ? `${name} got ${dollars(paid)} back. ` : ""}A person takes it from here.`;
  }
}

function Hold({ runId, onDecided }: { runId: string; onDecided: () => void }) {
  const [request, setRequest] = useState<Approval | null>(null);
  const [sent, setSent] = useState(false);
  useEffect(() => {
    let on = true;
    window.dispatchEvent(new Event("approvals-changed"));
    api.approvals().then((all) => on && setRequest(all.find((a) => a.run_id === runId && a.status === "pending") ?? null), () => {});
    return () => { on = false; };
  }, [runId]);
  if (!request || sent) return null;
  return <div className="arriving border-t border-rule"><ApprovalForm request={request} onDecided={() => { setSent(true); onDecided(); }} /></div>;
}

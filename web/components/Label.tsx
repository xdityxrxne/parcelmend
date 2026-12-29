"use client";

import { useEffect, useState } from "react";
import { api, cost, dollars, duration } from "@/lib/api";
import type { Approval, Passage, Run, Step } from "@/lib/types";
import type { Playback } from "@/lib/useRun";
import { ApprovalForm } from "./ApprovalForm";
import { Barcode, OUTCOME } from "./bits";
import { Handover, Reply } from "./Reply";
import { Steps } from "./Steps";

/** The live run, printed as a shipping label. */
export function Label({ playback, steps, waiting, finished, technical, onTechnical, lost, onReplay, onDecided }: {
  playback: Playback; steps: Step[]; waiting: boolean; finished: boolean; technical: boolean; onTechnical: (on: boolean) => void; lost: boolean; onReplay: () => void; onDecided: (runId: string) => void;
}) {
  const { ticket, replay, runId } = playback;
  const last = steps.at(-1);
  const key = waiting ? "waiting"
    : !finished ? "running"
    : last?.kind === "reply" ? String(last.data.outcome)
    : last?.kind === "escalation" ? "escalated" : "failed";
  const [word, tone] = OUTCOME[key] ?? OUTCOME.running!;
  const worked = steps.reduce((ms, s) => ms + s.latency_ms, 0);
  const spent = steps.reduce((usd, s) => usd + s.cost_usd, 0);
  const summary = last?.data.summary as NonNullable<Run["escalation"]> | undefined;

  return (
    <article className="slip" aria-label="Live ticket">
      {replay && (
        <p className="border-b-2 border-ink bg-ink px-4 py-2.5 text-label sm:px-5">
          <strong>Replay, not live.</strong> {replay.why} This is a real run recorded on{" "}
          {new Date(replay.recordedAt).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" })} with: {replay.engine}.
        </p>
      )}
      <div className="grid border-b-2 border-ink sm:grid-cols-[1fr_auto]">
        <div className="p-4 sm:p-5">
          <p className="text-[16px] text-soft">From</p>
          <p className="font-label text-3xl leading-tight font-bold">{ticket.customer}</p>
        </div>
        <div role="status" className={`flex min-w-52 items-center justify-center border-t-2 border-ink px-5 py-2 text-center font-label text-[40px] leading-none font-extrabold sm:border-t-0 sm:border-l-2 ${tone === "hold" ? "bg-sticker" : tone === "good" ? "bg-go text-label" : tone === "stop" ? "bg-stop text-label" : ""}`}>
          {word}
        </div>
      </div>
      {finished && last && (
        <p className="flex flex-wrap items-baseline justify-between gap-x-6 border-b-2 border-ink px-4 py-2.5 font-semibold sm:px-5">
          {outcomeLine(key, steps, ticket.customer.split(" ")[0]!)}
          {last.kind !== "error" && <a href="#reply" className="py-1 underline underline-offset-4">Read the reply</a>}
        </p>
      )}
      <p className="border-b-2 border-ink p-4 break-words whitespace-pre-line sm:px-5">{ticket.message}</p>
      <div className="px-4 pt-2 pb-3 sm:px-5">
        <Steps steps={steps} technical={technical} live />
        {!finished && !waiting && !lost && <p className="py-2.5 pl-[30px] text-soft">Working on it</p>}
        {lost && !finished && <p role="alert" className="py-2.5 pl-[30px] font-semibold">The connection dropped. The agent is still working, and the result will be in Run history.</p>}
        {finished && last?.kind === "error" && !replay && playback.scenario && (
          <button className="btn-solid my-3" onClick={onReplay}>Watch a recorded run instead</button>
        )}
      </div>
      {waiting && runId && <Hold runId={runId} onDecided={() => onDecided(runId)} />}
      {finished && last?.kind === "reply" && (
        <Reply to={ticket.customer.split(" ")[0]!} body={last.detail} citations={(last.data.citations as Passage[]) ?? []} />
      )}
      {finished && last?.kind === "escalation" && (
        <>
          {summary && <Handover summary={summary} />}
          <Reply to={ticket.customer.split(" ")[0]!} body={String(last.data.reply ?? "")} citations={[]} />
        </>
      )}
      <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 border-t-2 border-ink p-4 sm:px-5">
        <Barcode value={runId ?? ticket.message} />
        <p className="text-[16px] tabular-nums">{duration(worked)} of work, {cost(spent)} in model fees</p>
        <label className="flex min-h-11 items-center gap-2.5 font-semibold">
          <input type="checkbox" className="size-5 accent-ink" checked={technical} onChange={(e) => onTechnical(e.target.checked)} />
          Technical details
        </label>
      </div>
    </article>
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
  return <div className="sticking border-t-2 border-ink"><ApprovalForm request={request} onDecided={() => { setSent(true); onDecided(); }} /></div>;
}

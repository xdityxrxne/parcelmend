"use client";

import { useId, useState } from "react";
import { api, ApiError, dollars } from "@/lib/api";
import type { Approval } from "@/lib/types";

/** The yellow hold sticker. Used on the live label and in the inbox. */
export function ApprovalForm({ request, onDecided }: { request: Approval; onDecided: () => void }) {
  const id = useId();
  const max = request.amount_cents ?? 0;
  const [editing, setEditing] = useState(false);
  const [amount, setAmount] = useState((max / 100).toFixed(2));
  const [reply, setReply] = useState(request.draft ?? "");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const cents = Math.round(Number(amount) * 100);
  const amountOk = request.kind !== "refund" || (Number.isFinite(cents) && cents >= 1 && cents <= max);
  const canEdit = request.kind !== "replacement";

  async function decide(decision: "approve" | "reject") {
    setBusy(true);
    setError(null);
    try {
      await api.decide(request.id, {
        decision, note,
        ...(decision === "approve" && editing && request.kind === "refund" ? { amount_cents: cents } : {}),
        ...(decision === "approve" && editing && request.kind === "reply" ? { reply } : {}),
      });
      window.dispatchEvent(new Event("approvals-changed"));
      onDecided();
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) return onDecided(); // decided in another tab: show what happened
      setError((e as Error).message);
      setBusy(false);
    }
  }

  const ask = {
    refund: `Refund ${dollars(max)} to ${request.customer}?`,
    replacement: `Send ${request.customer} a replacement?`,
    reply: `Send this reply to ${request.customer}?`,
  }[request.kind];
  const go = {
    refund: `Approve ${dollars(editing && amountOk ? cents : max)}`,
    replacement: "Approve replacement",
    reply: "Send reply",
  }[request.kind];

  return (
    <div className="bg-sticker p-4 sm:p-5">
      <h3 className="text-[28px]">{ask}</h3>
      <ul className="mt-1.5">{request.why.map((w) => <li key={w}>{w}.</li>)}</ul>
      {request.kind === "reply" && !editing && (
        <p className="mt-3 max-w-[62ch] border-2 border-ink bg-label p-3 whitespace-pre-line">{request.draft}</p>
      )}
      {editing && request.kind === "refund" && (
        <div className="mt-3">
          <label htmlFor={`${id}-a`} className="font-semibold">Refund amount in dollars</label>
          <input id={`${id}-a`} className="field mt-1 max-w-44" inputMode="decimal" value={amount}
            onChange={(e) => setAmount(e.target.value)} aria-invalid={!amountOk} aria-describedby={`${id}-h`} />
          <p id={`${id}-h`} className="mt-1 text-[16px]">Anything up to {dollars(max)}. It can&apos;t go higher.</p>
        </div>
      )}
      {editing && request.kind === "reply" && (
        <div className="mt-3">
          <label htmlFor={`${id}-r`} className="font-semibold">Your version of the reply</label>
          <textarea id={`${id}-r`} className="field mt-1 min-h-44" value={reply} onChange={(e) => setReply(e.target.value)} />
        </div>
      )}
      {editing && (
        <div className="mt-3">
          <label htmlFor={`${id}-n`} className="font-semibold">Note for the record (optional)</label>
          <input id={`${id}-n`} className="field mt-1" maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />
        </div>
      )}
      <div className="mt-4 flex flex-wrap gap-2.5">
        <button className="btn-solid" disabled={busy || !amountOk || (request.kind === "reply" && !reply.trim())} onClick={() => decide("approve")}>{go}</button>
        <button className="btn-plain" disabled={busy} onClick={() => decide("reject")}>Decline</button>
        {!editing && (
          <button className="min-h-11 px-2 font-semibold underline underline-offset-4" onClick={() => setEditing(true)}>
            {canEdit ? "Edit first" : "Add a note"}
          </button>
        )}
      </div>
      {error && <p role="alert" className="mt-3 font-semibold text-stop">{error}</p>}
    </div>
  );
}

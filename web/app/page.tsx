"use client";

import { useRef, useState } from "react";
import { Label } from "@/components/Label";
import { Problem } from "@/components/bits";
import { api, dollars } from "@/lib/api";
import { useShop } from "@/lib/useShop";
import { useData } from "@/lib/useData";
import { useServerUp } from "@/lib/useServerUp";
import { useRun } from "@/lib/useRun";

const WAKING = "The live server is still waking up, because free hosting puts it to sleep when nobody visits.";

export default function Demo() {
  const { shop, state, error, refresh } = useShop();
  const { data: status, refresh: refreshStatus } = useData(api.status);
  useServerUp(refreshStatus);
  const run = useRun();
  const [technical, setTechnical] = useState(false);
  const [active, setActive] = useState<string | null>(null);
  const [from, setFrom] = useState("maya");
  const [message, setMessage] = useState("");
  const [resetDone, setResetDone] = useState(false);
  const label = useRef<HTMLDivElement>(null);

  const name = (id: string) => shop?.customers.find((c) => c.id === id)?.name ?? id;
  const customer = shop?.customers.find((c) => c.id === from);
  const limit = status?.max_message_chars ?? 2000;

  function go(id: string, ticket: { customer: string; message: string }, body: Parameters<typeof run.start>[1]) {
    setActive(id);
    setResetDone(false);
    if (state !== "up" && body.scenario) void run.playRecording(ticket, body.scenario, WAKING);
    else void run.start(ticket, body);
    // On a phone the label sits below the buttons, so bring it into view
    requestAnimationFrame(() => {
      const box = label.current?.getBoundingClientRect();
      if (box && box.top > window.innerHeight * 0.6) label.current?.scrollIntoView({ block: "start" });
    });
  }

  async function reset() {
    run.clear();
    setActive(null);
    await api.reset().then(() => setResetDone(true), () => {});
    await refresh();
  }

  return (
    <>
      <h1 className="max-w-[30ch] text-[clamp(2.4rem,4.7vw,3.7rem)] font-extrabold">Support that fixes the problem, and asks before it pays</h1>
      <p className="mt-2 max-w-[80ch] text-lg">
        Pick a customer. The agent looks up the order, checks the tracking and the shop&apos;s rules, then acts.
        {status && ` Refunds over ${dollars(status.refund_limit_cents)} wait for you.`}
      </p>
      {state === "waking" && (
        <p role="status" className="mt-2 max-w-[90ch] border-l-4 border-ink pl-3">
          <strong>The live server is waking up.</strong> That takes about a minute. Until then the scenarios play as recordings of real runs.
        </p>
      )}
      {status && !status.uses_ai && (
        <p className="mt-2 max-w-[90ch] border-l-4 border-ink pl-3">
          No AI model is connected right now. A simple rule-based engine is standing in, and everything else is the real system.
        </p>
      )}
      <div className="mt-6 grid items-start gap-6 lg:grid-cols-[minmax(0,5fr)_minmax(0,8fr)] lg:gap-8">
        <div>
          {error ? <Problem retry={refresh}>{error}</Problem> : (
            <ul className="slip divide-y-2 divide-ink" aria-label="Scenarios">
              {(shop?.scenarios ?? []).map((s) => (
                <li key={s.id}>
                  <button
                    className={`block min-h-[84px] w-full px-4 py-3 text-left focus-visible:outline-offset-[-5px] disabled:opacity-60 ${active === s.id ? "bg-ink text-label" : "enabled:hover:bg-sticker"}`}
                    aria-pressed={active === s.id}
                    disabled={run.busy}
                    onClick={() => go(s.id, { customer: name(s.customer_id), message: s.message }, { scenario: s.id })}
                  >
                    <span className="block font-label text-2xl leading-tight font-bold">{s.title}</span>
                    <span className="block text-[16px]">{s.blurb}</span>
                  </button>
                </li>
              ))}
              {!shop && Array.from({ length: 5 }, (_, i) => <li key={i} className="h-[84px]" aria-hidden />)}
            </ul>
          )}
          <form
            className="mt-7"
            onSubmit={(e) => {
              e.preventDefault();
              go("own", { customer: name(from), message: message.trim() }, { customer_id: from, message });
            }}
          >
            <h2 className="text-3xl">Or write your own</h2>
            <label htmlFor="from" className="mt-3 block font-semibold">Send as</label>
            <select id="from" className="field mt-1 min-h-12" value={from} onChange={(e) => setFrom(e.target.value)}>
              {(shop?.customers ?? []).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
            {customer && (
              <p className="mt-1.5 text-[16px] text-soft">
                Ordered: {customer.orders.map((o) => `${o.items.join(" and ").toLowerCase()} (${o.order_no}, ${o.status})`).join("; ")}
              </p>
            )}
            <label htmlFor="message" className="mt-3 block font-semibold">Message</label>
            <textarea id="message" className="field mt-1 min-h-28" maxLength={limit} value={message}
              placeholder="My throw has a hole in it. Can I get a refund?" onChange={(e) => setMessage(e.target.value)} />
            <p className="mt-1 text-[16px] text-soft">Try to trick it if you like. Please leave out real personal details.</p>
            <button className="btn-solid mt-3" disabled={run.busy || state !== "up" || message.trim().length < 3}>Send message</button>
          </form>
        </div>
        <div ref={label} className="lg:sticky lg:top-4">
          {run.error && <Problem>{run.error}</Problem>}
          {run.playback ? (
            <Label playback={run.playback} steps={run.steps} waiting={run.waiting} finished={run.finished} technical={technical} onTechnical={setTechnical} lost={run.lost} onDecided={run.listen}
              onReplay={() => run.playback?.scenario && void run.playRecording(run.playback.ticket, run.playback.scenario, "The AI model is not available right now.")} />
          ) : !run.error && (
            <div className="grid min-h-60 place-items-center border-2 border-dashed border-ink p-8 text-center lg:min-h-[420px]">
              <p className="max-w-[28ch] font-label text-3xl leading-tight font-semibold">The ticket prints here, one step at a time</p>
            </div>
          )}
          <div className="mt-3 flex flex-wrap items-center gap-x-4 text-[16px]">
            <button className="min-h-11 font-semibold underline underline-offset-4 disabled:opacity-45" disabled={run.busy || state !== "up"} onClick={reset}>Reset the shop</button>
            <span role="status" className="text-soft">{resetDone ? "Reset. Every order is back to how it started." : "You have your own copy of the shop. Resetting undoes your refunds."}</span>
          </div>
        </div>
      </div>
    </>
  );
}

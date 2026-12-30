"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Chat } from "@/components/Chat";
import { Problem } from "@/components/bits";
import { TeamView } from "@/components/TeamView";
import { api, site } from "@/lib/api";
import { type Suggestion, suggestions } from "@/lib/chat";
import { useData } from "@/lib/useData";
import { type Exchange, useRun } from "@/lib/useRun";
import { useServerUp } from "@/lib/useServerUp";
import { useShop } from "@/lib/useShop";

const WAKING = "The live server is still waking up, because free hosting puts it to sleep when nobody visits.";
const EXAMPLE = "angry"; // the conversation that is already there when the page opens

export default function Demo() {
  const { shop, state, answered, error, refresh } = useShop();
  const { data: status, refresh: refreshStatus } = useData(api.status);
  useServerUp(refreshStatus);
  const run = useRun();
  const [shopper, setShopper] = useState("tom");
  const [past, setPast] = useState<Exchange[]>([]);
  const [draft, setDraft] = useState("");
  const [technical, setTechnical] = useState(false);
  const [resetDone, setResetDone] = useState(false);
  const chat = useRef<HTMLDivElement>(null);
  const touched = useRef(false); // the visitor has started, so the example must not appear any more

  const customer = shop?.customers.find((c) => c.id === shopper);
  const name = (id: string) => shop?.customers.find((c) => c.id === id)?.name ?? id;
  const now: Exchange | null = useMemo(() => (run.playback ? { playback: run.playback, steps: run.steps } : null), [run.playback, run.steps]);
  const latest = now ?? past.at(-1);
  const example = shop?.scenarios.find((s) => s.id === EXAMPLE);
  const exampleShopper = example && name(example.customer_id);

  // A real recorded run, so a first-time visitor sees a whole conversation at once
  useEffect(() => {
    if (!example || !exampleShopper) return;
    let on = true;
    site.replay(EXAMPLE).then((r) => {
      if (!on || touched.current) return;
      const playback = {
        ticket: { customer: exampleShopper, message: example.message }, mode: "replay" as const, runId: null, scenario: EXAMPLE, at: r.recorded_at,
        replay: { why: "Example conversation.", recordedAt: r.recorded_at, engine: r.engine },
      };
      setPast([{ playback, steps: r.events }]);
    }, () => {});
    return () => { on = false; };
  }, [example?.id, exampleShopper]); // eslint-disable-line react-hooks/exhaustive-deps -- the shop object is replaced on every refresh

  function send(as: string, message: string, scenario?: string) {
    touched.current = true;
    if (as === shopper) setPast((p) => (now && now.steps.length > 0 ? [...p, now] : p));
    else setPast([]);
    setShopper(as);
    setResetDone(false);
    const ticket = { customer: name(as), message };
    if (state === "waking" && scenario) void run.playRecording(ticket, scenario, WAKING);
    else void run.start(ticket, scenario ? { scenario } : { customer_id: as, message }, state === "connecting" ? { up: answered(), why: WAKING } : undefined);
    // On a phone the list of situations is below the chat, so go back up to it
    requestAnimationFrame(() => {
      const top = chat.current?.getBoundingClientRect().top ?? 0;
      if (top < -40) chat.current?.scrollIntoView({ block: "start" });
    });
  }

  function switchTo(id: string) {
    touched.current = true;
    run.clear();
    setPast([]);
    setDraft("");
    setShopper(id);
  }

  async function reset() {
    touched.current = true;
    run.clear();
    setPast([]);
    await api.reset().then(() => setResetDone(true), () => {});
    await refresh();
  }

  const pick = (s: Suggestion) => send(shopper, s.message, s.scenario);
  const stuck = run.busy || run.waiting;

  return (
    <>
      <div className="panel mb-4 flex flex-wrap items-center justify-between gap-x-6 px-4 py-2">
        <h1 className="text-xl">Larkmoor Home <span className="ml-1 hidden text-base font-normal text-soft md:inline">Your account</span></h1>
        <p className="flex items-center gap-2">
          <label htmlFor="from" className="text-[15px] whitespace-nowrap text-soft">Signed in as</label>
          <select id="from" className="field min-h-11 w-auto py-1.5 font-semibold" value={shopper} disabled={run.busy} onChange={(e) => switchTo(e.target.value)}>
            {(shop?.customers ?? []).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
        </p>
      </div>
      {error && <div className="mb-4"><Problem retry={refresh}>{error}</Problem></div>}
      {status && !status.uses_ai && (
        <p className="mb-4 text-soft">No AI model is connected right now. A simple rule-based engine is standing in, and everything else is the real system.</p>
      )}

      <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-4 lg:grid-cols-[17.500rem_minmax(0,1fr)] xl:grid-cols-[17.500rem_minmax(0,1fr)_21rem] xl:gap-5">
        <div ref={chat} className="lg:col-start-2 lg:row-span-2 lg:row-start-1 xl:row-span-1">
          <Chat shopper={(customer?.name ?? "there").split(" ")[0]!} state={state} past={past} now={now}
            busy={stuck} waiting={run.waiting} lost={run.lost} error={run.error}
            offer={suggestions(customer, shop?.scenarios ?? [])} canType={state === "up"} limit={status?.max_message_chars ?? 2000}
            draft={draft} onDraft={setDraft} onPick={pick}
            onSend={() => { if (stuck || state !== "up" || draft.trim().length < 3) return; send(shopper, draft.trim()); setDraft(""); }}
            onReplay={() => run.playback?.scenario && void run.playRecording(run.playback.ticket, run.playback.scenario, "The AI model is not available right now.")} />
        </div>

        <div className="lg:col-start-1 lg:row-start-1 xl:col-start-3">
          {latest && <TeamView key={latest.playback.at + latest.playback.ticket.message} exchange={latest} waiting={run.waiting} lost={run.lost} technical={technical} onTechnical={setTechnical} onDecided={run.listen} />}
        </div>

        <div className="space-y-4 lg:col-start-1 lg:row-start-2 xl:row-start-1">
          <section className="panel" aria-label="Orders">
            <h2 className="border-b border-rule px-4 py-3">Your orders</h2>
            <ul className="divide-y divide-rule">
              {(customer?.orders ?? []).map((o) => (
                <li key={o.order_no} className="px-4 py-2.5">
                  <p className="font-medium">{o.items.join(" and ")}</p>
                  <p className="text-[15px] text-soft">{o.order_no}, {STATUS[o.status] ?? o.status}</p>
                </li>
              ))}
            </ul>
          </section>
          <section className="panel" aria-label="Other situations">
            <div className="border-b border-rule px-4 py-3">
              <h2>Try another shopper</h2>
              <p className="text-[15px] text-soft">Each one has a different problem.</p>
            </div>
            <ul className="divide-y divide-rule" aria-label="Scenarios">
              {(shop?.scenarios ?? []).map((s) => (
                <li key={s.id}>
                  <button className="block w-full px-4 py-2.5 text-left focus-visible:outline-offset-[-3px] enabled:hover:bg-page disabled:opacity-55"
                    aria-pressed={now?.playback.scenario === s.id} disabled={stuck} onClick={() => send(s.customer_id, s.message, s.id)}>
                    <span className="block font-medium">{s.title}</span>
                    <span className="block text-[15px] text-soft">{s.blurb}</span>
                  </button>
                </li>
              ))}
            </ul>
            <div className="border-t border-rule px-4 py-2">
              <button className="link min-h-11 disabled:opacity-45" disabled={run.busy || state !== "up"} onClick={reset}>Reset the shop</button>
              <p role="status" className="text-[15px] text-soft">{resetDone ? "Reset. Every order is back to how it started." : "You have your own copy. Resetting undoes your refunds."}</p>
            </div>
          </section>
        </div>
      </div>
    </>
  );
}

const STATUS: Record<string, string> = { shipped: "on its way", delivered: "delivered", processing: "being packed" };

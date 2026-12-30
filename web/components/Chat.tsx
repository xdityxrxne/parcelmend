"use client";

import { useEffect, useRef } from "react";
import { activity, clock, day, type Icon, readReply, type Suggestion } from "@/lib/chat";
import type { Passage } from "@/lib/types";
import { type Exchange, FINAL } from "@/lib/useRun";

const ICONS: Record<Icon, string> = {
  orders: "M4 7.500 10 4.500l6 3v6l-6 3-6-3zM4 7.500l6 3 6-3M10 10.500v6",
  truck: "M2.500 5.500h9v8h-9zM11.500 8.500h3.500l2.500 2.500v2.500h-6M6 15.500a1.500 1.500 0 1 0 0-3 1.500 1.500 0 0 0 0 3zM14 15.500a1.500 1.500 0 1 0 0-3 1.500 1.500 0 0 0 0 3z",
  rules: "M5.500 3.500h9v13h-9zM8 7h4M8 10h4M8 13h2.500",
  done: "M4.500 10.500 8.500 14.500 15.500 6",
  person: "M10 9.500a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM4.500 16.500c.5-3 2.500-4.500 5.500-4.500s5 1.500 5.500 4.500",
  stop: "M5.500 5.500l9 9M14.500 5.500l-9 9",
};

export function Chat({ shopper, state, past, now, busy, waiting, lost, error, offer, canType, draft, limit, onDraft, onSend, onPick, onReplay }: {
  shopper: string;
  state: "connecting" | "waking" | "up";
  past: Exchange[];
  now: Exchange | null;
  busy: boolean;
  waiting: boolean;
  lost: boolean;
  error: string | null;
  offer: Suggestion[];
  canType: boolean;
  draft: string;
  limit: number;
  onDraft: (text: string) => void;
  onSend: () => void;
  onPick: (s: Suggestion) => void;
  onReplay: () => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const length = now?.steps.length ?? 0;
  const key = now?.playback.at;
  useEffect(() => {
    // Follow the conversation inside the chat, without moving the page
    if (key) box.current?.scrollTo({ top: box.current.scrollHeight });
  }, [key, length, waiting, error, lost]);

  const online = { up: "Online", waking: "Starting up", connecting: "Connecting" }[state];
  return (
    <section aria-label="Chat with Larkmoor Home" className="flex h-[calc(100dvh-9.5rem)] min-h-[30rem] flex-col overflow-hidden rounded-xl border border-ink bg-panel lg:max-h-[52rem]">
      <header className="flex items-center gap-3 bg-ink px-4 py-3 text-panel">
        <span className="grid size-10 shrink-0 place-items-center rounded-full bg-accent text-lg font-bold text-ink" aria-hidden>L</span>
        <div className="min-w-0">
          <h2 className="text-[17px]">Larkmoor Home assistant</h2>
          <p className="flex items-center gap-1.5 text-sm">
            <span className={`size-2 rounded-full ${state === "up" ? "bg-accent" : "border border-panel"}`} aria-hidden />
            {online}. AI help with orders and refunds
          </p>
        </div>
      </header>

      <div ref={box} role="log" aria-label="Conversation" tabIndex={0} className="flex-1 space-y-3 overflow-y-auto overscroll-contain px-4 py-3 focus-visible:outline-offset-[-3px]">
        {state === "waking" && (
          <Notice><strong>The live server is waking up.</strong> That takes about a minute. Until then the questions play as recordings of real runs.</Notice>
        )}
        <Bubble from="bot">
          Hi {shopper}. I can track an order, sort out a refund or a replacement, or pass you to our team. How can I help?
        </Bubble>
        {past.map((e) => <Talk key={e.playback.at + e.playback.ticket.message} exchange={e} />)}
        {now && <Talk exchange={now} live={{ waiting, lost, error, onReplay }} />}
      </div>

      <div className="border-t border-rule px-4 pt-3 pb-3">
        <ul aria-label="Suggested questions" className="flex gap-2 overflow-x-auto pb-2.5 sm:flex-wrap sm:overflow-visible">
          {offer.map((s) => (
            <li key={s.label} className="shrink-0">
              <button className="min-h-9 rounded-full border border-soft px-3 py-1 text-[14px] whitespace-nowrap enabled:hover:border-ink enabled:hover:bg-accent-soft disabled:opacity-45"
                disabled={busy || (!canType && !s.scenario)} onClick={() => onPick(s)}>
                {s.label}
              </button>
            </li>
          ))}
        </ul>
        <form className="flex items-end gap-2" onSubmit={(e) => { e.preventDefault(); onSend(); }}>
          <label htmlFor="message" className="sr-only">Message</label>
          <textarea id="message" rows={1} className="field max-h-32 min-h-11 flex-1 resize-none [field-sizing:content]" maxLength={limit} value={draft} placeholder="Type your message"
            onChange={(e) => onDraft(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); onSend(); } }} />
          <button aria-label="Send message" className="grid size-11 shrink-0 place-items-center rounded-lg bg-accent disabled:opacity-45" disabled={busy || !canType || draft.trim().length < 3}>
            <svg viewBox="0 0 20 20" className="size-5" fill="currentColor" aria-hidden><path d="M2.500 3 18 10 2.500 17l2-5.750L11.500 10l-7-1.250z" /></svg>
          </button>
        </form>
        <p className="mt-2 text-[13px] text-soft">Demo shop, no real money moves. Please leave out real personal details.</p>
      </div>
    </section>
  );
}

function Talk({ exchange, live }: { exchange: Exchange; live?: { waiting: boolean; lost: boolean; error: string | null; onReplay: () => void } }) {
  const { playback, steps } = exchange;
  const last = steps.at(-1);
  const done = last !== undefined && FINAL.includes(last.kind);
  const reply = last?.kind === "reply" ? last.detail : last?.kind === "escalation" ? String(last.data.reply ?? "") : "";
  const work = activity(steps);
  return (
    <article aria-label={live ? "Latest message" : "Earlier message"} className="space-y-3">
      {playback.replay && (
        <Notice>
          {live && <strong>Replay, not live. </strong>}{playback.replay.why} {live ? "This is a real run recorded on" : "Recorded on"} {day(playback.replay.recordedAt)} with {playback.replay.engine.startsWith("Rules") ? "the stand-in engine" : "the real AI"}.
        </Notice>
      )}
      <Bubble from="shopper" at={playback.at}>{playback.ticket.message}</Bubble>
      {work.length > 0 && (
        <ul aria-label="What the assistant did" className="space-y-1 text-[15px]">
          {work.map((a) => (
            <li key={a.seq} className={`flex gap-2.5 ${live ? "arriving" : ""} ${a.key ? "rounded-lg border border-ink bg-accent-soft px-2.5 py-1.5" : "px-2.5"}`}>
              <svg viewBox="0 0 20 20" className="mt-0.5 size-[18px] shrink-0" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinejoin="round" strokeLinecap="round" aria-hidden><path d={ICONS[a.icon]} /></svg>
              <p className="min-w-0"><span className="font-semibold">{a.did}</span>{a.result && <span className="ml-2 text-soft">{a.result}</span>}</p>
            </li>
          ))}
        </ul>
      )}
      {reply && <Answer body={reply} at={last!.at} citations={(last!.data.citations as Passage[]) ?? []} />}
      {live && !done && !live.waiting && !live.lost && !live.error && (
        <p className="typing flex w-fit gap-1 rounded-2xl rounded-bl-sm bg-page px-4 py-3.5" role="img" aria-label="The assistant is typing">
          <span className="size-2 rounded-full bg-ink" /><span className="size-2 rounded-full bg-ink" /><span className="size-2 rounded-full bg-ink" />
        </p>
      )}
      {live?.waiting && (
        <Bubble from="bot">Someone on our team needs to say yes to this one. I&apos;ll answer here as soon as they do. <a href="#team" className="link xl:hidden">See the team&apos;s side</a></Bubble>
      )}
      {live?.lost && !done && <p role="alert" className="px-2.5 font-semibold">The connection dropped. The assistant is still working, and the result will be in History.</p>}
      {live?.error && <p role="alert" className="px-2.5 font-semibold">{live.error}</p>}
      {live && last?.kind === "error" && (
        <div>
          <Bubble from="bot">Sorry, I can&apos;t finish this right now, so I&apos;ve passed it to our team. {last.detail}</Bubble>
          {!playback.replay && playback.scenario && <button className="btn-plain mt-3" onClick={live.onReplay}>Watch a recorded run instead</button>}
        </div>
      )}
    </article>
  );
}

function Answer({ body, at, citations }: { body: string; at: string; citations: Passage[] }) {
  const { text, receipt } = readReply(body);
  return (
    <Bubble from="bot" at={at}>
      {text}
      {receipt.length > 0 && (
        <span className="mt-2.5 block border-t border-rule pt-2 text-[15px]">
          <span className="block font-semibold">Your receipt</span>
          {receipt.map((r) => <span key={r} className="block">{r}</span>)}
        </span>
      )}
      {citations.map((c) => (
        <details key={c.id} className="mt-1.5 text-[15px]">
          <summary className="w-fit text-soft underline underline-offset-4">Shop rule: {c.heading}</summary>
          <span className="mt-1 block text-soft">{c.body}</span>
        </details>
      ))}
    </Bubble>
  );
}

function Bubble({ from, at, children }: { from: "bot" | "shopper"; at?: string; children: React.ReactNode }) {
  const mine = from === "shopper";
  return (
    <div className={`flex flex-col ${mine ? "items-end" : "items-start"}`}>
      <div className={`max-w-[88%] rounded-2xl px-3.5 py-2.5 break-words whitespace-pre-line ${mine ? "rounded-br-sm bg-accent" : "rounded-bl-sm bg-page"}`}>
        <span className="sr-only">{mine ? "Shopper: " : "Assistant: "}</span>{children}
      </div>
      {at && <time dateTime={at} className="mt-1 px-1 text-[13px] text-soft">{clock(at)}</time>}
    </div>
  );
}

const Notice = ({ children }: { children: React.ReactNode }) => (
  <p role="status" className="mx-auto max-w-[95%] text-center text-[14px] text-soft">{children}</p>
);

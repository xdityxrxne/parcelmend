"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, site } from "./api";
import type { Step } from "./types";

export interface Ticket {
  customer: string;
  message: string;
}

export interface Playback {
  ticket: Ticket;
  mode: "live" | "replay";
  runId: string | null;
  scenario: string | null;
  replay: { why: string; recordedAt: string; engine: string } | null;
  at: string;
}

/** One message and everything the assistant did about it. */
export interface Exchange {
  playback: Playback;
  steps: Step[];
}

const PACE_MS = 500; // steps can finish faster than anyone can read, so show them one at a time

export const FINAL = ["reply", "escalation", "error"];

/** Starts a run and reveals its steps at a readable pace. Timings shown on each step stay real. */
export function useRun() {
  const [playback, setPlayback] = useState<Playback | null>(null);
  const [steps, setSteps] = useState<Step[]>([]);
  const [queue, setQueue] = useState<Step[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  const [lost, setLost] = useState(false);
  const source = useRef<EventSource | null>(null);
  const seen = useRef(new Set<number>());

  useEffect(() => () => source.current?.close(), []);

  useEffect(() => {
    const next = queue[0];
    if (!next) return;
    const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const timer = setTimeout(
      () => {
        setSteps((s) => (s.some((x) => x.seq === next.seq) ? s : [...s, next]));
        // Remove this step, not "the first one": two timers can fire around the same update
        setQueue((q) => q.filter((x) => x.seq !== next.seq));
      },
      calm || steps.length === 0 || next.data.call ? 0 : PACE_MS,
    );
    return () => clearTimeout(timer);
  }, [queue, steps.length]);

  /** Follow a run. The browser resumes dropped streams itself, but gives up when a reconnect is refused. */
  const listen = useCallback((runId: string) => {
    source.current?.close();
    setLost(false);
    let last: Step | null = null;
    const open = (attempt: number) => {
      const events = new EventSource(`/api/runs/${runId}/events`);
      source.current = events;
      events.addEventListener("step", (e) => {
        const step = JSON.parse(e.data) as Step;
        attempt = 0;
        if (seen.current.has(step.seq)) return;
        seen.current.add(step.seq);
        last = step;
        setQueue((q) => [...q, step]);
      });
      events.addEventListener("end", () => {
        events.close();
        // A paused run ends its stream after a while. The page reconnects when someone decides.
        if (last && !FINAL.includes(last.kind) && !(last.kind === "approval" && last.tone === "hold")) setLost(true);
      });
      events.addEventListener("error", () => {
        if (events.readyState !== EventSource.CLOSED || source.current !== events) return;
        if (attempt >= 4) {
          setLost(true);
          return;
        }
        setTimeout(() => source.current === events && open(attempt + 1), 1000 * 2 ** attempt);
      });
    };
    open(0);
  }, []);

  const playRecording = useCallback(async (ticket: Ticket, scenario: string, why: string) => {
    const recording = await site.replay(scenario);
    setSteps([]);
    setError(null);
    setPlayback({
      ticket, mode: "replay", runId: null, scenario, at: recording.recorded_at,
      replay: { why, recordedAt: recording.recorded_at, engine: recording.engine },
    });
    setQueue(recording.events);
  }, []);

  const start = useCallback(
    async (ticket: Ticket, body: { scenario?: string; customer_id?: string; message?: string }, early?: { up: Promise<boolean>; why: string }) => {
      source.current?.close();
      setStarting(true);
      setError(null);
      setLost(false);
      setSteps([]);
      setQueue([]);
      // The message shows up at once, before the server has answered
      const sent: Playback = { ticket, mode: "live", runId: null, replay: null, scenario: body.scenario ?? null, at: new Date().toISOString() };
      setPlayback(sent);
      try {
        // Clicked before the server had answered: find out first whether it is awake
        if (early && body.scenario && !(await early.up)) {
          await playRecording(ticket, body.scenario, early.why);
          return;
        }
        const run = await api.start(body);
        if (run.mode === "replay") {
          await playRecording(ticket, run.scenario, run.why);
          return;
        }
        setPlayback({ ...sent, runId: run.run_id });
        seen.current = new Set();
        listen(run.run_id);
      } catch (e) {
        setError((e as Error).message);
      } finally {
        setStarting(false);
      }
    },
    [listen, playRecording],
  );

  const clear = useCallback(() => {
    source.current?.close();
    source.current = null;
    setLost(false);
    setPlayback(null);
    setSteps([]);
    setQueue([]);
    setError(null);
  }, []);

  const last = steps.at(-1);
  const finished = last !== undefined && FINAL.includes(last.kind);
  const waiting = playback?.mode === "live" && queue.length === 0 && last?.kind === "approval" && last.tone === "hold";
  return { playback, steps, error, starting, finished, waiting, busy: starting || (playback !== null && !finished && !waiting && !lost && !error), lost, start, clear, playRecording, listen };
}

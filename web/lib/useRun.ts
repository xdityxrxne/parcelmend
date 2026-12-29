"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";
import type { Step } from "./types";

export interface Ticket {
  customer: string;
  message: string;
}

export interface Playback {
  ticket: Ticket;
  mode: "live" | "replay";
  runId: string | null;
  replay: { why: string; recordedAt: string; engine: string } | null;
}

const PACE_MS = 500; // steps can finish faster than anyone can read, so show them one at a time

const FINAL = ["reply", "escalation", "error"];

/** Starts a run and reveals its steps at a readable pace. Timings shown on each step stay real. */
export function useRun() {
  const [playback, setPlayback] = useState<Playback | null>(null);
  const [steps, setSteps] = useState<Step[]>([]);
  const [queue, setQueue] = useState<Step[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  const source = useRef<EventSource | null>(null);

  useEffect(() => () => source.current?.close(), []);

  useEffect(() => {
    const next = queue[0];
    if (!next) return;
    const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const timer = setTimeout(
      () => {
        setSteps((s) => (s.some((x) => x.seq === next.seq) ? s : [...s, next]));
        setQueue((q) => q.slice(1));
      },
      calm || steps.length === 0 || next.data.call ? 0 : PACE_MS,
    );
    return () => clearTimeout(timer);
  }, [queue, steps.length]);

  const start = useCallback(
    async (ticket: Ticket, body: { scenario?: string; customer_id?: string; message?: string }) => {
      source.current?.close();
      setStarting(true);
      setError(null);
      setSteps([]);
      setQueue([]);
      try {
        const run = await api.start(body);
        if (run.mode === "replay") {
          const recording = await api.replay(run.scenario);
          setPlayback({
            ticket, mode: "replay", runId: null,
            replay: { why: run.why, recordedAt: recording.recorded_at, engine: recording.engine },
          });
          setQueue(recording.events);
          return;
        }
        setPlayback({ ticket, mode: "live", runId: run.run_id, replay: null });
        const events = new EventSource(`/api/runs/${run.run_id}/events`);
        source.current = events;
        events.addEventListener("step", (e) => setQueue((q) => [...q, JSON.parse(e.data) as Step]));
        events.addEventListener("end", () => events.close());
      } catch (e) {
        setPlayback(null);
        setError((e as Error).message);
      } finally {
        setStarting(false);
      }
    },
    [],
  );

  const clear = useCallback(() => {
    source.current?.close();
    setPlayback(null);
    setSteps([]);
    setQueue([]);
    setError(null);
  }, []);

  const last = steps.at(-1);
  const finished = last !== undefined && FINAL.includes(last.kind);
  const waiting = playback?.mode === "live" && queue.length === 0 && last?.kind === "approval" && last.tone === "hold";
  return { playback, steps, error, starting, finished, waiting, busy: starting || (playback !== null && !finished && !waiting), start, clear };
}

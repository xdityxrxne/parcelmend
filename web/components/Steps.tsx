"use client";

import { duration } from "@/lib/api";
import type { Step } from "@/lib/types";
import { Mark } from "./bits";

export function Steps({ steps, technical, live }: { steps: Step[]; technical: boolean; live?: boolean }) {
  // In plain English the result of a step says enough. The choice behind it is a technical detail.
  const shown = technical ? steps : steps.filter((s) => !(s.kind === "step" && s.data.call));
  return (
    <ol className="divide-y divide-rule" aria-live={live ? "polite" : undefined} aria-label="What the agent did">
      {shown.map((s) => (
        <li key={s.seq} className={`flex gap-3 py-2.5 ${live ? "printing" : ""}`}>
          <Mark tone={s.tone} />
          <div className="min-w-0 flex-1">
            <p className="font-semibold">{s.title}</p>
            {s.detail && s.kind !== "reply" && <p className="text-[16px] text-soft">{s.detail}</p>}
            {technical && <Technical step={s} />}
          </div>
          {technical && s.latency_ms > 0 && (
            <span className="pt-0.5 text-[15px] whitespace-nowrap text-soft tabular-nums">{duration(s.latency_ms)}</span>
          )}
        </li>
      ))}
    </ol>
  );
}

function Technical({ step }: { step: Step }) {
  if (Object.keys(step.data).length === 0) return null;
  return (
    <details className="mt-1.5">
      <summary className="w-fit py-1 text-[15px] font-semibold underline underline-offset-4">
        {step.kind === "tool" ? `Call: ${String(step.data.tool)}` : "Data"}
      </summary>
      <pre tabIndex={0} className="mt-1 max-h-72 overflow-auto border-2 border-rule p-3 font-mono text-[13px] leading-snug whitespace-pre-wrap break-words">
        {JSON.stringify(step.data, null, 2)}
      </pre>
    </details>
  );
}

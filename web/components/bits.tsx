import type { Run, Tone } from "@/lib/types";

export function Problem({ children, retry }: { children: React.ReactNode; retry?: () => void }) {
  return (
    <div role="alert" className="panel border-ink p-4">
      <p className="flex gap-2.5 font-semibold"><Mark tone="stop" />{children}</p>
      {retry && <button className="btn-plain mt-3" onClick={retry}>Try again</button>}
    </div>
  );
}

/** Each tone has its own mark, so nothing depends on colour. */
export function Mark({ tone }: { tone: Tone }) {
  const look = {
    neutral: ["border-soft bg-panel", null],
    good: ["border-ink bg-ink text-panel", "M3 7.500 6 10.500 11.500 4"],
    hold: ["border-ink bg-accent", "M5 3.500v7M9 3.500v7"],
    stop: ["border-ink bg-panel", "M4 4l6 6M10 4l-6 6"],
  }[tone] as [string, string | null];
  return (
    <span className={`mt-[3px] grid size-[18px] shrink-0 place-items-center rounded-full border ${look[0]}`} aria-hidden>
      {look[1] && (
        <svg viewBox="0 0 14 14" className="size-3" fill="none" stroke="currentColor" strokeWidth="2"><path d={look[1]} /></svg>
      )}
    </span>
  );
}

export const OUTCOME: Record<string, [string, Tone]> = {
  running: ["Working", "neutral"],
  waiting: ["On hold", "hold"],
  refunded: ["Refunded", "good"],
  replaced: ["Replaced", "good"],
  answered: ["Answered", "good"],
  declined: ["Declined", "stop"],
  escalated: ["With a person", "hold"],
  failed: ["Stopped", "stop"],
};

export const outcomeOf = (run: Run) => OUTCOME[run.outcome ?? run.status] ?? OUTCOME.running!;

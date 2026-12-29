import type { Run, Tone } from "@/lib/types";

export function Problem({ children, retry }: { children: React.ReactNode; retry?: () => void }) {
  return (
    <div role="alert" className="slip border-stop p-4">
      <p className="font-semibold text-stop">{children}</p>
      {retry && <button className="btn-plain mt-3" onClick={retry}>Try again</button>}
    </div>
  );
}

/** Colour is never the only signal: each tone also has its own mark. */
export function Mark({ tone }: { tone: Tone }) {
  const look = {
    neutral: ["border-ink bg-label", null],
    good: ["border-go bg-go text-label", "M3 7.500 6 10.500 11.500 4"],
    hold: ["border-ink bg-sticker", "M5 3.500v7M9 3.500v7"],
    stop: ["border-stop bg-stop text-label", "M4 4l6 6M10 4l-6 6"],
  }[tone] as [string, string | null];
  return (
    <span className={`mt-1 grid size-[18px] shrink-0 place-items-center border-2 ${look[0]}`} aria-hidden>
      {look[1] && (
        <svg viewBox="0 0 14 14" className="size-3.5" fill="none" stroke="currentColor" strokeWidth="2.4"><path d={look[1]} /></svg>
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

/** Bars drawn from the run id, so every ticket has its own. */
export function Barcode({ value }: { value: string }) {
  const digits = [...value.replace(/[^0-9a-f]/gi, "")].slice(0, 26).map((c) => parseInt(c, 16));
  const bars = digits.reduce<{ x: number; w: number }[]>((all, d) => {
    const last = all.at(-1);
    return [...all, { x: last ? last.x + last.w + 1.5 + (d >> 2) : 0, w: 1 + (d & 3) }];
  }, []);
  const end = bars.at(-1);
  return (
    <svg viewBox={`0 0 ${end ? end.x + end.w : 1} 30`} preserveAspectRatio="none" className="h-9 w-40" aria-hidden>
      {bars.map((b) => <rect key={b.x} x={b.x} width={b.w} height="30" />)}
    </svg>
  );
}

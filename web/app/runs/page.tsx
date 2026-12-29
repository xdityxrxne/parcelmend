"use client";

import Link from "next/link";
import { Mark, outcomeOf, Problem } from "@/components/bits";
import { api, cost, duration, when } from "@/lib/api";
import { useData } from "@/lib/useData";

export default function Runs() {
  const { data, error, refresh } = useData(api.runs);
  return (
    <>
      <h1 className="text-5xl font-extrabold sm:text-6xl">Run history</h1>
      <p className="mt-2 max-w-[60ch] text-lg">Every ticket you&apos;ve sent, with each step, tool call, time and cost. Only you can see these.</p>
      {error && <div className="mt-6"><Problem retry={refresh}>{error}</Problem></div>}
      {data?.length === 0 && (
        <div className="mt-6 border-2 border-dashed border-ink p-8">
          <p className="font-label text-3xl leading-tight font-semibold">No runs yet</p>
          <p className="mt-1"><Link href="/" className="font-semibold underline underline-offset-4">Pick a scenario</Link> and it will show up here.</p>
        </div>
      )}
      {data && data.length > 0 && (
        <ul className="slip mt-6 divide-y divide-rule">
          {data.map((r) => {
            const [word, tone] = outcomeOf(r);
            return (
              <li key={r.id}>
                <Link href={`/runs/${r.id}`} className="grid gap-x-6 gap-y-1 p-4 hover:bg-sticker focus-visible:outline-offset-[-5px] md:grid-cols-[11rem_1fr_auto] md:items-center">
                  <span className="flex gap-2.5 font-label text-xl font-bold"><Mark tone={tone} />{word}</span>
                  <span className="line-clamp-2 md:line-clamp-1">{r.message}</span>
                  <span className="text-[16px] text-soft tabular-nums">{duration(r.active_ms)}, {cost(r.cost_usd)}, {when(r.created_at)}</span>
                </Link>
              </li>
            );
          })}
        </ul>
      )}
    </>
  );
}

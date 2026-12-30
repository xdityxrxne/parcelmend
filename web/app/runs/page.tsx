"use client";

import Link from "next/link";
import { Mark, outcomeOf, Problem } from "@/components/bits";
import { api, cost, duration, when } from "@/lib/api";
import { useData } from "@/lib/useData";

export default function Runs() {
  const { data, error, refresh } = useData(api.runs);
  return (
    <>
      <h1>History</h1>
      <p className="mt-2 max-w-[60ch]">Every message you&apos;ve sent, with each step the assistant took, the time and the cost. Only you can see these.</p>
      {error && <div className="mt-6"><Problem retry={refresh}>{error}</Problem></div>}
      {data?.length === 0 && (
        <div className="mt-6 panel p-8">
          <p className="text-lg font-semibold">Nothing here yet</p>
          <p className="mt-1"><Link href="/" className="link">Send a message in the chat</Link> and it will show up here.</p>
        </div>
      )}
      {data && data.length > 0 && (
        <ul className="panel mt-6 divide-y divide-rule">
          {data.map((r) => {
            const [word, tone] = outcomeOf(r);
            return (
              <li key={r.id}>
                <Link href={`/runs/${r.id}`} className="grid gap-x-6 gap-y-1 p-4 hover:bg-page focus-visible:outline-offset-[-5px] md:grid-cols-[11rem_1fr_auto] md:items-center">
                  <span className="flex gap-2.5 font-semibold"><Mark tone={tone} />{word}</span>
                  <span className="line-clamp-2 md:line-clamp-1">{r.message}</span>
                  <span className="text-[15px] text-soft tabular-nums">{duration(r.active_ms)}, {cost(r.cost_usd)}, {when(r.created_at)}</span>
                </Link>
              </li>
            );
          })}
        </ul>
      )}
    </>
  );
}

"use client";

import Link from "next/link";
import { use, useCallback, useState } from "react";
import { Mark, outcomeOf, Problem } from "@/components/bits";
import { Handover, Reply } from "@/components/Reply";
import { Steps } from "@/components/Steps";
import { api, cost, duration, when } from "@/lib/api";
import { useData } from "@/lib/useData";

export default function RunPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { data: run, error, refresh } = useData(useCallback(() => api.run(id), [id]));
  const [technical, setTechnical] = useState(true);
  if (error) return <Problem retry={refresh}>{error}</Problem>;
  if (!run) return null;
  const [word, tone] = outcomeOf(run);
  const facts = [
    ["Working time", duration(run.active_ms)],
    ["Model fees", cost(run.cost_usd)],
    ["Tokens", `${run.tokens_in.toLocaleString("en-US")} in, ${run.tokens_out.toLocaleString("en-US")} out`],
    ["Decisions", String(run.steps)],
    ["Engine", run.engine],
    ["Started", when(run.created_at)],
  ];
  return (
    <>
      <Link href="/runs" className="inline-block py-1 font-semibold underline underline-offset-4">All runs</Link>
      <h1 className="mt-2 flex items-center gap-3 text-5xl font-extrabold sm:text-6xl"><Mark tone={tone} />{word}</h1>
      <p className="mt-3 max-w-[70ch] text-lg break-words">{run.message}</p>
      <dl className="mt-5 grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-3 lg:grid-cols-6">
        {facts.map(([k, v]) => <div key={k}><dt className="text-[16px] text-soft">{k}</dt><dd className="font-semibold tabular-nums">{v}</dd></div>)}
      </dl>
      <article className="slip mt-6">
        <div className="flex items-center justify-between gap-4 border-b-2 border-ink px-4 py-1 sm:px-5">
          <h2 className="text-2xl">Steps</h2>
          <label className="flex min-h-11 items-center gap-2.5 font-semibold">
            <input type="checkbox" className="size-5 accent-black" checked={technical} onChange={(e) => setTechnical(e.target.checked)} />Technical details
          </label>
        </div>
        <div className="px-4 py-1 sm:px-5"><Steps steps={run.events ?? []} technical={technical} /></div>
        {run.escalation && <Handover summary={run.escalation} />}
        {run.reply && <Reply to="the customer" body={run.reply} citations={run.citations} />}
      </article>
    </>
  );
}

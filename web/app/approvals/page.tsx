"use client";

import Link from "next/link";
import { ApprovalForm } from "@/components/ApprovalForm";
import { Problem } from "@/components/bits";
import { api, dollars, when } from "@/lib/api";
import { useData } from "@/lib/useData";
import type { Approval } from "@/lib/types";

export default function Approvals() {
  const { data, error, refresh } = useData(api.approvals);
  const waiting = data?.filter((a) => a.status === "pending") ?? [];
  const decided = data?.filter((a) => a.status !== "pending") ?? [];
  return (
    <>
      <h1 className="text-5xl font-extrabold sm:text-6xl">Approvals</h1>
      <p className="mt-2 max-w-[60ch] text-lg">The agent stops here when money is above the limit, the rules need an exception, or it isn&apos;t sure. It picks up where it left off once you decide.</p>
      {error && <div className="mt-6"><Problem retry={refresh}>{error}</Problem></div>}
      {data && waiting.length === 0 && (
        <div className="mt-6 border-2 border-dashed border-ink p-8">
          <p className="font-label text-3xl leading-tight font-semibold">Nothing is waiting for you</p>
          <p className="mt-1">Run the <Link href="/" className="font-semibold underline underline-offset-4">refund above the limit</Link> scenario to see one arrive.</p>
        </div>
      )}
      <ul className="mt-6 grid gap-6">
        {waiting.map((a) => <li key={a.id}><Waiting a={a} onDecided={refresh} /></li>)}
      </ul>
      {decided.length > 0 && (
        <section className="mt-10">
          <h2 className="text-3xl">Decided</h2>
          <ul className="slip mt-3 divide-y divide-rule">
            {decided.map((a) => (
              <li key={a.id} className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1 p-4">
                <span><strong>{a.status === "approved" ? "Approved" : "Declined"}</strong> {what(a)} for {a.customer}{a.note && `: ${a.note}`}</span>
                <Link href={`/runs/${a.run_id}`} className="py-1 font-semibold underline underline-offset-4">See the run</Link>
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}

const what = (a: Approval) =>
  a.kind === "refund" ? `a ${dollars(a.status === "approved" ? (a.decided_amount_cents ?? a.amount_cents ?? 0) : (a.amount_cents ?? 0))} refund`
    : a.kind === "replacement" ? "a replacement" : "a reply";

function Waiting({ a, onDecided }: { a: Approval; onDecided: () => void }) {
  return (
    <article className="slip grid lg:grid-cols-2">
      <div className="p-4 sm:p-5">
        <p className="text-[16px] text-soft">{a.customer}, {when(a.created_at)}{a.order_no && `, order ${a.order_no}`}</p>
        <p className="mt-1 max-w-[62ch] break-words">{a.message}</p>
        <h3 className="mt-5 text-2xl">What the agent found</h3>
        <ul className="mt-1.5 divide-y divide-rule">
          {a.evidence.map((e, i) => (
            <li key={i} className="py-2"><p className="font-semibold">{e.title}</p>{e.detail && <p className="text-[16px] text-soft">{e.detail}</p>}</li>
          ))}
        </ul>
        <Link href={`/runs/${a.run_id}`} className="mt-2 inline-block py-1 font-semibold underline underline-offset-4">See every step</Link>
      </div>
      <div className="border-t-2 border-ink bg-sticker lg:border-t-0 lg:border-l-2"><ApprovalForm request={a} onDecided={onDecided} /></div>
    </article>
  );
}

import type { Passage, Run } from "@/lib/types";

export function Reply({ to, body, citations }: { to: string; body: string; citations: Passage[] }) {
  return (
    <section id="reply" aria-label="Reply to the customer" className="border-t-2 border-ink p-4 sm:p-5">
      <h3 className="text-2xl">Reply to {to}</h3>
      <p className="mt-2 max-w-[62ch] whitespace-pre-line">{body}</p>
      {citations.length > 0 && (
        <div className="mt-3">
          <p className="text-[16px] font-semibold">Handbook rules it relied on</p>
          {citations.map((c) => (
            <details key={c.id} className="mt-1">
              <summary className="w-fit py-1 underline underline-offset-4">{c.title}: {c.heading}</summary>
              <p className="max-w-[62ch] border-l-4 border-ink py-1 pl-3 text-[16px]">{c.body}</p>
            </details>
          ))}
        </div>
      )}
    </section>
  );
}

export function Handover({ summary }: { summary: NonNullable<Run["escalation"]> }) {
  const rows = [
    ["Why", summary.why],
    ["Customer wants", summary.request],
    ["Already checked", summary.found?.join(". ")],
    ["Next", summary.next],
  ].filter((r): r is [string, string] => Boolean(r[1]));
  return (
    <section aria-label="Handover note" className="border-t-2 border-ink bg-sticker p-4 sm:p-5">
      <h3 className="text-2xl">Note for the team member</h3>
      <dl className="mt-2 grid gap-x-6 gap-y-1 sm:grid-cols-[auto_1fr]">
        {rows.map(([k, v]) => (
          <div key={k} className="contents">
            <dt className="font-semibold">{k}</dt>
            <dd className="mb-1.5 sm:mb-0">{v}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

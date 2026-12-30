"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useData } from "@/lib/useData";
import { AUTHOR, REPO } from "@/lib/site";
import { useServerUp } from "@/lib/useServerUp";

const PAGES = [
  ["/", "Customer chat"],
  ["/approvals", "Approvals"],
  ["/runs", "History"],
  ["/results", "Results"],
] as const;

export function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const { data: status, refresh } = useData(api.status);
  useServerUp(refresh);
  const waiting = useWaiting(path);
  return (
    <div className="flex min-h-dvh flex-col">
      <a href="#main" className="sr-only focus:not-sr-only focus:px-4 focus:py-2">Skip to content</a>
      <header className="border-b border-rule bg-panel">
        <div className="mx-auto flex max-w-[1320px] items-center justify-between gap-x-6 px-4 sm:px-6">
          <Link href="/" className="hidden py-2 text-lg font-bold sm:block">Parcelmend</Link>
          <nav aria-label="Pages" className="-mx-2 flex max-w-[calc(100%+1rem)] overflow-x-auto sm:mx-0">
            {PAGES.map(([href, name]) => {
              const here = href === "/" ? path === "/" : path.startsWith(href);
              return (
                <Link
                  key={href}
                  href={href}
                  aria-current={here ? "page" : undefined}
                  className={`flex min-h-12 items-center border-b-2 px-2.5 text-[15px] whitespace-nowrap focus-visible:outline-offset-[-3px] sm:px-3 ${here ? "border-ink font-semibold" : "border-transparent text-soft hover:text-ink"}`}
                >
                  {name}
                  {href === "/approvals" && waiting > 0 && (
                    <span className="ml-1.5 rounded-full bg-accent px-2 text-sm font-semibold text-ink" aria-label={`${waiting} waiting`}>{waiting}</span>
                  )}
                </Link>
              );
            })}
          </nav>
        </div>
      </header>
      <main id="main" className="mx-auto w-full max-w-[1320px] flex-1 px-4 py-4 sm:px-6">{children}</main>
      <footer className="mx-auto w-full max-w-[1320px] px-4 py-4 text-[15px] text-soft sm:px-6">
        <p>
          Larkmoor Home is a made-up shop. Its customers, orders and payments are simulated, and no real money moves.
          {status && ` Engine: ${status.engine}.`}
        </p>
        <p className="mt-1">
          Parcelmend is an agentic AI customer support chatbot by <a className="link" href={AUTHOR}>Aditya Rane</a>. <a className="link" href={REPO}>See the code on GitHub</a>.
        </p>
      </footer>
    </div>
  );
}

/** How many approvals wait. Checked on every page change and whenever a decision or a pause is announced. */
function useWaiting(path: string) {
  const [count, setCount] = useState(0);
  useEffect(() => {
    let on = true;
    const check = () => api.shop().then((s) => on && setCount(s.waiting_approvals), () => {});
    void check();
    window.addEventListener("approvals-changed", check);
    return () => {
      on = false;
      window.removeEventListener("approvals-changed", check);
    };
  }, [path]);
  return count;
}

"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { api } from "@/lib/api";
import { useData } from "@/lib/useData";

const PAGES = [
  ["/", "Live demo"],
  ["/approvals", "Approvals"],
  ["/runs", "Run history"],
  ["/results", "Results"],
] as const;

export function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const { data: status } = useData(api.status);
  return (
    <div className="mx-auto flex min-h-dvh max-w-[1240px] flex-col px-4 sm:px-6">
      <a href="#main" className="sr-only focus:not-sr-only focus:py-2">Skip to content</a>
      <header className="flex flex-wrap items-end justify-between gap-x-8 gap-y-2 border-b-2 border-ink pt-4">
        <Link href="/" className="pb-2 font-label text-3xl leading-none font-extrabold">Parcelmend</Link>
        <nav aria-label="Pages" className="-mx-2 flex max-w-[calc(100%+1rem)] overflow-x-auto sm:mx-0 sm:gap-1">
          {PAGES.map(([href, name]) => {
            const here = href === "/" ? path === "/" : path.startsWith(href);
            return (
              <Link
                key={href}
                href={href}
                aria-current={here ? "page" : undefined}
                className={`flex min-h-11 items-center px-2 font-semibold whitespace-nowrap sm:px-3 ${here ? "bg-ink text-label" : "hover:bg-mail-deep"}`}
              >
                {name}
              </Link>
            );
          })}
        </nav>
      </header>
      <main id="main" className="flex-1 py-6 sm:py-9">{children}</main>
      <footer className="border-t-2 border-ink py-4 text-[15px] text-soft">
        <p>
          Larkmoor Home is a made-up shop. Its customers, orders and payments are simulated, and no real money moves.
          {status && ` Engine: ${status.engine}.`}
        </p>
      </footer>
    </div>
  );
}

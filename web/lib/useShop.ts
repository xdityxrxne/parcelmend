"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, site } from "./api";
import type { Shop } from "./types";

const PATIENCE_MS = 2500;
const RETRY_MS = 4000;

/**
 * The visitor's shop. Until the API answers, the copy bundled with the site stands in, so the page is
 * usable at once. "connecting" lasts a moment; "waking" means the server was asleep.
 */
export function useShop() {
  const [shop, setShop] = useState<Shop | null>(null);
  const [state, setState] = useState<"connecting" | "waking" | "up">("connecting");
  const [error, setError] = useState<string | null>(null);
  const waiters = useRef<((up: boolean) => void)[]>([]);

  const refresh = useCallback(async () => {
    setShop(await api.shop());
    setState("up");
    window.dispatchEvent(new Event("server-up"));
    setError(null);
  }, []);

  useEffect(() => {
    if (state === "connecting") return;
    waiters.current.splice(0).forEach((tell) => tell(state === "up"));
  }, [state]);

  /** Whether the server is up, once that is known: at most PATIENCE_MS after the page opened. */
  const answered = useCallback(() => new Promise<boolean>((tell) => waiters.current.push(tell)), []);

  useEffect(() => {
    let on = true;
    let retry: ReturnType<typeof setTimeout>;
    const slow = setTimeout(() => setState((s) => (s === "connecting" ? "waking" : s)), PATIENCE_MS);
    site.shop().then((copy) => on && setShop((s) => s ?? copy), () => {});
    const attempt = () =>
      refresh().catch((e: unknown) => {
        if (!on) return;
        if (e instanceof ApiError && e.explained && e.status < 500) return setError(e.message); // it is up and said no
        setState("waking");
        retry = setTimeout(attempt, RETRY_MS);
      });
    void attempt();
    return () => {
      on = false;
      clearTimeout(slow);
      clearTimeout(retry);
    };
  }, [refresh]);

  return { shop, state, answered, error, refresh: () => refresh().catch((e: Error) => setError(e.message)) };
}

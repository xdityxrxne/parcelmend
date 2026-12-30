"use client";

import { useCallback, useEffect, useState } from "react";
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

  const refresh = useCallback(async () => {
    setShop(await api.shop());
    setState("up");
    window.dispatchEvent(new Event("server-up"));
    setError(null);
  }, []);

  useEffect(() => {
    let on = true;
    let retry: ReturnType<typeof setTimeout>;
    const slow = setTimeout(() => setState((s) => (s === "connecting" ? "waking" : s)), PATIENCE_MS);
    site.shop().then((copy) => on && setShop((s) => s ?? copy), () => {});
    const attempt = () =>
      refresh().catch((e: unknown) => {
        if (!on) return;
        const code = e instanceof ApiError ? e.status : 0;
        if (code >= 400 && code < 500) return setError((e as Error).message); // the server is up and said no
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

  return { shop, state, error, refresh: () => refresh().catch((e: Error) => setError(e.message)) };
}

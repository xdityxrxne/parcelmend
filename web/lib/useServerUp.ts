"use client";

import { useEffect } from "react";

/** Run something again once a sleeping server has answered. */
export function useServerUp(run: () => void) {
  useEffect(() => {
    window.addEventListener("server-up", run);
    return () => window.removeEventListener("server-up", run);
  }, [run]);
}

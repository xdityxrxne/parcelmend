"use client";

import { useCallback, useEffect, useState } from "react";

/** Load once, with a manual refresh. Keeps the old data on screen while refreshing. */
export function useData<T>(load: () => Promise<T>) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(
    () =>
      load().then(
        (d) => {
          setData(d);
          setError(null);
        },
        (e: Error) => setError(e.message),
      ),
    [load],
  );

  useEffect(() => {
    void refresh();
  }, [refresh]);

  return { data, error, refresh };
}

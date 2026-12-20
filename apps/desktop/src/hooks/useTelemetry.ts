import { useEffect, useRef, useState } from "react";
import { monitor } from "../services/api";
import type { Telemetry } from "../types";

/**
 * Poll model telemetry. `since` (ms epoch) makes `context.peak` cover a running turn,
 * so the turn's context fill is right even if a poll misses the busiest moment.
 */
export function useTelemetry(intervalMs: number, since?: number) {
  const [data, setData] = useState<Telemetry | null>(null);
  const sinceRef = useRef(since);
  sinceRef.current = since;

  useEffect(() => {
    let alive = true;
    const tick = () =>
      monitor.telemetry(sinceRef.current ? sinceRef.current / 1000 : undefined).then(
        (t) => alive && setData(t),
        () => alive && setData(null),
      );
    tick();
    const id = setInterval(tick, intervalMs);
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, [intervalMs]);

  return data;
}

export const fmtTokens = (n: number | null | undefined) =>
  n == null ? "–" : n >= 1000 ? `${(n / 1000).toFixed(n >= 10000 ? 0 : 1)}k` : String(n);
export const fmtSpeed = (n: number | null | undefined) => (n == null ? "–" : n.toFixed(1));
export const fmtGb = (mb: number) => (mb / 1024).toFixed(1);

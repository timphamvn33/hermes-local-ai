import { useEffect, useState } from "react";
import { api } from "../services/api";
import type { Health } from "../types";

/** Poll backend/Hermes/model-server health every few seconds. */
export function useHealth(intervalMs = 5000) {
  const [health, setHealth] = useState<Health | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    const tick = () =>
      api.health().then(
        (h) => alive && (setHealth(h), setError(null)),
        (e: Error) => alive && (setHealth(null), setError(e.message)),
      );
    tick();
    const id = setInterval(tick, intervalMs);
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, [intervalMs]);

  return { health, error };
}

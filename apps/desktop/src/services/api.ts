import type { Health, RunEvent } from "../types";

const BASE = "/api";

async function json<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      if (body?.detail) detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      /* keep status text */
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

const post = (path: string, body: unknown) =>
  fetch(BASE + path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

export const api = {
  health: () => fetch(`${BASE}/health`).then((r) => json<Health>(r)),
  createRun: (input: string, sessionId?: string) =>
    post("/runs", sessionId ? { input, session_id: sessionId } : { input }).then((r) =>
      json<{ run_id: string; session_id: string }>(r),
    ),
  stopRun: (runId: string) => post(`/runs/${runId}/stop`, {}).then((r) => json<unknown>(r)),
  approve: (runId: string, choice: string, requestId?: string, generation?: number) =>
    post(`/runs/${runId}/approval`, {
      choice,
      ...(requestId ? { request_id: requestId } : {}),
      ...(generation !== undefined ? { execution_generation: generation } : {}),
    }).then((r) => json<unknown>(r)),
};

const TERMINAL = /^run\.(completed|failed|cancelled|interrupted)$/;

/**
 * Follow a run's SSE stream until a terminal event arrives. Reconnects with
 * Last-Event-ID if the connection drops, so no events are lost or repeated.
 */
export async function followRun(runId: string, onEvent: (ev: RunEvent) => void, signal: AbortSignal) {
  let lastId: string | undefined;
  let retries = 0;
  while (!signal.aborted) {
    let finished = false;
    try {
      const res = await fetch(`${BASE}/runs/${runId}/events`, {
        headers: lastId ? { "Last-Event-ID": lastId } : {},
        signal,
      });
      if (!res.ok || !res.body) throw new Error(`event stream ${res.status}`);
      const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
      let buf = "";
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buf += value.replace(/\r\n/g, "\n");
        let cut: number;
        while ((cut = buf.indexOf("\n\n")) >= 0) {
          const frame = buf.slice(0, cut);
          buf = buf.slice(cut + 2);
          let data = "";
          for (const line of frame.split("\n")) {
            if (line.startsWith("id:")) lastId = line.slice(3).trim();
            else if (line.startsWith("data:")) data += line.slice(5).trimStart();
          }
          if (!data) continue;
          const ev = JSON.parse(data) as RunEvent;
          if (typeof ev.seq === "number") lastId = String(ev.seq);
          onEvent(ev);
          if (TERMINAL.test(ev.event)) finished = true;
        }
      }
      retries = 0;
    } catch (err) {
      if (signal.aborted) return;
      if (++retries > 5) throw err;
    }
    if (finished) return;
    await new Promise((r) => setTimeout(r, Math.min(500 * 2 ** retries, 5000)));
  }
}

import type { Warmup } from "../../types";

const LABEL: Record<Warmup["state"], string> = {
  idle: "Not warmed up yet",
  waiting: "Waiting for Hermes…",
  warming: "Warming up the model…",
  ready: "Ready",
  failed: "Warm-up failed",
};

/** Warm-up state + how many tokens Hermes sends with every message (the prompt overhead). */
export function PromptMeter({ warmup, compact }: { warmup?: Warmup; compact?: boolean }) {
  if (!warmup) return null;
  const busy = warmup.state === "waiting" || warmup.state === "warming";
  const tokens = warmup.prompt_tokens;
  return (
    <span className={`prompt-meter meter-${warmup.state}`} title={warmup.error ?? undefined}>
      {busy ? <span className="spinner" /> : <span className={`dot dot-${warmup.state === "ready" ? "ok" : warmup.state === "failed" ? "down" : "idle"}`} />}
      {LABEL[warmup.state]}
      {tokens != null && (
        <span className="meter-tokens">
          {compact ? "" : " · "}
          {!compact && "prompt overhead "}
          <b>{tokens.toLocaleString()}</b> tokens{busy ? " (re-measuring)" : ""}
        </span>
      )}
    </span>
  );
}

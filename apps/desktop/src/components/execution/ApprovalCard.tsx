import { useState } from "react";
import type { ApprovalPrompt } from "../../types";

const LABELS: Record<string, string> = {
  once: "Allow once",
  session: "Allow for this chat",
  always: "Always allow",
  deny: "Deny",
};

export function ApprovalCard({ prompt, onAnswer }: { prompt: ApprovalPrompt; onAnswer: (choice: string) => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const click = async (c: string) => {
    setBusy(true);
    setErr(null);
    try {
      await onAnswer(c);
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };
  const closed = Boolean(prompt.answered || prompt.settled);
  const title = prompt.answered
    ? `Answered: ${LABELS[prompt.answered] ?? prompt.answered}`
    : prompt.settled
      ? "Closed without an answer (timed out) — the action was blocked"
      : "Hermes wants to run this";
  return (
    <div className={`approval ${closed ? "approval-done" : ""}`} role="group" aria-label="Approval required">
      <div className="approval-title">{title}</div>
      {prompt.description && <div className="approval-desc">{prompt.description}</div>}
      {prompt.command && <pre className="approval-cmd">{prompt.command}</pre>}
      {!closed && (
        <div className="approval-actions">
          {prompt.choices.map((c) => (
            <button key={c} disabled={busy} className={c === "deny" ? "btn btn-danger" : c === "once" ? "btn btn-primary" : "btn"} onClick={() => click(c)}>
              {LABELS[c] ?? c}
            </button>
          ))}
        </div>
      )}
      {err && <div className="error-text">{err}</div>}
    </div>
  );
}

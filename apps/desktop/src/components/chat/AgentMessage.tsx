import { useEffect, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { AgentTurn } from "../../types";
import { ApprovalCard } from "../execution/ApprovalCard";
import { ToolTimeline } from "../execution/ToolTimeline";
import { Emblem } from "../shared/Emblem";

function Elapsed({ turn }: { turn: AgentTurn }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    if (turn.status !== "running") return;
    const id = setInterval(() => setNow(Date.now()), 250);
    return () => clearInterval(id);
  }, [turn.status]);
  const secs = ((turn.endedAt ?? now) - turn.startedAt) / 1000;
  return <>{secs.toFixed(1)}s</>;
}

interface Props {
  turn: AgentTurn;
  nCtx?: number;
  compacted?: boolean;
  onStop: () => void;
  onAnswer: (index: number, choice: string) => Promise<void>;
}

export function AgentMessage({ turn, nCtx, compacted, onStop, onAnswer }: Props) {
  const running = turn.status === "running";
  const waitingFirstToken = running && !turn.text && !turn.tools.length;
  return (
    <div className="msg msg-agent">
      <div className="avatar" aria-hidden><Emblem /></div>
      <div className="msg-body">
        {turn.reasoning && (
          <details className="reasoning">
            <summary>Reasoning</summary>
            <div>{turn.reasoning}</div>
          </details>
        )}
        <ToolTimeline steps={turn.tools} />
        {turn.approvals.map((p, i) => (
          <ApprovalCard key={i} prompt={p} onAnswer={(c) => onAnswer(i, c)} />
        ))}
        {waitingFirstToken && <div className="thinking"><span className="spinner" /> Thinking…</div>}
        {turn.text && (
          <div className="markdown">
            <ReactMarkdown remarkPlugins={[remarkGfm]}>{turn.text}</ReactMarkdown>
          </div>
        )}
        {turn.error && <div className="error-text">⚠ {turn.error}</div>}
        <div className="msg-meta">
          {running ? (
            <button className="btn btn-small" onClick={onStop}>■ Stop</button>
          ) : (
            <span className={`badge badge-${turn.status}`}>{turn.status}</span>
          )}
          <span><Elapsed turn={turn} /></span>
          {turn.usage?.total_tokens !== undefined && (
            <span title="input / output tokens">
              {turn.usage.input_tokens?.toLocaleString()} in · {turn.usage.output_tokens?.toLocaleString()} out
            </span>
          )}
          {turn.context != null && (
            <span title="Tokens in the model's context window for this chat (peak during this reply)">
              ctx {turn.context.toLocaleString()}{nCtx ? ` (${Math.round((turn.context / nCtx) * 100)}%)` : ""}
            </span>
          )}
          {compacted && <span className="tag" title="Hermes summarized older messages to free up the context window">context compacted</span>}
        </div>
      </div>
    </div>
  );
}

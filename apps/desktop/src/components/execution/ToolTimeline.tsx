import { useState } from "react";
import type { ToolStep } from "../../types";

function Step({ step }: { step: ToolStep }) {
  const [open, setOpen] = useState(false);
  const icon = step.status === "running" ? <span className="spinner" /> : step.status === "error" ? "✕" : "✓";
  return (
    <li className={`tool-step tool-${step.status}`}>
      <button className="tool-head" onClick={() => setOpen(!open)} aria-expanded={open}>
        <span className="tool-icon">{icon}</span>
        <span className="tool-name">{step.tool}</span>
        {step.preview && <span className="tool-preview">{step.preview}</span>}
        {step.duration !== undefined && <span className="tool-dur">{step.duration.toFixed(1)}s</span>}
      </button>
      {open && step.result && <pre className="tool-result">{step.result}</pre>}
    </li>
  );
}

export function ToolTimeline({ steps }: { steps: ToolStep[] }) {
  if (!steps.length) return null;
  return (
    <ol className="tool-timeline" aria-label="Tool calls">
      {steps.map((s) => <Step key={s.key} step={s} />)}
    </ol>
  );
}

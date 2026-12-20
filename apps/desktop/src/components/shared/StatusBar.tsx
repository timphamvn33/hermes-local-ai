import { fmtGb, fmtSpeed, fmtTokens } from "../../hooks/useTelemetry";
import type { Health, Telemetry } from "../../types";
import type { View } from "../sidebar/Sidebar";
import { PromptMeter } from "./PromptMeter";

function Dot({ state, label, title }: { state: "ok" | "idle" | "down"; label: string; title?: string }) {
  return (
    <span className="status-item" title={title}>
      <span className={`dot dot-${state}`} />
      {label}
    </span>
  );
}

/** Live model figures; each opens the Monitor page. */
function Gauges({ t, chatContext, onOpen }: { t: Telemetry; chatContext?: number; onOpen: (v: View) => void }) {
  const { context: c, speed: s, gpu: g } = t;
  const ctxPct = chatContext && c.n_ctx ? chatContext / c.n_ctx : null;
  const ctxState = ctxPct == null ? "idle" : ctxPct >= 0.8 ? "down" : ctxPct >= c.compression.threshold ? "idle" : "ok";
  const open = () => onOpen("monitor");
  return (
    <>
      <button className="status-item status-btn" onClick={open}
        title={`This chat's context window: ${chatContext?.toLocaleString() ?? "–"} of ${c.n_ctx?.toLocaleString() ?? "–"} tokens.\nAuto-compact: ${c.compression.enabled ? `on at ${Math.round(c.compression.threshold * 100)}%` : "off"}`}>
        <span className={`dot dot-${ctxState}`} />
        ctx {fmtTokens(chatContext)}/{fmtTokens(c.n_ctx)}{ctxPct != null && ` (${Math.round(ctxPct * 100)}%)`}
      </button>
      <button className="status-item status-btn" onClick={open}
        title={`Generation speed (tokens/s)\nhighest ${fmtSpeed(s.max)} · lowest ${fmtSpeed(s.min)} · average ${fmtSpeed(s.avg)}`}>
        {s.phase === "generating" ? <span className="spinner" /> : null}
        {fmtSpeed(s.current)} tok/s
      </button>
      {g.available && (
        <button className="status-item status-btn" onClick={open}
          title={`${g.name}: ${g.used_mb.toLocaleString()} of ${g.total_mb.toLocaleString()} MB${g.level !== "ok" ? "\nNear the VRAM ceiling: more context or another app on the GPU will spill into system RAM and slow the model down." : ""}`}>
          <span className={`dot dot-${g.level === "critical" ? "down" : g.level === "high" ? "idle" : "ok"}`} />
          VRAM {fmtGb(g.used_mb)}/{fmtGb(g.total_mb)} GB{g.level !== "ok" && " · near limit"}
        </button>
      )}
    </>
  );
}

interface Props {
  health: Health | null;
  error: string | null;
  telemetry?: Telemetry | null;
  chatContext?: number;
  onOpen?: (v: View) => void;
}

export function StatusBar({ health, error, telemetry, chatContext, onOpen }: Props) {
  if (!health) return <div className="statusbar"><Dot state="down" label="Backend offline" title={error ?? ""} /></div>;
  return (
    <div className="statusbar">
      <Dot state="ok" label="Backend" />
      <Dot
        state={health.hermes.ok ? "ok" : "down"}
        label={health.hermes.ok ? `Hermes ${health.hermes.version ?? ""}` : "Hermes gateway down"}
        title={health.hermes.error}
      />
      <Dot
        state={health.model_server.running ? "ok" : "idle"}
        label={health.model_server.running ? "Model server up" : "Model idle (loads on first message)"}
        title={health.model_server.url ?? ""}
      />
      {telemetry && onOpen && <Gauges t={telemetry} chatContext={chatContext} onOpen={onOpen} />}
      <span className="status-item status-right"><PromptMeter warmup={health.warmup} compact /></span>
    </div>
  );
}

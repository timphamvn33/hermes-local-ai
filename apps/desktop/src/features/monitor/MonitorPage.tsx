import { useState } from "react";
import { Switch } from "../../components/shared/Switch";
import { fmtGb, fmtSpeed, fmtTokens } from "../../hooks/useTelemetry";
import { monitor } from "../../services/api";
import type { Telemetry } from "../../types";

const THRESHOLDS = [0.5, 0.6, 0.7, 0.8, 0.9];

function Meter({ value, max, marker, level }: { value: number; max: number; marker?: number; level: "ok" | "high" | "critical" }) {
  const pct = max ? Math.min(100, (value / max) * 100) : 0;
  return (
    <div className="meter" role="meter" aria-valuenow={value} aria-valuemin={0} aria-valuemax={max}>
      <div className={`meter-fill meter-${level}`} style={{ width: `${pct}%` }} />
      {marker != null && <div className="meter-marker" style={{ left: `${marker * 100}%` }} title="Auto-compact starts here" />}
    </div>
  );
}

function Kpi({ label, value, unit, note }: { label: string; value: string; unit?: string; note?: string }) {
  return (
    <div className="kpi">
      <div className="kpi-label">{label}</div>
      <div className="kpi-value">{value}{unit && <span className="kpi-unit"> {unit}</span>}</div>
      {note && <div className="kpi-note">{note}</div>}
    </div>
  );
}

export function MonitorPage({ telemetry: t, chatContext }: { telemetry: Telemetry | null; chatContext?: number }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    try {
      await fn();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  if (!t) return <div className="page"><div className="muted"><span className="spinner" /> Waiting for the backend…</div></div>;
  const { context: c, speed: s, gpu: g } = t;
  const comp = c.compression;
  const n = c.n_ctx ?? 0;
  const pct = chatContext && n ? chatContext / n : 0;
  const ctxLevel = pct >= 0.8 ? "critical" : pct >= comp.threshold ? "high" : "ok";

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <h1>Monitor</h1>
          <p className="muted">
            Live figures from the local model server and the GPU. {t.model.loaded ? <>Model <code>{t.model.name}</code> is loaded.</> : "The model isn't loaded right now (it loads on the next message)."}
          </p>
        </div>
      </header>
      {error && <div className="banner banner-error">{error}</div>}

      <section className="card-section">
        <h2>Context window</h2>
        <div className="kpis">
          <Kpi label="This chat" value={fmtTokens(chatContext)} unit="tokens" note={chatContext && n ? `${Math.round(pct * 100)}% of the window` : "send a message to measure"} />
          <Kpi label="Window size" value={fmtTokens(n || null)} unit="tokens" note="set by Hermes (llama.cpp --ctx-size)" />
          <Kpi label="In use right now" value={fmtTokens(c.used)} unit="tokens" note={s.phase === "idle" ? "last request" : s.phase === "prompt" ? "reading the prompt…" : "generating…"} />
        </div>
        <Meter value={chatContext ?? 0} max={n} marker={comp.enabled ? comp.threshold : undefined} level={ctxLevel} />
        <div className="item" style={{ borderTop: 0, paddingBottom: 0 }}>
          <div className="item-main">
            <div className="item-title">Auto-compact when the context fills up</div>
            <div className="item-desc">
              When a chat reaches the threshold, Hermes summarizes the older messages so the conversation keeps going instead of failing.
              Summaries lose detail, and the summary itself takes a model call.
              {comp.enabled && comp.at_tokens ? ` Compacts at about ${comp.at_tokens.toLocaleString()} tokens.` : ""}
            </div>
          </div>
          <select className="select" value={comp.threshold} disabled={busy || !comp.enabled} aria-label="Compact at"
            onChange={(e) => act(() => monitor.setCompression({ threshold: Number(e.target.value) }))}>
            {[...new Set([...THRESHOLDS, comp.threshold])].sort((a, b) => a - b).map((x) => (
              <option key={x} value={x}>at {Math.round(x * 100)}%</option>
            ))}
          </select>
          <Switch label="Auto-compact" checked={comp.enabled} busy={busy}
            onChange={(v) => act(() => monitor.setCompression({ enabled: v }))} />
        </div>
      </section>

      <section className="card-section">
        <h2>Generation speed <span className="muted">· tokens per second, per reply</span>
          <span className="group-actions">
            <button className="btn btn-small" disabled={busy} onClick={() => act(monitor.resetSpeed)}>Reset</button>
          </span>
        </h2>
        <div className="kpis">
          <Kpi label={s.phase === "generating" ? "Current (live)" : "Current (last reply)"} value={fmtSpeed(s.current)} unit="tok/s" />
          <Kpi label="Highest" value={fmtSpeed(s.max)} unit="tok/s" />
          <Kpi label="Lowest" value={fmtSpeed(s.min)} unit="tok/s" />
          <Kpi label="Average" value={fmtSpeed(s.avg)} unit="tok/s" note={`${s.samples} ${s.samples === 1 ? "reply" : "replies"} since the backend started or Reset`} />
        </div>
        <p className="muted small">
          Reading speed (prompt processing) on the last request: {fmtSpeed(s.prompt)} tok/s.
          Replies under 16 tokens are left out of the statistics because their rate is noise.
        </p>
      </section>

      <section className="card-section">
        <h2>GPU memory (VRAM)</h2>
        {!g.available ? <div className="muted">No NVIDIA GPU found (nvidia-smi not available).</div> : (
          <>
            <div className="kpis">
              <Kpi label="Used" value={fmtGb(g.used_mb)} unit={`of ${fmtGb(g.total_mb)} GB`} note={`${Math.round(g.pct * 100)}%`} />
              <Kpi label="Peak" value={g.peak_mb ? fmtGb(g.peak_mb) : "–"} unit="GB" note="since start or Reset" />
              <Kpi label="GPU busy" value={String(g.util)} unit="%" note={g.name} />
            </div>
            <Meter value={g.used_mb} max={g.total_mb} level={g.level} />
            {g.level !== "ok" ? (
              <div className={`banner ${g.level === "critical" ? "banner-error" : "banner-warn"}`}>
                {g.level === "critical" ? "Running at the VRAM ceiling." : "Running near the VRAM ceiling."} When the model and its
                context no longer fit, Windows moves part of it into system RAM and generation gets much slower.
                Close other GPU apps (games, browsers with hardware acceleration), use a smaller context window, or a smaller quant.
              </div>
            ) : <p className="muted small">Plenty of headroom.</p>}
          </>
        )}
      </section>
    </div>
  );
}

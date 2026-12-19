import { useHealth } from "../../hooks/useHealth";

function Dot({ state, label, title }: { state: "ok" | "idle" | "down"; label: string; title?: string }) {
  return (
    <span className="status-item" title={title}>
      <span className={`dot dot-${state}`} />
      {label}
    </span>
  );
}

export function StatusBar() {
  const { health, error } = useHealth();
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
        label={health.model_server.running ? "Model loaded" : "Model idle (loads on first message)"}
        title={health.model_server.url ?? ""}
      />
    </div>
  );
}

import { useCallback, useEffect, useState } from "react";
import { DropZone } from "../../components/shared/DropZone";
import { PromptMeter } from "../../components/shared/PromptMeter";
import { Switch } from "../../components/shared/Switch";
import { manage } from "../../services/api";
import type { McpServer, Toolset, Warmup } from "../../types";
import { AccountsSection } from "./AccountsSection";

export function ToolsPage({ warmup }: { warmup?: Warmup }) {
  const [toolsets, setToolsets] = useState<Toolset[]>([]);
  const [servers, setServers] = useState<McpServer[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    try {
      const d = await manage.toolsets();
      setToolsets(d.toolsets);
      setServers(d.mcp_servers);
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => { load(); }, [load]);

  const act = async (key: string, fn: () => Promise<unknown>, ok?: string) => {
    setBusy(key);
    setError(null);
    setNotice(null);
    try {
      await fn();
      if (ok) setNotice(ok);
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  };

  const enabledCount = toolsets.filter((t) => t.enabled).length;

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <h1>Tools</h1>
          <p className="muted">What Hermes can do. Every enabled toolset adds its definitions to every message, so turn off what you don't use.</p>
        </div>
        <PromptMeter warmup={warmup} />
      </header>
      {error && <div className="banner banner-error">{error}</div>}
      {notice && <div className="banner banner-ok">{notice}</div>}

      <AccountsSection />

      <section className="card-section">
        <h2>Built-in toolsets <span className="muted">· {enabledCount} of {toolsets.length} on</span></h2>
        {loading ? <div className="muted"><span className="spinner" /> Loading…</div> : (
          <ul className="item-list">
            {toolsets.map((t) => (
              <li key={t.name} className={`item ${t.enabled ? "" : "item-off"}`}>
                <div className="item-main">
                  <div className="item-title">{t.label}</div>
                  <div className="item-desc">{t.description}{!t.configured && <span className="tag tag-warn">needs setup</span>}</div>
                  {t.tools.length > 0 && <div className="item-tools">{t.tools.map((x) => <code key={x}>{x}</code>)}</div>}
                </div>
                <Switch label={`Toggle ${t.label}`} checked={t.enabled} busy={busy === `ts:${t.name}`} disabled={busy !== null}
                  onChange={(v) => act(`ts:${t.name}`, () => manage.setToolset(t.name, v))} />
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="card-section">
        <h2>Custom tools (MCP servers)</h2>
        <ul className="item-list">
          {servers.length === 0 && !loading && <li className="muted">No MCP servers yet.</li>}
          {servers.map((s) => (
            <li key={s.name} className={`item ${s.enabled ? "" : "item-off"}`}>
              <div className="item-main">
                <div className="item-title">{s.name} <span className="tag">{s.source === "app" ? "built into app" : s.source}</span></div>
                <div className="item-desc">{s.name === "knowledge" ? "Search your uploaded documents (Knowledge page)." : `${s.transport ?? ""} MCP server`}</div>
              </div>
              {s.source === "uploaded" && (
                <button className="btn btn-small btn-danger" disabled={busy !== null}
                  onClick={() => confirm(`Remove tool "${s.name}"?`) && act(`del:${s.name}`, () => manage.deleteTool(s.name), `Removed ${s.name}`)}>
                  Remove
                </button>
              )}
              <Switch label={`Toggle ${s.name}`} checked={s.enabled} busy={busy === `mcp:${s.name}`} disabled={busy !== null}
                onChange={(v) => act(`mcp:${s.name}`, () => manage.setMcp(s.name, v))} />
            </li>
          ))}
        </ul>
        <DropZone accept=".py" busy={busy === "upload"} onFiles={([f]) => act("upload", () => manage.uploadTool(f), `Added tool server "${f.name}". Hermes makes it available to new messages in about 30 seconds.`)}>
          <strong>Add a tool</strong> — drop a <code>.py</code> MCP server here, or click to browse.
          <div className="muted small">It runs on this PC with the project's Python. Only add code you trust. Start from <code>mcp-servers/templates/example_tool.py</code>.</div>
        </DropZone>
      </section>
    </div>
  );
}

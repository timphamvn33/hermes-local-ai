import { useCallback, useEffect, useMemo, useState } from "react";
import { DropZone } from "../../components/shared/DropZone";
import { PromptMeter } from "../../components/shared/PromptMeter";
import { Switch } from "../../components/shared/Switch";
import { manage } from "../../services/api";
import type { Skill, Warmup } from "../../types";

/** "autonomous-ai-agents" -> "Autonomous AI agents" */
function groupLabel(g: string) {
  const words = g.replace(/[-_]+/g, " ").trim().split(" ").map((w) => (w.toLowerCase() === "ai" ? "AI" : w));
  const text = words.join(" ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export function SkillsPage({ warmup }: { warmup?: Warmup }) {
  const [skills, setSkills] = useState<Skill[]>([]);
  const [query, setQuery] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    try {
      setSkills((await manage.skills()).skills);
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

  const groups = useMemo(() => {
    const q = query.trim().toLowerCase();
    const shown = skills.filter((s) => !q || s.name.includes(q) || s.description.toLowerCase().includes(q));
    const map = new Map<string, Skill[]>();
    for (const s of shown) {
      const g = s.source === "uploaded" ? "Your skills" : s.category ?? "general";
      map.set(g, [...(map.get(g) ?? []), s]);
    }
    return [...map.entries()].sort(([a], [b]) => (a === "Your skills" ? -1 : b === "Your skills" ? 1 : a.localeCompare(b)));
  }, [skills, query]);

  const on = skills.filter((s) => s.enabled).length;
  const setGroup = (list: Skill[], enabled: boolean) => {
    const names = list.filter((s) => s.enabled !== enabled && (enabled || !s.essential)).map((s) => s.name);
    if (names.length) act(`bulk`, () => manage.setSkills(names, enabled));
  };

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <h1>Skills</h1>
          <p className="muted">Procedures Hermes can load when a task matches. Each enabled skill adds about 25 tokens to every message.</p>
        </div>
        <PromptMeter warmup={warmup} />
      </header>
      {error && <div className="banner banner-error">{error}</div>}
      {notice && <div className="banner banner-ok">{notice}</div>}

      <DropZone accept=".md" busy={busy === "upload"}
        onFiles={([f]) => act("upload", () => manage.uploadSkill(f), `Added skill from ${f.name}`)}>
        <strong>Add a skill</strong> — drop a <code>SKILL.md</code> here, or click to browse.
        <div className="muted small">Needs frontmatter: <code>---</code> <code>name: my-skill</code> <code>description: …</code> <code>---</code></div>
      </DropZone>

      <div className="toolbar">
        <input className="search" placeholder={`Search ${skills.length} skills…`} value={query} onChange={(e) => setQuery(e.target.value)} />
        <span className="muted">{on} of {skills.length} enabled</span>
      </div>

      {loading && <div className="muted"><span className="spinner" /> Loading…</div>}
      {groups.map(([group, list]) => (
        <section key={group} className="card-section">
          <h2>
            {groupLabel(group)} <span className="muted">· {list.filter((s) => s.enabled).length}/{list.length}</span>
            <span className="group-actions">
              <button className="btn btn-small" disabled={busy !== null} onClick={() => setGroup(list, true)}>All on</button>
              <button className="btn btn-small" disabled={busy !== null} onClick={() => setGroup(list, false)}>All off</button>
            </span>
          </h2>
          <ul className="item-list">
            {list.map((s) => (
              <li key={s.name} className={`item ${s.enabled ? "" : "item-off"}`}>
                <div className="item-main">
                  <div className="item-title">{s.name}{s.essential && <span className="tag">required</span>}</div>
                  <div className="item-desc">{s.description}</div>
                </div>
                {s.source === "uploaded" && (
                  <button className="btn btn-small btn-danger" disabled={busy !== null}
                    onClick={() => confirm(`Delete skill "${s.name}"?`) && act(`del:${s.name}`, () => manage.deleteSkill(s.name), `Deleted ${s.name}`)}>
                    Delete
                  </button>
                )}
                <Switch label={`Toggle ${s.name}`} checked={s.enabled} disabled={busy !== null || (s.essential && s.enabled)}
                  busy={busy === `sk:${s.name}`} onChange={(v) => act(`sk:${s.name}`, () => manage.setSkills([s.name], v))} />
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}

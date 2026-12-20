import { useCallback, useEffect, useState } from "react";
import { DropZone } from "../../components/shared/DropZone";
import { manage } from "../../services/api";
import type { KnowledgeDoc, KnowledgeHit, UploadResult } from "../../types";

const ACCEPT = ".pdf,.txt,.md,.markdown,.csv,.json,.log,.py,.ts,.html";

function size(n: number) {
  return n > 1 << 20 ? `${(n / (1 << 20)).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`;
}

export function KnowledgePage() {
  const [docs, setDocs] = useState<KnowledgeDoc[]>([]);
  const [stats, setStats] = useState<{ documents: number; chunks: number; embed_model: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [results, setResults] = useState<UploadResult[]>([]);
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<KnowledgeHit[] | null>(null);
  const [searching, setSearching] = useState(false);

  const load = useCallback(async () => {
    try {
      const d = await manage.knowledge();
      setDocs(d.documents);
      setStats(d.stats);
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    }
  }, []);
  useEffect(() => { load(); }, [load]);

  const add = async (files: File[]) => {
    setBusy(true);
    setError(null);
    setResults([]);
    try {
      setResults((await manage.uploadDocs(files)).results);
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const remove = async (d: KnowledgeDoc) => {
    if (!confirm(`Remove "${d.name}" from the knowledge base?`)) return;
    try {
      await manage.deleteDoc(d.id);
      await load();
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const search = async () => {
    if (!query.trim()) return;
    setSearching(true);
    try {
      setHits((await manage.search(query)).hits);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSearching(false);
    }
  };

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <h1>Knowledge</h1>
          <p className="muted">
            Documents Hermes can search with its <code>knowledge_search</code> tool. Files are split into passages, embedded
            locally and searched by meaning + keywords. Nothing leaves this PC.
          </p>
        </div>
        {stats && <span className="muted small">{stats.documents} docs · {stats.chunks} passages · {stats.embed_model}</span>}
      </header>
      {error && <div className="banner banner-error">{error}</div>}

      <DropZone accept={ACCEPT} multiple busy={busy} onFiles={add}>
        <strong>Add documents</strong> — drop PDFs, Markdown or text files here, or click to browse.
        <div className="muted small">Scanned PDFs (images only) can't be read yet. First upload downloads the embedding model (~70 MB).</div>
      </DropZone>
      {results.length > 0 && (
        <ul className="upload-results">
          {results.map((r, i) => (
            <li key={i} className={r.ok ? "ok" : "bad"}>
              {r.ok ? "✓" : "✕"} {r.file}{" "}
              {r.ok ? (r.document?.duplicate ? "— already in the knowledge base" : `— ${r.document?.chunks} passages`) : `— ${r.error}`}
            </li>
          ))}
        </ul>
      )}

      <section className="card-section">
        <h2>Documents</h2>
        {docs.length === 0 ? <div className="muted">No documents yet.</div> : (
          <ul className="item-list">
            {docs.map((d) => (
              <li key={d.id} className="item">
                <div className="item-main">
                  <div className="item-title">📄 {d.name}</div>
                  <div className="item-desc">
                    {d.kind.toUpperCase()} · {size(d.size)}{d.pages ? ` · ${d.pages} pages` : ""} · {d.chunks} passages · added {new Date(d.created_at * 1000).toLocaleDateString()}
                  </div>
                </div>
                <button className="btn btn-small btn-danger" onClick={() => remove(d)}>Remove</button>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="card-section">
        <h2>Test a search</h2>
        <p className="muted small">See what the agent will get back for a question.</p>
        <div className="toolbar">
          <input className="search" placeholder="e.g. how many vacation days do I get?" value={query}
            onChange={(e) => setQuery(e.target.value)} onKeyDown={(e) => e.key === "Enter" && search()} />
          <button className="btn btn-primary" disabled={searching || !query.trim()} onClick={search}>Search</button>
        </div>
        {hits && (hits.length === 0 ? <div className="muted">No matches.</div> : (
          <ol className="hits">
            {hits.map((h, i) => (
              <li key={i}>
                <div className="hit-src">{h.doc}{h.page ? `, page ${h.page}` : ""} <span className="muted">· score {h.score.toFixed(3)}</span></div>
                <div className="hit-text">{h.text}</div>
              </li>
            ))}
          </ol>
        ))}
      </section>
    </div>
  );
}

import { useCallback, useEffect, useState } from "react";
import { Switch } from "../../components/shared/Switch";
import { accounts as api } from "../../services/api";
import type { AccountService, Accounts } from "../../types";

function LoginState({ s, browserOpen }: { s: AccountService; browserOpen: boolean }) {
  if (s.logged_in) return <span className="tag tag-ok">logged in</span>;
  if (s.logged_in === false) return <span className="tag tag-warn">not logged in</span>;
  return <span className="tag" title={browserOpen ? "Can't check while the browser is open" : ""}>login unknown</span>;
}

/** GitHub / Gmail / YouTube / Facebook through the agent's own logged-in browser. */
export function AccountsSection() {
  const [data, setData] = useState<Accounts | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(() => api.list().then((d) => { setData(d); setError(null); }, (e: Error) => setError(e.message)), []);
  useEffect(() => {
    load();
    const id = setInterval(load, 5000); // picks up logins and the browser closing
    return () => clearInterval(id);
  }, [load]);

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

  return (
    <section className="card-section">
      <h2>Accounts <span className="muted">· GitHub, Gmail, YouTube, Facebook</span></h2>
      <p className="muted small accounts-intro">
        The agent uses these sites in its own browser, signed in as you. Press <b>Log in</b>, sign in yourself in the window
        that opens, then close the window: your password never goes through the app or the model.
        In <b>Ask first</b> mode, an approval card appears in the chat before the agent clicks, types, sends or posts anything;
        just opening and reading pages needs no approval. <b>Bypass</b> lets it act without asking.
      </p>
      {error && <div className="banner banner-error">{error}</div>}
      {notice && <div className="banner banner-ok">{notice}</div>}
      {data && !data.ready && (
        <div className="banner banner-warn">
          {data.issues.join(" ")}{" "}
          <button className="link-btn" disabled={busy !== null} onClick={() => act("setup", api.setup, "Set up. Hermes picks the guard up within about 30 seconds.")}>Set up now</button>
        </div>
      )}
      {data?.browser_open && (
        <div className="banner banner-warn">
          The agent's browser is open. Close the login window when you're done: the agent can't browse while it's open.
          (If the agent was just browsing, its browser closes by itself after about 2 minutes.)
        </div>
      )}
      {!data ? <div className="muted"><span className="spinner" /> Loading…</div> : (
        <ul className="item-list">
          {data.services.map((s) => (
            <li key={s.id} className={`item ${s.enabled ? "" : "item-off"}`}>
              <div className="item-main">
                <div className="item-title">{s.label} <LoginState s={s} browserOpen={data.browser_open} /></div>
                <div className="item-desc">
                  {s.enabled
                    ? s.mode === "ask" ? "The agent can read it; it asks you before acting." : "The agent can read and act without asking."
                    : "Off: the agent can't open this site in its browser."}
                </div>
              </div>
              <button className="btn btn-small" disabled={busy !== null || data.browser_open}
                title={data.browser_open ? "Close the open browser window first" : `Open a ${s.label} sign-in window`}
                onClick={() => act(`login:${s.id}`, () => api.login(s.id), `Sign in to ${s.label} in the window that opened, then close it.`)}>
                {s.logged_in ? "Open" : "Log in"}
              </button>
              <select className="select" value={s.mode} disabled={busy !== null || !s.enabled} aria-label={`${s.label} mode`}
                onChange={(e) => {
                  const mode = e.target.value as AccountService["mode"];
                  if (mode === "bypass" && !confirm(`Let the agent click, type, send and post on ${s.label} without asking you?\n\nA wrong step by the local model would go out under your name.`)) return;
                  act(`mode:${s.id}`, () => api.update(s.id, { mode }));
                }}>
                <option value="ask">Ask first</option>
                <option value="bypass">Bypass</option>
              </select>
              <Switch label={`Allow the agent to use ${s.label}`} checked={s.enabled} busy={busy === `on:${s.id}`} disabled={busy !== null}
                onChange={(v) => act(`on:${s.id}`, () => api.update(s.id, { enabled: v }))} />
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

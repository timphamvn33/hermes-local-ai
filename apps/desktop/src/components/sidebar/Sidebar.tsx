import type { Session } from "../../types";
import { Emblem } from "../shared/Emblem";
import { Icon } from "../shared/Icon";
import { ThemeToggle } from "../shared/ThemeToggle";

export type View = "chat" | "tools" | "skills" | "knowledge" | "monitor";

interface Props {
  view: View;
  onView: (v: View) => void;
  sessions: Session[];
  activeId: string;
  onNew: () => void;
  onSelect: (id: string) => void;
  onDelete: (id: string) => void;
}

const NAV: { view: View; label: string; note?: string }[] = [
  { view: "chat", label: "Chat" },
  { view: "tools", label: "Tools" },
  { view: "skills", label: "Skills" },
  { view: "knowledge", label: "Knowledge", note: "memory" },
  { view: "monitor", label: "Monitor" },
];

export function Sidebar({ view, onView, sessions, activeId, onNew, onSelect, onDelete }: Props) {
  return (
    <aside className="sidebar">
      <div className="brand">
        <Emblem />
        <div>
          <div className="brand-name">Her<em>mes</em></div>
          <div className="brand-sub">local agent</div>
        </div>
      </div>
      <button className="btn btn-primary new-chat" onClick={() => { onNew(); onView("chat"); }}>＋ New chat</button>
      <nav className="side-nav" aria-label="Manage">
        {NAV.map((n) => (
          <button key={n.view} className={`side-link ${view === n.view ? "active" : ""}`} onClick={() => onView(n.view)}>
            <Icon name={n.view} /> {n.label}
            {n.note && <span className="side-note">{n.note}</span>}
          </button>
        ))}
      </nav>
      <div className="section-label">History</div>
      <nav className="session-list" aria-label="Chats">
        {sessions.map((s) => (
          <div key={s.id} className={`session ${view === "chat" && s.id === activeId ? "active" : ""}`}>
            <button className="session-title" onClick={() => { onSelect(s.id); onView("chat"); }} title={s.title}>{s.title}</button>
            <button className="session-del" onClick={() => onDelete(s.id)} aria-label={`Delete ${s.title}`}>×</button>
          </div>
        ))}
      </nav>
      <ThemeToggle />
    </aside>
  );
}

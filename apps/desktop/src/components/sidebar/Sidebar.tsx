import type { Session } from "../../types";

interface Props {
  sessions: Session[];
  activeId: string;
  onNew: () => void;
  onSelect: (id: string) => void;
  onDelete: (id: string) => void;
}

export function Sidebar({ sessions, activeId, onNew, onSelect, onDelete }: Props) {
  return (
    <aside className="sidebar">
      <div className="brand"><span className="brand-mark">☤</span> Hermes Local</div>
      <button className="btn new-chat" onClick={onNew}>＋ New chat</button>
      <nav className="session-list" aria-label="Chats">
        {sessions.map((s) => (
          <div key={s.id} className={`session ${s.id === activeId ? "active" : ""}`}>
            <button className="session-title" onClick={() => onSelect(s.id)} title={s.title}>{s.title}</button>
            <button className="session-del" onClick={() => onDelete(s.id)} aria-label={`Delete ${s.title}`}>×</button>
          </div>
        ))}
      </nav>
    </aside>
  );
}

import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import type { AgentTurn, Session } from "../../types";
import { AgentMessage } from "./AgentMessage";

interface Props {
  session: Session;
  onSend: (text: string) => void;
  onStop: (t: AgentTurn) => void;
  onAnswer: (t: AgentTurn, index: number, choice: string) => Promise<void>;
}

const SUGGESTIONS = [
  "What can you do on this computer?",
  "List the files in my Downloads folder",
  "Summarize what you remember about me",
];

export function ChatView({ session, onSend, onStop, onAnswer }: Props) {
  const [draft, setDraft] = useState("");
  const scroller = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const busy = session.turns.some((t) => t.kind === "agent" && t.status === "running");

  useEffect(() => {
    const el = scroller.current;
    if (el && el.scrollHeight - el.scrollTop - el.clientHeight < 200) el.scrollTop = el.scrollHeight;
  });
  useEffect(() => input.current?.focus(), [session.id]);

  const submit = (text = draft) => {
    const t = text.trim();
    if (!t || busy) return;
    onSend(t);
    setDraft("");
  };
  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      submit();
    }
  };

  return (
    <main className="chat">
      <div className="chat-scroll" ref={scroller}>
        {session.turns.length === 0 ? (
          <div className="empty">
            <div className="empty-logo">☤</div>
            <h1>Hermes Local</h1>
            <p>Your agent runs entirely on this machine.</p>
            <div className="suggestions">
              {SUGGESTIONS.map((s) => (
                <button key={s} className="suggestion" onClick={() => submit(s)}>{s}</button>
              ))}
            </div>
          </div>
        ) : (
          <div className="turns">
            {session.turns.map((t) =>
              t.kind === "user" ? (
                <div key={t.id} className="msg msg-user"><div className="bubble">{t.text}</div></div>
              ) : (
                <AgentMessage key={t.id} turn={t} onStop={() => onStop(t)} onAnswer={(i, c) => onAnswer(t, i, c)} />
              ),
            )}
          </div>
        )}
      </div>
      <div className="composer">
        <textarea
          ref={input}
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={onKey}
          placeholder={busy ? "Hermes is working…" : "Message Hermes  (Enter to send, Shift+Enter for newline)"}
          rows={Math.min(8, Math.max(1, draft.split("\n").length))}
        />
        <button className="btn btn-primary send" disabled={!draft.trim() || busy} onClick={() => submit()}>Send</button>
      </div>
    </main>
  );
}

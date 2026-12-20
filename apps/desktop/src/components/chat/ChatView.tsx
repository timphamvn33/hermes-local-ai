import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { GREETING } from "../../config";
import type { AgentTurn, Session, Warmup } from "../../types";
import { Emblem } from "../shared/Emblem";
import { PromptMeter } from "../shared/PromptMeter";
import type { View } from "../sidebar/Sidebar";
import { AgentMessage } from "./AgentMessage";
import { Hero } from "./Hero";

interface Props {
  session: Session;
  warmup?: Warmup;
  onSend: (text: string) => void;
  onStop: (t: AgentTurn) => void;
  onAnswer: (t: AgentTurn, index: number, choice: string) => Promise<void>;
  onOpen: (v: View) => void;
}

const SUGGESTIONS = [
  "What can you do on this computer?",
  "Search my documents for anything about vacation policy",
  "List the files in my Downloads folder",
];

/** The agent's opening line. Shown instantly (no model call) while the model warms up. */
function Greeting({ warmup, showStatus }: { warmup?: Warmup; showStatus: boolean }) {
  return (
    <div className="msg msg-agent greeting">
      <div className="avatar" aria-hidden><Emblem /></div>
      <div className="msg-body">
        <div className="markdown"><p>{GREETING}</p></div>
        {showStatus && <div className="msg-meta"><PromptMeter warmup={warmup} /></div>}
      </div>
    </div>
  );
}

export function ChatView({ session, warmup, onSend, onStop, onAnswer, onOpen }: Props) {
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
          <div className="turns">
            <Hero onOpen={onOpen} />
            <Greeting warmup={warmup} showStatus />
            <div className="suggestions suggestions-left">
              {SUGGESTIONS.map((s) => (
                <button key={s} className="suggestion" onClick={() => submit(s)}>{s}</button>
              ))}
            </div>
          </div>
        ) : (
          <div className="turns">
            <Greeting warmup={warmup} showStatus={false} />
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

import { useEffect, useState } from "react";
import { ChatView } from "../components/chat/ChatView";
import { StatusBar } from "../components/shared/StatusBar";
import { Sidebar, type View } from "../components/sidebar/Sidebar";
import { KnowledgePage } from "../features/knowledge/KnowledgePage";
import { MonitorPage } from "../features/monitor/MonitorPage";
import { SkillsPage } from "../features/skills/SkillsPage";
import { ToolsPage } from "../features/tools/ToolsPage";
import { useHealth } from "../hooks/useHealth";
import { useTelemetry } from "../hooks/useTelemetry";
import { useSessions } from "../stores/sessions";
import type { AgentTurn } from "../types";

const VIEWS: View[] = ["chat", "tools", "skills", "knowledge", "monitor"];
const fromHash = (): View => {
  const h = window.location.hash.slice(1) as View;
  return VIEWS.includes(h) ? h : "chat";
};

export function App() {
  const s = useSessions();
  // The page lives in the URL hash (#tools, #skills, #knowledge, #monitor) so back/forward and links work.
  const [view, setViewState] = useState<View>(fromHash);
  useEffect(() => {
    const onHash = () => setViewState(fromHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  const setView = (v: View) => {
    if (v !== fromHash()) window.location.hash = v === "chat" ? "" : v;
    setViewState(v);
  };
  const { health, error } = useHealth(view === "chat" ? 5000 : 2500);
  const warmup = health?.warmup;

  // Context fill per turn: poll fast while a reply runs; the peak covers the whole turn.
  const lastAgent = [...s.active.turns].reverse().find((t): t is AgentTurn => t.kind === "agent");
  const running = lastAgent?.status === "running";
  const telemetry = useTelemetry(running || view === "monitor" ? 1000 : 3000, lastAgent?.startedAt);
  const { noteContext } = s;
  const activeId = s.active.id;
  useEffect(() => {
    if (!telemetry?.context.peak || !lastAgent) return;
    const recent = lastAgent.status === "running" || Date.now() - (lastAgent.endedAt ?? 0) < 8000;
    if (recent) noteContext(activeId, lastAgent.id, telemetry.context.peak);
  }, [telemetry, lastAgent, activeId, noteContext]);

  return (
    <div className="app">
      <Sidebar view={view} onView={setView} sessions={s.sessions} activeId={s.active.id}
        onNew={s.newChat} onSelect={s.select} onDelete={s.remove} />
      <div className="main">
        {view === "chat" && (
          <ChatView
            session={s.active}
            warmup={warmup}
            telemetry={telemetry}
            onSend={(text) => s.send(s.active, text)}
            onStop={s.stop}
            onOpen={setView}
            onAnswer={(t, i, c) => s.answer(s.active, t, i, c)}
          />
        )}
        {view !== "chat" && (
          <div className="page-scroll">
            {view === "tools" && <ToolsPage warmup={warmup} />}
            {view === "skills" && <SkillsPage warmup={warmup} />}
            {view === "knowledge" && <KnowledgePage />}
            {view === "monitor" && <MonitorPage telemetry={telemetry} chatContext={lastAgent?.context} />}
          </div>
        )}
        <StatusBar health={health} error={error} telemetry={telemetry} chatContext={lastAgent?.context} onOpen={setView} />
      </div>
    </div>
  );
}

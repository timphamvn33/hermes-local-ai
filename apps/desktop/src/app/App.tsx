import { useEffect, useState } from "react";
import { ChatView } from "../components/chat/ChatView";
import { StatusBar } from "../components/shared/StatusBar";
import { Sidebar, type View } from "../components/sidebar/Sidebar";
import { KnowledgePage } from "../features/knowledge/KnowledgePage";
import { SkillsPage } from "../features/skills/SkillsPage";
import { ToolsPage } from "../features/tools/ToolsPage";
import { useHealth } from "../hooks/useHealth";
import { useSessions } from "../stores/sessions";

const VIEWS: View[] = ["chat", "tools", "skills", "knowledge"];
const fromHash = (): View => {
  const h = window.location.hash.slice(1) as View;
  return VIEWS.includes(h) ? h : "chat";
};

export function App() {
  const s = useSessions();
  // The page lives in the URL hash (#tools, #skills, #knowledge) so back/forward and links work.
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
  return (
    <div className="app">
      <Sidebar view={view} onView={setView} sessions={s.sessions} activeId={s.active.id}
        onNew={s.newChat} onSelect={s.select} onDelete={s.remove} />
      <div className="main">
        {view === "chat" && (
          <ChatView
            session={s.active}
            warmup={warmup}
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
          </div>
        )}
        <StatusBar health={health} error={error} />
      </div>
    </div>
  );
}

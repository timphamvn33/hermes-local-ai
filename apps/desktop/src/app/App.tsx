import { ChatView } from "../components/chat/ChatView";
import { StatusBar } from "../components/shared/StatusBar";
import { Sidebar } from "../components/sidebar/Sidebar";
import { useSessions } from "../stores/sessions";

export function App() {
  const s = useSessions();
  return (
    <div className="app">
      <Sidebar sessions={s.sessions} activeId={s.active.id} onNew={s.newChat} onSelect={s.select} onDelete={s.remove} />
      <div className="main">
        <ChatView
          session={s.active}
          onSend={(text) => s.send(s.active, text)}
          onStop={s.stop}
          onAnswer={(t, i, c) => s.answer(s.active, t, i, c)}
        />
        <StatusBar />
      </div>
    </div>
  );
}

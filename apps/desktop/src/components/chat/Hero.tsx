import { Emblem } from "../shared/Emblem";
import { Icon } from "../shared/Icon";
import type { View } from "../sidebar/Sidebar";

const MODULES: { view: Exclude<View, "chat">; label: string; hint: string }[] = [
  { view: "tools", label: "tools", hint: "what it can do" },
  { view: "skills", label: "skills", hint: "what it knows how to do" },
  { view: "knowledge", label: "memory", hint: "your documents" },
];

/** Start screen of an empty chat: the emblem wired to the three modules. */
export function Hero({ onOpen }: { onOpen: (v: View) => void }) {
  return (
    <section className="hero">
      <h1 className="hero-title">Hermes <em>Agents</em></h1>
      <div className="hero-core">
        <span className="ring ring-outer" aria-hidden />
        <span className="ring ring-inner" aria-hidden />
        <Emblem />
      </div>
      <div className="hero-modules">
        {MODULES.map((m) => (
          <button key={m.view} className="module" onClick={() => onOpen(m.view)}>
            <Icon name={m.view} />
            <span className="module-label">{m.label}</span>
            <span className="module-hint">{m.hint}</span>
          </button>
        ))}
      </div>
    </section>
  );
}

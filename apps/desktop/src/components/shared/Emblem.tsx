const WING = "M30 46 L4 30 L12 45 L2 46 L15 56 L8 61 L31 66 Z";

/** Original mark: a winged cyber-helm (Hermes, the messenger). Colours come from the theme. */
export function Emblem({ className }: { className?: string }) {
  return (
    <svg className={`emblem ${className ?? ""}`} viewBox="0 0 100 100" aria-hidden>
      <path className="em-wing" d={WING} />
      <path className="em-wing" d={WING} transform="matrix(-1 0 0 1 100 0)" />
      <path className="em-helm" d="M50 12 L72 28 L74 60 L62 84 L55 72 H45 L38 84 L26 60 L28 28 Z" />
      <path className="em-crest" d="M50 6 L55 30 L50 40 L45 30 Z" />
      <path className="em-visor" d="M31 45 L69 45 L65 56 L54 59 L50 54 L46 59 L35 56 Z" />
      <path className="em-line" d="M34 34 L43 38 M66 34 L57 38 M50 62 V70" />
    </svg>
  );
}

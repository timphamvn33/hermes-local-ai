import { useRef, useState, type DragEvent, type ReactNode } from "react";

interface Props {
  accept: string;
  multiple?: boolean;
  busy?: boolean;
  onFiles: (files: File[]) => void;
  children: ReactNode;
}

/** Click-to-browse + drag-and-drop file target. */
export function DropZone({ accept, multiple, busy, onFiles, children }: Props) {
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const exts = accept.split(",").map((s) => s.trim().toLowerCase());
  const pick = (list: FileList | null) => {
    const files = Array.from(list ?? []).filter((f) => exts.some((e) => f.name.toLowerCase().endsWith(e)));
    if (files.length) onFiles(multiple ? files : files.slice(0, 1));
  };
  const drop = (e: DragEvent) => {
    e.preventDefault();
    setOver(false);
    if (!busy) pick(e.dataTransfer.files);
  };
  return (
    <div
      className={`dropzone ${over ? "over" : ""} ${busy ? "busy" : ""}`}
      onDragOver={(e) => { e.preventDefault(); setOver(true); }}
      onDragLeave={() => setOver(false)}
      onDrop={drop}
      onClick={() => !busy && input.current?.click()}
      role="button"
      tabIndex={0}
      onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && input.current?.click()}
    >
      <input ref={input} type="file" accept={accept} multiple={multiple} hidden
        onChange={(e) => { pick(e.target.files); e.target.value = ""; }} />
      {busy ? <><span className="spinner" /> Working…</> : children}
    </div>
  );
}

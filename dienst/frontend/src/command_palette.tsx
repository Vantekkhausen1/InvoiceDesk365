import React, { useEffect, useMemo, useRef, useState } from "react";
import { Modal } from "./ui";

export interface CmdEntry {
  id: string;
  label: string;
  group: string;
  hint?: string;
  action: () => void;
}

export function CommandPalette({
  entries,
  personId,
  onNav,
  onClose,
}: {
  entries: CmdEntry[];
  personId?: number;
  onNav?: (route: string) => void;
  onClose: () => void;
}) {
  const [q, setQ] = useState("");
  const [idx, setIdx] = useState(0);
  const [remote, setRemote] = useState<CmdEntry[]>([]);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => { inputRef.current?.focus(); }, []);

  useEffect(() => {
    const term = q.trim();
    if (term.length < 2 || !onNav) { setRemote([]); return; }
    const timer = setTimeout(() => {
      fetch(`/api/suche?q=${encodeURIComponent(term)}${personId ? `&personId=${personId}` : ""}`)
        .then((r) => r.ok ? r.json() : [])
        .then((hits: any[]) => setRemote(hits.map((h) => ({
          id: `rem-${h.id}`,
          label: h.titel,
          group: h.modul,
          hint: h.hint,
          action: () => onNav(h.route),
        }))))
        .catch(() => setRemote([]));
    }, 180);
    return () => clearTimeout(timer);
  }, [q, personId, onNav]);

  const filtered = useMemo(() => {
    const ql = q.trim().toLowerCase();
    const local = !ql ? entries.slice(0, 16) : entries.filter((e) => `${e.group} ${e.label} ${e.hint || ""}`.toLowerCase().includes(ql)).slice(0, 16);
    return [...local, ...remote].slice(0, 30);
  }, [entries, remote, q]);

  useEffect(() => { setIdx(0); }, [q]);

  return (
    <Modal title="Globale Suche & Befehle (Strg+K)" onClose={onClose} size="sm">
      <input
        ref={inputRef}
        className="input"
        placeholder="Modul, Akte (F-2026-...), Rechnung, Kontakt oder Inventar suchen …"
        value={q}
        onChange={(e) => setQ(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") { e.preventDefault(); setIdx((v) => Math.min(filtered.length - 1, v + 1)); }
          else if (e.key === "ArrowUp") { e.preventDefault(); setIdx((v) => Math.max(0, v - 1)); }
          else if (e.key === "Enter" && filtered[idx]) { e.preventDefault(); filtered[idx].action(); onClose(); }
          else if (e.key === "Escape") onClose();
        }}
      />
      <div className="cmdk-list">
        {filtered.length === 0 && <div className="muted" style={{ padding: 12 }}>Keine Treffer gefunden.</div>}
        {filtered.map((e, i) => (
          <button key={e.id} className={`cmdk-item ${i === idx ? "active" : ""}`} onMouseEnter={() => setIdx(i)} onClick={() => { e.action(); onClose(); }}>
            <span><strong>{e.label}</strong>{e.hint ? <span className="muted"> · {e.hint}</span> : null}</span>
            <span className="pill">{e.group}</span>
          </button>
        ))}
      </div>
    </Modal>
  );
}

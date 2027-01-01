import React, { useEffect, useState } from "react";
import { openAkteFenster, Vertrag } from "./api";

export function Pill({ label, tone }: { label: string; tone?: "ok" | "warn" | "err" | "info" | "neutral" }) {
  let cls = "pill";
  if (tone) {
    if (tone !== "neutral") cls += ` pill-${tone}`;
  } else {
    const low = (label || "").toLowerCase();
    if (/bezahlt|erledigt|bewilligt|stattgegeben|freigegeben|exportiert|aktiv$|bestandskräftig|versendet|genehmigt|genommen|reguliert|übernommen|geprüft|abgedeckt|dokumentiert|eingegangen/.test(low)) cls += " pill-ok";
    else if (/mahnung|überfällig|rückforderung|zurückgewiesen|gesperrt|kritisch|abgelehnt|verfristet|fehlt|sanktion|minderung/.test(low)) cls += " pill-err";
    else if (/offen|prüfung|vorläufig|nachforderung|teilbezahlt|vorbereitung|widerspruch|frist|beantragt|gemeldet|teilreguliert|kündigung|anhängig/.test(low)) cls += " pill-warn";
    else if (/zahlungslauf|übergeben|entwurf|homeoffice|gleitzeit|elster|vz/.test(low)) cls += " pill-info";
  }
  return <span className={cls}>{label || "–"}</span>;
}

export function Modal({
  title,
  onClose,
  children,
  footer,
  size,
}: {
  title: string;
  onClose: () => void;
  children: React.ReactNode;
  footer?: React.ReactNode;
  size?: "sm" | "xl";
}) {
  return (
    <div className="modal-backdrop" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className={`modal ${size || ""}`} role="dialog" aria-modal="true">
        <div className="modal-head">
          <span>{title}</span>
          <button className="btn btn-sm" onClick={onClose} aria-label="Schließen">✕</button>
        </div>
        <div className="modal-body">{children}</div>
        {footer && <div className="modal-foot">{footer}</div>}
      </div>
    </div>
  );
}

export function ConfirmModal({
  title,
  message,
  confirmLabel = "Bestätigen",
  danger = false,
  onConfirm,
  onCancel,
}: {
  title: string;
  message: string;
  confirmLabel?: string;
  danger?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  return (
    <Modal
      title={title}
      size="sm"
      onClose={onCancel}
      footer={
        <>
          <button className="btn" onClick={onCancel}>Abbrechen</button>
          <button className={`btn ${danger ? "btn-danger" : "btn-primary"}`} onClick={onConfirm}>{confirmLabel}</button>
        </>
      }
    >
      <p style={{ margin: 0, fontSize: 13.5 }}>{message}</p>
    </Modal>
  );
}

export interface ToastItem {
  id: number;
  text: string;
  kind?: "ok" | "err" | "info";
}

export function Toasts({ items }: { items: ToastItem[] }) {
  if (!items.length) return null;
  return (
    <div className="toasts" role="status" aria-live="polite">
      {items.map((t) => (
        <div key={t.id} className={`toast ${t.kind || ""}`}>{t.text}</div>
      ))}
    </div>
  );
}

export function Kpi({ label, value, hint, tone }: { label: string; value: string; hint?: string; tone?: "ok" | "warn" | "err" }) {
  return (
    <div className={`kpi ${tone || ""}`}>
      <div className="kpi-label">{label}</div>
      <div className="kpi-val">{value}</div>
      {hint && <div className="kpi-hint">{hint}</div>}
    </div>
  );
}

export function KeyValGrid({ items }: { items: { label: string; value: React.ReactNode }[] }) {
  return (
    <div className="kv-grid">
      {items.map((it, idx) => (
        <div className="kv-cell" key={idx}>
          <div className="kv-label">{it.label}</div>
          <div className="kv-val">{it.value === "" || it.value === null || it.value === undefined ? "–" : it.value}</div>
        </div>
      ))}
    </div>
  );
}

export function VertragBadge({
  vertragId,
  vertragTitel,
  vertragAktenNr,
  autoMatched,
  vertraege,
  onNavVertrag,
}: {
  vertragId?: number;
  vertragTitel?: string;
  vertragAktenNr?: string;
  autoMatched?: boolean;
  vertraege?: Vertrag[];
  onNavVertrag?: (id: number) => void;
}) {
  const vid = Number(vertragId || 0);
  if (!vid) return <span className="pill pill-err" title="Noch keinem Vertrag zugeordnet">Kein Vertrag</span>;
  const v = vertraege?.find((x) => x.id === vid);
  const label = `${vertragAktenNr || v?.aktenNr || `#${vid}`} · ${vertragTitel || v?.titel || "Vertrag"}`;
  return (
    <button
      type="button"
      className="btn-link"
      style={{ fontSize: 12.2, textAlign: "left" }}
      title="Verknüpfte Vertragsakte in neuem Fenster öffnen"
      onClick={(e) => {
        e.stopPropagation();
        if (onNavVertrag) onNavVertrag(vid);
        else openAkteFenster("vertraege", vid);
      }}
    >
      {label}{autoMatched ? " (Auto)" : " ↗"}
    </button>
  );
}

/** Einheitlicher Button zum Öffnen der Akten- & Bearbeitungsmaske in einem neuen Fenster. */
export function OpenAkteBtn({
  modul,
  recordId,
  label = "Akte & Bearbeiten ↗",
  primary = false,
}: {
  modul: string;
  recordId: number | "neu";
  label?: string;
  primary?: boolean;
}) {
  return (
    <button
      type="button"
      className={`btn btn-sm ${primary ? "btn-primary" : "btn-win"}`}
      title="Öffnet die vollständige Bearbeitungsmaske inkl. elektronischer Akte (eAkte) im neuen Fenster"
      onClick={(e) => {
        e.stopPropagation();
        openAkteFenster(modul, recordId);
      }}
    >
      {label}
    </button>
  );
}

/** Strukturierte Formular-Sektionskarte mit 12-Spalten-Raster für aufgeräumte Sachbearbeitermasken. */
export function FormSection({
  title,
  subtitle,
  right,
  children,
}: {
  title: string;
  subtitle?: string;
  right?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <section className="form-section-card">
      <div className="form-section-head">
        <div>
          <h4 className="form-section-title">{title}</h4>
          {subtitle && <div className="form-section-sub">{subtitle}</div>}
        </div>
        {right && <div>{right}</div>}
      </div>
      <div className="form-section-body">
        <div className="fg-12">{children}</div>
      </div>
    </section>
  );
}

export function FCell({
  label,
  span = 4,
  hint,
  children,
}: {
  label: string;
  span?: 2 | 3 | 4 | 5 | 6 | 8 | 9 | 12;
  hint?: string;
  children: React.ReactNode;
}) {
  return (
    <div className={`field c-${span}`}>
      <label>{label}</label>
      {children}
      {hint && <div className="field-hint">{hint}</div>}
    </div>
  );
}

export function UnitInput({
  value,
  onChange,
  unit,
  type = "number",
  step = "0.01",
  placeholder,
}: {
  value: any;
  onChange: (val: string) => void;
  unit: string;
  type?: string;
  step?: string;
  placeholder?: string;
}) {
  return (
    <div className="input-group">
      <input
        className="input"
        type={type}
        step={type === "number" ? step : undefined}
        placeholder={placeholder}
        value={value ?? ""}
        onChange={(e) => onChange(e.target.value)}
      />
      <span className="input-unit">{unit}</span>
    </div>
  );
}

/**
 * Rahmen für das eigene Akten- & Bearbeitungsfenster (funktioniert identisch als echtes
 * separates Browser-Fenster unter #/fenster/<modul>/<id> wie auch als Vollbild-Arbeitsfenster).
 */
export function AkteWindowShell({
  standalone,
  modul,
  recordId,
  badge,
  title,
  statusPill,
  facts = [],
  headerActions,
  eaktePane,
  onSave,
  onSaveAndClose,
  onDelete,
  onClose,
  saving = false,
  extraFooter,
  children,
}: {
  standalone: boolean;
  modul: string;
  recordId: number | "neu";
  badge: string;
  title: string;
  statusPill?: React.ReactNode;
  facts?: { label: string; value: React.ReactNode }[];
  headerActions?: React.ReactNode;
  eaktePane?: React.ReactNode;
  onSave?: () => void;
  onSaveAndClose?: () => void;
  onDelete?: () => void;
  onClose: () => void;
  saving?: boolean;
  extraFooter?: React.ReactNode;
  children: React.ReactNode;
}) {
  const [showEAkte, setShowEAkte] = useState(true);
  const [confirmDel, setConfirmDel] = useState(false);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
        if (onSave) { e.preventDefault(); onSave(); }
      } else if (e.key === "Escape" && !standalone) {
        onClose();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onSave, onClose, standalone]);

  const inner = (
    <>
      <header className="win-titlebar">
        <div className="win-title-left">
          <span className="win-badge">{badge}</span>
          <span className="win-title-text">{title}</span>
          {statusPill}
        </div>
        <div className="win-title-actions">
          {headerActions}
          {eaktePane && (
            <button
              type="button"
              className={`topbar-pill ${showEAkte ? "active" : ""}`}
              onClick={() => setShowEAkte((v) => !v)}
              title="Elektronische Akte & Belegleser rechts ein- oder ausblenden"
            >
              📁 eAkte &amp; Belegleser {showEAkte ? "ausblenden" : "einblenden"}
            </button>
          )}
          {!standalone && (
            <button
              type="button"
              className="topbar-pill"
              onClick={() => openAkteFenster(modul, recordId, true)}
              title="Diese Maske in einem echten separaten Browser-Fenster abdocken"
            >
              ↗ Eigenes Browser-Fenster
            </button>
          )}
          <button type="button" className="topbar-pill" onClick={onClose} title="Fenster schließen">
            ✕ Schließen
          </button>
        </div>
      </header>

      {facts.length > 0 && (
        <div className="win-summary-strip">
          <div className="win-summary-facts">
            {facts.map((f, i) => (
              <div key={i}>
                <div className="win-fact-lbl">{f.label}</div>
                <div className="win-fact-val">{f.value ?? "–"}</div>
              </div>
            ))}
          </div>
          <div className="muted" style={{ fontSize: 11.5 }}>Tastenkürzel: <strong>Strg+S</strong> Speichern</div>
        </div>
      )}

      <div className={`win-workspace ${!eaktePane || !showEAkte ? "no-eakte" : ""}`}>
        <div className="win-form-pane">{children}</div>
        {eaktePane && showEAkte && <aside className="win-eakte-pane">{eaktePane}</aside>}
      </div>

      <footer className="win-footer">
        <div className="toolbar">
          {onDelete && recordId !== "neu" && (
            !confirmDel ? (
              <button type="button" className="btn btn-danger btn-sm" onClick={() => setConfirmDel(true)}>
                Datensatz löschen
              </button>
            ) : (
              <>
                <span style={{ fontSize: 12.5, fontWeight: 700, color: "#991b1b" }}>Wirklich unwiderruflich löschen?</span>
                <button type="button" className="btn btn-danger btn-sm" onClick={onDelete}>Ja, endgültig löschen</button>
                <button type="button" className="btn btn-sm" onClick={() => setConfirmDel(false)}>Abbrechen</button>
              </>
            )
          )}
          {extraFooter}
        </div>
        <div className="toolbar">
          <button type="button" className="btn" onClick={onClose}>Fenster schließen</button>
          {onSave && (
            <button type="button" className="btn btn-win" disabled={saving} onClick={onSave}>
              {saving ? "Speichert …" : "Zwischenspeichern (Strg+S)"}
            </button>
          )}
          {onSaveAndClose && (
            <button type="button" className="btn btn-primary" disabled={saving} onClick={onSaveAndClose}>
              {saving ? "Speichert …" : "Speichern & Schließen"}
            </button>
          )}
        </div>
      </footer>
    </>
  );

  if (standalone) {
    return <div className="win-standalone-root">{inner}</div>;
  }
  return (
    <div className="win-backdrop" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="win-frame" role="dialog" aria-modal="true">{inner}</div>
    </div>
  );
}

export function SubTabs({
  tabs,
  active,
  onChange,
}: {
  tabs: { id: string; label: string; badge?: string | number }[];
  active: string;
  onChange: (id: string) => void;
}) {
  return (
    <div className="tabs">
      {tabs.map((t) => (
        <button key={t.id} type="button" className={`tab ${active === t.id ? "active" : ""}`} onClick={() => onChange(t.id)}>
          {t.label}
          {t.badge !== undefined && t.badge !== "" && <span className="tab-badge">{t.badge}</span>}
        </button>
      ))}
    </div>
  );
}

export function AppGridIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
      <circle cx="2.5" cy="2.5" r="1.5" /><circle cx="8" cy="2.5" r="1.5" /><circle cx="13.5" cy="2.5" r="1.5" />
      <circle cx="2.5" cy="8" r="1.5" /><circle cx="8" cy="8" r="1.5" /><circle cx="13.5" cy="8" r="1.5" />
      <circle cx="2.5" cy="13.5" r="1.5" /><circle cx="8" cy="13.5" r="1.5" /><circle cx="13.5" cy="13.5" r="1.5" />
    </svg>
  );
}

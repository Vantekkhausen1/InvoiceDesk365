import React from "react";

export function Pill({ label, tone }: { label: string; tone?: "ok" | "warn" | "err" | "info" | "neutral" }) {
  let cls = "pill";
  if (tone) {
    if (tone !== "neutral") cls += ` pill-${tone}`;
  } else {
    const low = (label || "").toLowerCase();
    if (/bezahlt|erledigt|bewilligt|stattgegeben|freigegeben|exportiert|aktiv$|bestandskräftig|versendet/.test(low)) cls += " pill-ok";
    else if (/mahnung|überfällig|rückforderung|zurückgewiesen|gesperrt|kritisch|abgelehnt/.test(low)) cls += " pill-err";
    else if (/offen|prüfung|vorläufig|nachforderung|teilbezahlt|vorbereitung|widerspruch|frist/.test(low)) cls += " pill-warn";
    else if (/zahlungslauf|übergeben|entwurf/.test(low)) cls += " pill-info";
  }
  return <span className={cls}>{label}</span>;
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

/** In-App-Bestätigungsdialog – ersetzt window.confirm komplett. */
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

export function AppGridIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
      <circle cx="2.5" cy="2.5" r="1.5" /><circle cx="8" cy="2.5" r="1.5" /><circle cx="13.5" cy="2.5" r="1.5" />
      <circle cx="2.5" cy="8" r="1.5" /><circle cx="8" cy="8" r="1.5" /><circle cx="13.5" cy="8" r="1.5" />
      <circle cx="2.5" cy="13.5" r="1.5" /><circle cx="8" cy="13.5" r="1.5" /><circle cx="13.5" cy="13.5" r="1.5" />
    </svg>
  );
}

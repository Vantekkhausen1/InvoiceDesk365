import React, { useEffect, useState } from "react";
import { fmtDate, fmtEur, Person } from "./api";
import { Kpi, Modal, Pill } from "./ui";

type ToastFn = (text: string, kind?: "ok" | "err" | "info") => void;

async function reqJson<T>(url: string, init?: RequestInit): Promise<T> {
  const r = await fetch(url, init);
  if (!r.ok) {
    const e = await r.json().catch(() => ({ detail: `HTTP ${r.status}` }));
    throw new Error(e.detail || `HTTP ${r.status}`);
  }
  return r.json();
}

/* ------------------------------------------------------------------ */
/* Lohnabrechnungen & Nachberechnungen (beide DATEV-Modi!)             */
/* ------------------------------------------------------------------ */
export function LohnView({ personen, personId, toast }: { personen: Person[]; personId: number; toast: ToastFn }) {
  const [rows, setRows] = useState<any[]>([]);
  const [showNew, setShowNew] = useState(false);
  const [form, setForm] = useState<any>({
    titel: "", monat: new Date().toISOString().slice(0, 7), art: "Erst-Abrechnung", korrekturModus: "normal",
    arbeitgeber: "", ausgezahltAm: "", gesamtbrutto: "", steuerbrutto: "", svBrutto: "",
    lohnsteuer: "", soli: "", kirchensteuer: "", kvAn: "", pvAn: "", rvAn: "", avAn: "",
    nettoverdienst: "", sonstigeAbzuege: "", auszahlungsbetrag: "", gleitzeitSaldo: "",
    personId: String(personId || ""), notizen: "",
  });
  const [check, setCheck] = useState<any>(null);

  const load = () => reqJson<any[]>(`/api/lohn${personId ? `?personId=${personId}` : ""}`).then(setRows).catch((e) => toast(e.message, "err"));
  useEffect(() => { load(); }, [personId]);

  const runCheck = () => reqJson<any>("/api/lohn/pruefen", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(form) }).then(setCheck).catch(() => {});

  return (
    <div>
      <div className="page-head">
        <div>
          <h1 className="page-title">Lohnabrechnungen &amp; Nachberechnungen</h1>
          <p className="page-sub">Alle 29 DATEV-Kernfelder · Modi: Differenzbeträge (±) vs. Korrigierte Abrechnung (ersetzend) · Live-Plausibilitätsprüfung</p>
        </div>
        <button className="btn btn-primary" onClick={() => { setCheck(null); setShowNew(true); }}>+ Lohnschein erfassen</button>
      </div>
      <div className="card">
        <div className="table-wrap">
          <table className="tbl">
            <thead><tr><th>Monat</th><th>Art / Modus</th><th>Arbeitgeber</th><th className="num">Brutto</th><th className="num">Netto</th><th className="num">Auszahlung</th><th>Prüfung</th></tr></thead>
            <tbody>
              {rows.length === 0 && <tr><td colSpan={7} className="muted">Noch keine Lohnabrechnungen erfasst.</td></tr>}
              {rows.map((r) => (
                <tr key={r.id}>
                  <td className="mono">{r.monat}</td>
                  <td><strong>{r.art}</strong><div className="muted" style={{ fontSize: 11 }}>{r.korrekturModus}</div></td>
                  <td>{r.arbeitgeber || "–"}</td>
                  <td className="num">{fmtEur(r.gesamtbrutto)}</td>
                  <td className="num">{fmtEur(r.nettoverdienst)}</td>
                  <td className="num"><strong>{fmtEur(r.auszahlungsbetrag)}</strong></td>
                  <td>{r.plausibilitaet?.ok ? <Pill label="Stimmig" tone="ok" /> : <Pill label="Abweichung" tone="warn" />}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
      {showNew && (
        <Modal title="Lohnabrechnung / Nachberechnung erfassen" size="xl" onClose={() => setShowNew(false)} footer={
          <>
            <button className="btn" onClick={runCheck}>Plausibilität prüfen</button>
            <button className="btn" onClick={() => setShowNew(false)}>Abbrechen</button>
            <button className="btn btn-primary" onClick={async () => {
              try {
                const res = await reqJson<any>("/api/lohn", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ...form, personId: Number(form.personId || 0) }) });
                toast(res.plausibilitaet?.ok ? "Lohnschein stimmig gespeichert" : "Lohnschein mit Abweichungshinweis gespeichert", res.plausibilitaet?.ok ? "ok" : "info");
                setShowNew(false); load();
              } catch (e: any) { toast(e.message, "err"); }
            }}>Speichern</button>
          </>
        }>
          {check && !check.ok && (
            <div className="banner banner-warn"><strong>Prüfhinweise:</strong><ul style={{ margin: "4px 0 0 18px" }}>{check.warnungen.map((w: string, i: number) => <li key={i}>{w}</li>)}</ul></div>
          )}
          {check && check.ok && <div className="banner banner-ok">Rechenprobe bestanden (Netto erwartet: {fmtEur(check.erwartetesNetto)}).</div>}
          <div className="form-grid-3">
            <div className="field"><label>Abrechnungsmonat (YYYY-MM)</label><input className="input mono" value={form.monat} onChange={(e) => setForm({ ...form, monat: e.target.value })} /></div>
            <div className="field"><label>Art</label><select className="select" value={form.art} onChange={(e) => setForm({ ...form, art: e.target.value })}><option>Erst-Abrechnung</option><option>Korrekturabrechnung</option><option>Nachberechnung</option></select></div>
            <div className="field"><label>Modus (bei Korrektur/NB)</label>
              <select className="select" value={form.korrekturModus} onChange={(e) => setForm({ ...form, korrekturModus: e.target.value })}>
                <option value="normal">Reguläre Abrechnung</option>
                <option value="differenz">Nachberechnung – nur Differenzbeträge (±)</option>
                <option value="ersetzend">Korrigierte Abrechnung – ersetzt vollständig</option>
              </select>
            </div>
            <div className="field"><label>Arbeitgeber</label><input className="input" value={form.arbeitgeber} onChange={(e) => setForm({ ...form, arbeitgeber: e.target.value })} /></div>
            <div className="field"><label>Ausgezahlt am</label><input type="date" className="input" value={form.ausgezahltAm} onChange={(e) => setForm({ ...form, ausgezahltAm: e.target.value })} /></div>
            <div className="field"><label>Person</label><select className="select" value={form.personId} onChange={(e) => setForm({ ...form, personId: e.target.value })}><option value="">—</option>{personen.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></div>
            {([
              ["gesamtbrutto", "Gesamtbrutto (€)"], ["steuerbrutto", "Steuerbrutto (€)"], ["svBrutto", "SV-Brutto (€)"],
              ["lohnsteuer", "Lohnsteuer (€)"], ["soli", "Solidaritätszuschlag (€)"], ["kirchensteuer", "Kirchensteuer (€)"],
              ["kvAn", "KV AN (€)"], ["pvAn", "PV AN (€)"], ["rvAn", "RV AN (€)"], ["avAn", "AV AN (€)"],
              ["nettoverdienst", "Nettoverdienst (€)"], ["sonstigeAbzuege", "Sonstige Abzüge (€)"],
              ["auszahlungsbetrag", "Auszahlungsbetrag (€)"], ["gleitzeitSaldo", "Gleitzeit-/Überstundensaldo (Std.)"],
            ] as const).map(([k, lbl]) => (
              <div className="field" key={k}><label>{lbl}</label><input className="input num" placeholder="0,00" value={form[k]} onChange={(e) => setForm({ ...form, [k]: e.target.value })} /></div>
            ))}
          </div>
          <p className="muted" style={{ fontSize: 11.5, marginTop: 8 }}>Hinweis: Im Differenz-Modus die DATEV-Zeile „bereits ausbezahlt“ <strong>nicht</strong> als „Sonstige Abzüge“ erfassen.</p>
        </Modal>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Generische Fachregister-Ansicht (Kredite, Schäden, Gesundheit, …)   */
/* ------------------------------------------------------------------ */
interface FieldDef { key: string; label: string; type?: "date" | "select" | "num"; options?: string[]; }

export function GenericRegisterView({
  title,
  subtitle,
  endpoint,
  columns,
  fields,
  personId,
  personen,
  toast,
}: {
  title: string;
  subtitle: string;
  endpoint: string;
  columns: { key: string; label: string; fmt?: "eur" | "date" | "pill" }[];
  fields: FieldDef[];
  personId: number;
  personen: Person[];
  toast: ToastFn;
}) {
  const [rows, setRows] = useState<any[]>([]);
  const [showNew, setShowNew] = useState(false);
  const [form, setForm] = useState<any>({ titel: "", personId: String(personId || "") });
  const load = () => reqJson<any[]>(`/api/${endpoint}${personId ? `?personId=${personId}` : ""}`).then(setRows).catch((e) => toast(e.message, "err"));
  useEffect(() => { load(); }, [endpoint, personId]);

  return (
    <div>
      <div className="page-head">
        <div><h1 className="page-title">{title}</h1><p className="page-sub">{subtitle}</p></div>
        <button className="btn btn-primary" onClick={() => { setForm({ titel: "", personId: String(personId || "") }); setShowNew(true); }}>+ Neu erfassen</button>
      </div>
      <div className="card">
        <div className="table-wrap">
          <table className="tbl">
            <thead><tr><th>Titel / Bezeichnung</th>{columns.map((c) => <th key={c.key} className={c.fmt === "eur" || c.fmt === "date" ? "num" : ""}>{c.label}</th>)}</tr></thead>
            <tbody>
              {rows.length === 0 && <tr><td colSpan={columns.length + 1} className="muted">Noch keine Einträge vorhanden.</td></tr>}
              {rows.map((r) => (
                <tr key={r.id}>
                  <td><strong>{r.titel}</strong></td>
                  {columns.map((c) => (
                    <td key={c.key} className={c.fmt === "eur" || c.fmt === "date" ? "num" : ""}>
                      {c.fmt === "eur" ? fmtEur(r[c.key]) : c.fmt === "date" ? fmtDate(r[c.key]) : c.fmt === "pill" ? <Pill label={r[c.key] || "–"} /> : (r[c.key] ?? "–")}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
      {showNew && (
        <Modal title={`${title} – Neuer Eintrag`} onClose={() => setShowNew(false)} footer={
          <>
            <button className="btn" onClick={() => setShowNew(false)}>Abbrechen</button>
            <button className="btn btn-primary" onClick={async () => {
              try {
                await reqJson(`/api/${endpoint}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ...form, personId: Number(form.personId || 0) }) });
                toast("Eintrag gespeichert", "ok"); setShowNew(false); load();
              } catch (e: any) { toast(e.message, "err"); }
            }}>Speichern</button>
          </>
        }>
          <div className="form-grid">
            <div className="field col-span-2"><label>Titel / Bezeichnung *</label><input className="input" value={form.titel || ""} onChange={(e) => setForm({ ...form, titel: e.target.value })} /></div>
            {fields.map((f) => (
              <div className="field" key={f.key}>
                <label>{f.label}</label>
                {f.type === "select" ? (
                  <select className="select" value={form[f.key] || ""} onChange={(e) => setForm({ ...form, [f.key]: e.target.value })}>
                    <option value="">—</option>{(f.options || []).map((o) => <option key={o}>{o}</option>)}
                  </select>
                ) : (
                  <input type={f.type === "date" ? "date" : "text"} className={`input ${f.type === "num" ? "num" : ""}`} value={form[f.key] || ""} onChange={(e) => setForm({ ...form, [f.key]: e.target.value })} />
                )}
              </div>
            ))}
            <div className="field"><label>Person</label>
              <select className="select" value={form.personId || ""} onChange={(e) => setForm({ ...form, personId: e.target.value })}>
                <option value="">— allgemein —</option>{personen.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            </div>
          </div>
        </Modal>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* M365 Business Premium & Azure Free Tier Integrations-Hub            */
/* ------------------------------------------------------------------ */
export function M365HubView({ personId, toast }: { personId: number; toast: ToastFn }) {
  const [st, setSt] = useState<any>(null);
  const [me, setMe] = useState<any>(null);
  const [busy, setBusy] = useState("");

  useEffect(() => {
    reqJson("/api/m365/status").then(setSt).catch(() => {});
    reqJson("/api/auth/me").then(setMe).catch(() => {});
  }, []);

  const act = async (key: string, url: string, body?: any) => {
    setBusy(key);
    try {
      const res = await reqJson<any>(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined });
      toast(`Aktion ausgeführt: ${JSON.stringify(res)}`, "ok");
    } catch (e: any) { toast(e.message, "err"); }
    finally { setBusy(""); }
  };

  return (
    <div>
      <div className="page-head">
        <div>
          <h1 className="page-title">Microsoft 365 Business Premium &amp; Azure Free Tier</h1>
          <p className="page-sub">Kostenfreie Lizenz- und Always-Free-Dienste direkt integriert (0 € Zusatzkosten)</p>
        </div>
      </div>

      {me && (
        <div className={`banner ${me.authenticated ? "banner-ok" : "banner-warn"}`}>
          <strong>Anmeldestatus (Entra ID Easy Auth):</strong> {me.authenticated ? `${me.name} (${me.email || me.mode})` : "Nicht authentifiziert – bitte Easy Auth in Azure Container Apps aktivieren."}
        </div>
      )}

      {st && (
        <div className="kpi-grid">
          <Kpi label="Entra ID Easy Auth" value={st.entraEasyAuth ? "Aktiv" : "Deaktiviert"} hint="Business Premium P1" tone={st.entraEasyAuth ? "ok" : "warn"} />
          <Kpi label="Outlook Mail & Kalender" value={st.outlookMailbox ? "Verbunden" : "Konfigurierbar"} hint={st.outlookMailboxLabel} tone={st.outlookMailbox ? "ok" : undefined} />
          <Kpi label="Azure DocIntel OCR (F0)" value={st.azureDocIntelF0 ? "Aktiv" : "Lokaler Fallback"} hint="500 Seiten/Monat gratis" tone={st.azureDocIntelF0 ? "ok" : undefined} />
          <Kpi label="Microsoft Teams Webhook" value={st.teamsWebhook ? "Verbunden" : "Konfigurierbar"} hint="Adaptive-Card-Alerts" tone={st.teamsWebhook ? "ok" : undefined} />
        </div>
      )}

      <div className="card">
        <div className="card-head"><h2 className="card-title">Live-Synchronisationen auslösen</h2></div>
        <div className="card-body" style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
          <button className="btn btn-primary" disabled={!!busy} onClick={() => act("mail", "/api/m365/mail-import")}>Outlook-Anhänge → Posteingang</button>
          <button className="btn" disabled={!!busy} onClick={() => act("cal", `/api/m365/kalender-sync?personId=${personId}`)}>Fristen → Outlook-Kalender</button>
          <button className="btn" disabled={!!busy} onClick={() => act("todo", `/api/m365/todo-sync?personId=${personId}`)}>Fristen → Microsoft To Do</button>
          <button className="btn" disabled={!!busy} onClick={() => act("teams", "/api/m365/teams-notify", { title: "Testmeldung aus InvoiceDesk & Leistungsakten", facts: [["Quelle", "M365-Hub"], ["Status", "OK"]] })}>Test-Karte → Teams</button>
        </div>
      </div>

      <div className="card">
        <div className="card-head"><h2 className="card-title">Microsoft Purview Aufbewahrungsfristen (Referenz)</h2></div>
        <table className="tbl">
          <thead><tr><th>Label</th><th>Frist</th><th>Geltungsbereich</th></tr></thead>
          <tbody>
            <tr><td className="mono">ID-Steuer-10J</td><td>10 Jahre (§ 147 AO)</td><td>Steuerakten &amp; Rechnungen</td></tr>
            <tr><td className="mono">ID-Vertrag-6J</td><td>6 Jahre nach Ende</td><td>Vertragsakten &amp; Korrespondenz</td></tr>
            <tr><td className="mono">LA-Titel-30J</td><td>30 Jahre</td><td>Bescheide, Urteile &amp; Vollstreckungstitel</td></tr>
          </tbody>
        </table>
      </div>
    </div>
  );
}

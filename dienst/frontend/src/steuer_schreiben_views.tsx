import React, { useEffect, useState } from "react";
import {
  api, Beteiligter, consumeSchreibenDraft, fmtDate, fmtEur, JournalItem, Meta,
  notifyDataChanged, openAkteFenster, Person, Steuerakte, triggerDownload, ViewMode,
} from "./api";
import { ConfirmModal, KeyValGrid, Kpi, Modal, OpenAkteBtn, Pill } from "./ui";

type ToastFn = (text: string, kind?: "ok" | "err" | "info") => void;

/* ------------------------------------------------------------------ */
/* 1. STEUERAKTEN-REGISTER NACH AO / EStG (Vollbreite + Aktenfenster)  */
/* ------------------------------------------------------------------ */
export function SteuerView({
  personen, personId, onChanged, toast,
}: {
  meta: Meta; personen: Person[]; personId: number; viewMode?: ViewMode;
  onNav: (r: string) => void; onChanged?: () => void; toast: ToastFn;
}) {
  const [rows, setRows] = useState<Steuerakte[]>([]);
  const [busyId, setBusyId] = useState<number>(0);

  const load = () => api.steuer(personId).then((r) => { setRows(r); if (onChanged) onChanged(); }).catch((e) => toast(e.message, "err"));
  useEffect(() => {
    load();
    const h = () => load();
    window.addEventListener("id365-data-changed", h);
    return () => window.removeEventListener("id365-data-changed", h);
  }, [personId]);

  const sumErgebnis = rows.reduce((s, r) => s + Number(r.ergebnisBetrag || 0), 0);
  const bescheideCount = rows.filter((r) => !!r.bescheidAm).length;
  const offeneCount = rows.filter((r) => !/bestandskräftig|abgeschlossen|erledigt/i.test(r.status || "")).length;

  return (
    <div>
      <div className="page-head">
        <div>
          <h1 className="page-title">Einkommensteuerakten (AO / EStG) &amp; Beleg-Auto-Import</h1>
          <p className="page-sub">Anlagen N, Vorsorgeaufwand, Sonderausgaben, § 33 agB, § 35a Haushaltsnahe Dienste, § 32b Progressionsvorbehalt, Bescheid-Abweichungsprüfung &amp; Steuer-eAkte</p>
        </div>
        <div className="toolbar">
          <button className="btn btn-primary" onClick={() => openAkteFenster("steuer", "neu")}>+ Neues Steuerjahr (VZ) anlegen ↗</button>
        </div>
      </div>

      <div className="kpi-grid">
        <Kpi label="Geführte Veranlagungsjahre" value={String(rows.length)} hint="Steuerakten im Bestand" />
        <Kpi label="Offene Veranlagungen" value={String(offeneCount)} hint="In Vorbereitung / Einspruch / Prüfung" tone={offeneCount > 0 ? "warn" : "ok"} />
        <Kpi label="Erstattung / Nachzahlung" value={fmtEur(sumErgebnis)} hint="Gesamtsaldo über alle VZ" tone={sumErgebnis >= 0 ? "ok" : "warn"} />
        <Kpi label="Ergangene Bescheide" value={String(bescheideCount)} hint="Bescheidprüfung (§ 164 / § 355 AO)" />
      </div>

      <div className="card">
        <div className="card-head">
          <h2 className="card-title">Veranlagungszeiträume (VZ)</h2>
          <span className="muted" style={{ fontSize: 12 }}>Doppelklick öffnet den 6-Register-Steuerarbeitsplatz inkl. Steuer-eAkte im neuen Fenster</span>
        </div>
        <div className="table-wrap">
          <table className="tbl">
            <thead>
              <tr>
                <th>Akten-Nr. / VZ</th>
                <th>Bezeichnung &amp; Finanzamt</th>
                <th>Steuernummer / Veranlagung</th>
                <th>Abgabefrist (§ 149 AO)</th>
                <th>Bescheiddatum</th>
                <th className="num">Erstattung / Ergebnis</th>
                <th>Verfahrensstand</th>
                <th>Auto-Import &amp; Steuerakte</th>
              </tr>
            </thead>
            <tbody>
              {rows.length === 0 && <tr><td colSpan={8} className="muted">Noch keine Steuerakten vorhanden.</td></tr>}
              {rows.map((s) => (
                <tr key={s.id} className="clickable" onDoubleClick={() => openAkteFenster("steuer", s.id)}>
                  <td className="mono"><strong>VZ {s.vz}</strong><div className="muted" style={{ fontSize: 11 }}>{s.aktenNr}</div></td>
                  <td>
                    <strong>{s.titel}</strong>
                    <div className="muted" style={{ fontSize: 11.5 }}>{s.finanzamt || "Finanzamt"}{s.personId ? ` · ${personen.find((p) => p.id === s.personId)?.name || ""}` : ""}</div>
                  </td>
                  <td className="mono">{s.steuernummer || "–"}<div className="muted" style={{ fontSize: 11 }}>{s.fachdaten?.veranlagungsart || "Einzelveranlagung"}</div></td>
                  <td className="num">{fmtDate(s.abgabefristAm)}</td>
                  <td className="num">{fmtDate(s.bescheidAm)}</td>
                  <td className="num"><strong>{fmtEur(s.ergebnisBetrag ?? 0)}</strong></td>
                  <td><Pill label={s.status || "In Vorbereitung"} /></td>
                  <td style={{ whiteSpace: "nowrap" }}>
                    <button
                      type="button"
                      className="btn btn-sm"
                      disabled={busyId === s.id}
                      title="Übernimmt automatisch Lohnsteuerdaten (Anlage N), Versicherungen (Vorsorge), Gesundheit (§ 33), Nebenkosten (§ 35a) und Sozialleistungen (§ 32b) des Jahres"
                      onClick={async (e) => {
                        e.stopPropagation();
                        setBusyId(s.id);
                        try {
                          const r = await api.steuerAutoImport(s.id);
                          notifyDataChanged("steuer");
                          toast(`VZ ${s.vz}: ${(r.created || 0) + (r.updated || 0)} steuerrelevante Posten synchronisiert`, "ok");
                          load();
                        } catch (err: any) { toast(err.message, "err"); } finally { setBusyId(0); }
                      }}
                    >
                      {busyId === s.id ? "Import …" : "⚡ Auto-Import"}
                    </button>{" "}
                    <OpenAkteBtn modul="steuer" recordId={s.id} label="📁 Steuerakte & AO/EStG ↗" />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* 2. SCHRIFTVERKEHR, DIN-5008-/GESAMT-PDF, 360°-JOURNAL & NACHWEISE  */
/* ------------------------------------------------------------------ */
export function SchreibenView({ beteiligte, personId, toast }: { beteiligte: Beteiligter[]; personId: number; toast: ToastFn }) {
  const [journal, setJournal] = useState<JournalItem[]>([]);
  const [sel, setSel] = useState<JournalItem | null>(null);
  const [showNew, setShowNew] = useState(false);
  const [editJ, setEditJ] = useState<any | null>(null);
  const [delJ, setDelJ] = useState<JournalItem | null>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [form, setForm] = useState<any>({
    titel: "", empfaengerName: "", empfaengerAnschrift: "", empfaengerEmail: "", empfaengerFax: "",
    kanal: "Fax", aktenzeichen: "", meinZeichen: "", betreff: "", text: "", format: "gesamt_pdf", includeBank: true,
    vertragId: 0, leistungsakteId: 0, steuerakteId: 0,
  });

  const load = () => api.journal(personId).then((r) => {
    setJournal(r);
    if (sel) setSel(r.find((x) => x.id === sel.id) || r[0] || null);
    else if (r[0]) setSel(r[0]);
  }).catch((e) => toast(e.message, "err"));

  useEffect(() => {
    load();
    try {
      const raw = consumeSchreibenDraft();
      if (raw) {
        const d = JSON.parse(raw);
        const matchB = beteiligte.find((b) => b.name && d.empfaengerName && b.name.toLowerCase() === d.empfaengerName.toLowerCase());
        setForm((f: any) => ({
          ...f,
          titel: d.titel || d.betreff || "",
          empfaengerName: d.empfaengerName || "",
          empfaengerAnschrift: matchB?.anschrift || "",
          empfaengerEmail: matchB?.email || "",
          empfaengerFax: matchB?.fax || "",
          aktenzeichen: d.aktenzeichen || matchB?.aktenzeichen || "",
          betreff: d.betreff || "",
          text: d.text || "",
          vertragId: d.vertragId || 0,
          leistungsakteId: d.leistungsakteId || 0,
          steuerakteId: d.steuerakteId || 0,
        }));
        setShowNew(true);
      }
    } catch {
      /* ignore */
    }
  }, [personId]);

  return (
    <div>
      <div className="page-head">
        <div>
          <h1 className="page-title">Schriftverkehr, DIN-5008-Generator &amp; Versandnachweise</h1>
          <p className="page-sub">DIN-5008-Brief, verlustfreies Gesamt-PDF, DOCX &amp; EML · Vollständiges 360°-Journal inkl. Sendebericht-Upload</p>
        </div>
        <button className="btn btn-primary" onClick={() => setShowNew(true)}>+ Schreiben erstellen</button>
      </div>

      <div className="split">
        <div className="card">
          <div className="table-wrap">
            <table className="tbl">
              <thead><tr><th>SV-Nr.</th><th>Datum</th><th>Betreff / Empfänger</th><th>Kanal</th><th>Status</th></tr></thead>
              <tbody>
                {journal.length === 0 && <tr><td colSpan={5} className="muted">Noch kein Schriftverkehr protokolliert.</td></tr>}
                {journal.map((j) => (
                  <tr key={j.id} className={`clickable ${sel?.id === j.id ? "selected" : ""}`} onClick={() => setSel(j)}>
                    <td className="mono">{j.svNr}</td>
                    <td className="num">{fmtDate(j.datum)}</td>
                    <td><strong>{j.titel}</strong><div className="muted" style={{ fontSize: 11.5 }}>{j.partner} {j.aktenzeichen ? `· AZ: ${j.aktenzeichen}` : ""}</div></td>
                    <td><Pill label={j.kanal} /></td>
                    <td><Pill label={j.status} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="card">
          <div className="card-head">
            <h2 className="card-title">{sel ? `${sel.svNr} · ${sel.titel}` : "Eintrag auswählen"}</h2>
            {sel && (
              <div className="toolbar">
                <button className="btn btn-sm" onClick={() => setEditJ({ ...sel })}>Bearbeiten</button>
                <label className="btn btn-sm btn-primary" style={{ cursor: "pointer" }}>
                  Sendebericht hochladen
                  <input type="file" hidden onChange={async (e) => {
                    const f = e.target.files?.[0];
                    if (!f) return;
                    try { await api.uploadVersandnachweis(sel.id, f, sel.kanal); toast("Versandnachweis gespeichert", "ok"); load(); } catch (err: any) { toast(err.message, "err"); }
                  }} />
                </label>
                <button className="btn btn-sm btn-danger" onClick={() => setDelJ(sel)}>Löschen</button>
              </div>
            )}
          </div>
          {!sel ? <div className="card-body muted">Wählen Sie links einen Journaleintrag aus.</div> : (
            <div className="card-body">
              <KeyValGrid items={[
                { label: "Partner / Empfänger", value: sel.partner || "–" },
                { label: "Aktenzeichen", value: <span className="mono">{sel.aktenzeichen || "–"}</span> },
                { label: "Kanal / Richtung", value: `${sel.kanal} (${sel.richtung})` },
                { label: "Versandnachweis", value: sel.versandnachweisLink ? <a href={sel.versandnachweisLink} target="_blank" rel="noreferrer">{sel.versandnachweisName || "Nachweis öffnen ↗"}</a> : "Noch kein Sendebericht" },
              ]} />
              {sel.dateiLink && <div style={{ marginBottom: 10 }}><a className="btn btn-sm" href={sel.dateiLink} target="_blank" rel="noreferrer">Erzeugtes Dokument in SharePoint öffnen ↗</a></div>}
              <div className="section-bar">Brieftext / Protokollinhalt</div>
              <div className="banner" style={{ whiteSpace: "pre-wrap" }}>{sel.inhalt || "–"}</div>
            </div>
          )}
        </div>
      </div>

      {showNew && (
        <Modal title="Schreiben erstellen (DIN 5008 / Gesamt-PDF / DOCX / EML)" size="xl" onClose={() => setShowNew(false)} footer={
          <>
            <button className="btn" onClick={() => setShowNew(false)}>Abbrechen</button>
            <button className="btn btn-primary" onClick={async () => {
              try {
                const fd = new FormData();
                Object.entries(form).forEach(([k, v]) => fd.append(k, String(v)));
                fd.append("personId", String(personId || 0));
                files.forEach((f) => fd.append("anhaenge", f));
                const r = await api.erstellenSchreiben(fd);
                triggerDownload(r.blob, r.filename);
                toast(`Schreiben ${r.svNr} erstellt & im Journal protokolliert`, "ok");
                setShowNew(false); setFiles([]); load();
              } catch (e: any) { toast(e.message, "err"); }
            }}>Erstellen &amp; im Journal speichern</button>
          </>
        }>
          <div className="form-grid">
            <div className="field"><label>Kontakt übernehmen</label>
              <select className="select" onChange={(e) => {
                const b = beteiligte.find((x) => x.id === Number(e.target.value));
                if (b) setForm((f: any) => ({ ...f, empfaengerName: b.name, empfaengerAnschrift: b.anschrift, empfaengerEmail: b.email, empfaengerFax: b.fax, aktenzeichen: f.aktenzeichen || b.aktenzeichen }));
              }}>
                <option value="">— manuell —</option>{beteiligte.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
              </select>
            </div>
            <div className="field"><label>Versandkanal</label>
              <select className="select" value={form.kanal} onChange={(e) => setForm({ ...form, kanal: e.target.value })}>
                <option>Fax</option><option>E-Mail</option><option>Brief / Post</option><option>Einschreiben</option><option>Online-Portal</option><option>ELSTER</option>
              </select>
            </div>
            <div className="field"><label>Empfänger *</label><input className="input" value={form.empfaengerName} onChange={(e) => setForm({ ...form, empfaengerName: e.target.value })} /></div>
            <div className="field"><label>Journal-Titel *</label><input className="input" value={form.titel} onChange={(e) => setForm({ ...form, titel: e.target.value })} /></div>
            <div className="field col-span-2"><label>Anschrift</label><textarea className="textarea" style={{ minHeight: 54 }} value={form.empfaengerAnschrift} onChange={(e) => setForm({ ...form, empfaengerAnschrift: e.target.value })} /></div>
            <div className="field"><label>Aktenzeichen / Vertragsnr.</label><input className="input mono" value={form.aktenzeichen} onChange={(e) => setForm({ ...form, aktenzeichen: e.target.value })} /></div>
            <div className="field"><label>Fax / E-Mail</label><input className="input" value={form.empfaengerFax || form.empfaengerEmail} onChange={(e) => setForm({ ...form, empfaengerFax: e.target.value })} /></div>
            <div className="field"><label>Betreff *</label><input className="input" value={form.betreff} onChange={(e) => setForm({ ...form, betreff: e.target.value })} /></div>
            <div className="field"><label>Ausgabeformat</label>
              <select className="select" value={form.format} onChange={(e) => setForm({ ...form, format: e.target.value })}>
                <option value="gesamt_pdf">Gesamt-PDF (Anschreiben + Deckblatt + Anlagen)</option>
                <option value="pdf">DIN-5008 PDF</option>
                <option value="docx">Word-Datei (.docx)</option>
                <option value="eml">E-Mail-Entwurf (.eml)</option>
              </select>
            </div>
            <div className="field col-span-2"><label>Brieftext</label><textarea className="textarea" style={{ minHeight: 150 }} value={form.text} onChange={(e) => setForm({ ...form, text: e.target.value })} /></div>
            <div className="field"><label>Anlagen (optional)</label><input type="file" multiple className="input" onChange={(e) => setFiles(Array.from(e.target.files || []))} /></div>
            <div className="field-check"><input id="incB" type="checkbox" checked={form.includeBank} onChange={(e) => setForm({ ...form, includeBank: e.target.checked })} /><label htmlFor="incB" style={{ margin: 0 }}>Bankverbindung in Fußzeile</label></div>
          </div>
        </Modal>
      )}

      {editJ && (
        <Modal title={`Journaleintrag ${editJ.svNr} bearbeiten`} onClose={() => setEditJ(null)} footer={
          <>
            <button className="btn" onClick={() => setEditJ(null)}>Abbrechen</button>
            <button className="btn btn-primary" onClick={async () => {
              try { await api.updateJournal(editJ.id, editJ); toast("Journaleintrag gespeichert", "ok"); setEditJ(null); load(); } catch (e: any) { toast(e.message, "err"); }
            }}>Speichern</button>
          </>
        }>
          <div className="form-grid">
            <div className="field col-span-2"><label>Titel</label><input className="input" value={editJ.titel} onChange={(e) => setEditJ({ ...editJ, titel: e.target.value })} /></div>
            <div className="field"><label>Datum</label><input type="date" className="input" value={editJ.datum} onChange={(e) => setEditJ({ ...editJ, datum: e.target.value })} /></div>
            <div className="field"><label>Status</label><select className="select" value={editJ.status} onChange={(e) => setEditJ({ ...editJ, status: e.target.value })}><option>Entwurf</option><option>Erstellt</option><option>Versendet (Nachweis hinterlegt)</option><option>Beantwortet</option></select></div>
            <div className="field"><label>Partner</label><input className="input" value={editJ.partner} onChange={(e) => setEditJ({ ...editJ, partner: e.target.value })} /></div>
            <div className="field"><label>Aktenzeichen</label><input className="input mono" value={editJ.aktenzeichen} onChange={(e) => setEditJ({ ...editJ, aktenzeichen: e.target.value })} /></div>
            <div className="field col-span-2"><label>Inhalt / Gesprächsnotiz</label><textarea className="textarea" value={editJ.inhalt} onChange={(e) => setEditJ({ ...editJ, inhalt: e.target.value })} /></div>
          </div>
        </Modal>
      )}

      {delJ && (
        <ConfirmModal title="Journaleintrag löschen?" message={`Eintrag ${delJ.svNr} (${delJ.titel}) wirklich löschen?`} danger confirmLabel="Löschen" onCancel={() => setDelJ(null)} onConfirm={async () => {
          try { await api.deleteJournal(delJ.id); toast("Gelöscht", "ok"); setDelJ(null); setSel(null); load(); } catch (e: any) { toast(e.message, "err"); }
        }} />
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* 3. BERICHTSZENTRALE, AUDIT & NUMMERNKREISE                          */
/* ------------------------------------------------------------------ */
export function BerichteAuditView({ personId }: { personId: number }) {
  const [audit, setAudit] = useState<any[]>([]);
  const [nk, setNk] = useState<any[]>([]);
  useEffect(() => {
    api.audit().then(setAudit).catch(() => {});
    api.nummernkreise().then(setNk).catch(() => {});
  }, []);
  const q = personId ? `?personId=${personId}` : "";
  return (
    <div>
      <div className="page-head"><div><h1 className="page-title">Berichte, Audit &amp; Nummernkreise</h1><p className="page-sub">A4-PDF-Berichtszentrale im Klassisch-Enterprise-Design</p></div></div>
      <div className="card">
        <div className="card-head"><h2 className="card-title">PDF-Exporte</h2></div>
        <div className="card-body" style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <a className="btn btn-primary" href={`/api/berichte/rechnungen.pdf${q}`} target="_blank" rel="noreferrer">Rechnungseingangsbuch PDF</a>
          <a className="btn" href={`/api/berichte/forderungen.pdf${q}`} target="_blank" rel="noreferrer">Forderungen PDF</a>
          <a className="btn" href="/api/berichte/audit.pdf" target="_blank" rel="noreferrer">Audit-Protokoll PDF</a>
        </div>
      </div>
      <div className="grid-2">
        <div className="card">
          <div className="card-head"><h2 className="card-title">Nummernkreise</h2></div>
          <table className="tbl">
            <thead><tr><th>Bereich</th><th>Präfix</th><th>Jahr</th><th className="num">Aktuell</th></tr></thead>
            <tbody>{nk.map((x) => <tr key={x.id}><td>{x.name}</td><td className="mono">{x.praefix}</td><td>{x.jahr || "fortl."}</td><td className="num">{x.aktuell}</td></tr>)}</tbody>
          </table>
        </div>
        <div className="card">
          <div className="card-head"><h2 className="card-title">Letzte Audit-Einträge</h2></div>
          <div className="table-wrap" style={{ maxHeight: 360 }}>
            <table className="tbl">
              <thead><tr><th>Zeit</th><th>Modul</th><th>Aktion</th><th>Details</th></tr></thead>
              <tbody>{audit.slice(0, 40).map((a) => <tr key={a.id}><td className="num">{fmtDate(a.zeitpunkt)}</td><td><Pill label={a.modul} /></td><td>{a.aktion}</td><td className="muted">{a.objektNr} · {a.details}</td></tr>)}</tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
}

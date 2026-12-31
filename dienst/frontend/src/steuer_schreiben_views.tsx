import React, { useEffect, useState } from "react";
import { api, Beteiligter, fmtDate, fmtEur, JournalItem, Person, Steuerakte, triggerDownload } from "./api";
import { Modal, Pill } from "./ui";

type ToastFn = (text: string, kind?: "ok" | "err" | "info") => void;

export function SteuerView({ personen, personId, toast }: { personen: Person[]; personId: number; toast: ToastFn }) {
  const [rows, setRows] = useState<Steuerakte[]>([]);
  const [showNew, setShowNew] = useState(false);
  const [form, setForm] = useState({ vz: String(new Date().getFullYear() - 1), steuerart: "Einkommensteuer", finanzamt: "", steuernummer: "", abgabefristAm: "", personId: String(personId || "") });
  const load = () => api.steuer(personId).then(setRows).catch((e) => toast(e.message, "err"));
  useEffect(() => { load(); }, [personId]);

  return (
    <div>
      <div className="page-head">
        <div>
          <h1 className="page-title">Steuerakten (nach Veranlagungszeitraum)</h1>
          <p className="page-sub">Getrennt von Vertragsakten · Eigene Ablageordner je VZ (`Steuerakten/VZ_YYYY`)</p>
        </div>
        <button className="btn btn-primary" onClick={() => setShowNew(true)}>+ Steuerakte anlegen</button>
      </div>
      <div className="card">
        <div className="table-wrap">
          <table className="tbl">
            <thead><tr><th>Nr.</th><th>VZ</th><th>Steuerart / Finanzamt</th><th>Person</th><th>Abgabefrist</th><th className="num">Ergebnis</th><th>Status</th><th>PDF</th></tr></thead>
            <tbody>
              {rows.length === 0 && <tr><td colSpan={8} className="muted">Keine Steuerakten angelegt.</td></tr>}
              {rows.map((s) => (
                <tr key={s.id}>
                  <td className="mono">{s.aktenNr}</td>
                  <td><Pill label={`VZ ${s.vz}`} tone="info" /></td>
                  <td><strong>{s.steuerart}</strong><div className="muted" style={{ fontSize: 11.5 }}>{s.finanzamt || "–"} · {s.steuernummer || "–"}</div></td>
                  <td>{s.personName || "–"}</td>
                  <td className="num">{fmtDate(s.abgabefristAm)}</td>
                  <td className="num">{fmtEur(s.ergebnisBetrag)}</td>
                  <td><Pill label={s.status} /></td>
                  <td><a className="btn btn-sm" href={`/api/steuer/${s.id}/pdf`} target="_blank" rel="noreferrer">PDF</a></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
      {showNew && (
        <Modal title="Neue Steuerakte (VZ) anlegen" onClose={() => setShowNew(false)} footer={
          <>
            <button className="btn" onClick={() => setShowNew(false)}>Abbrechen</button>
            <button className="btn btn-primary" onClick={async () => {
              try {
                const r = await api.createSteuer({ ...form, personId: Number(form.personId || 0) });
                toast(`Steuerakte ${r.aktenNr} (VZ ${form.vz}) erstellt`, "ok"); setShowNew(false); load();
              } catch (e: any) { toast(e.message, "err"); }
            }}>Anlegen</button>
          </>
        }>
          <div className="form-grid">
            <div className="field"><label>Veranlagungszeitraum (VZ) *</label><input className="input" placeholder="2025" value={form.vz} onChange={(e) => setForm({ ...form, vz: e.target.value })} /></div>
            <div className="field"><label>Steuerart</label>
              <select className="select" value={form.steuerart} onChange={(e) => setForm({ ...form, steuerart: e.target.value })}>
                <option>Einkommensteuer</option><option>Umsatzsteuer</option><option>Gewerbesteuer</option><option>Feststellungserklärung</option><option>Einspruchsverfahren (AO)</option><option>Sonstige Steuerakte</option>
              </select>
            </div>
            <div className="field"><label>Finanzamt</label><input className="input" value={form.finanzamt} onChange={(e) => setForm({ ...form, finanzamt: e.target.value })} /></div>
            <div className="field"><label>Steuernummer</label><input className="input" value={form.steuernummer} onChange={(e) => setForm({ ...form, steuernummer: e.target.value })} /></div>
            <div className="field"><label>Abgabefrist</label><input type="date" className="input" value={form.abgabefristAm} onChange={(e) => setForm({ ...form, abgabefristAm: e.target.value })} /></div>
            <div className="field"><label>Person</label>
              <select className="select" value={form.personId} onChange={(e) => setForm({ ...form, personId: e.target.value })}>
                <option value="">— allgemein —</option>{personen.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            </div>
          </div>
        </Modal>
      )}
    </div>
  );
}

/* Schriftverkehr, DIN-5008-/Gesamt-PDF, Fax & Versandnachweis */
export function SchreibenView({ beteiligte, personId, toast }: { beteiligte: Beteiligter[]; personId: number; toast: ToastFn }) {
  const [journal, setJournal] = useState<JournalItem[]>([]);
  const [showNew, setShowNew] = useState(false);
  const [files, setFiles] = useState<File[]>([]);
  const [form, setForm] = useState({
    titel: "", empfaengerName: "", empfaengerAnschrift: "", empfaengerEmail: "", empfaengerFax: "",
    kanal: "Fax", aktenzeichen: "", meinZeichen: "", betreff: "", text: "", format: "gesamt_pdf", includeBank: true,
  });

  const load = () => api.journal(personId).then(setJournal).catch((e) => toast(e.message, "err"));
  useEffect(() => { load(); }, [personId]);

  return (
    <div>
      <div className="page-head">
        <div>
          <h1 className="page-title">Schriftverkehr &amp; Versandnachweise</h1>
          <p className="page-sub">DIN-5008-Brief, verlustfreies Gesamt-PDF, DOCX &amp; EML · Jedes Schreiben erzeugt automatisch einen Journal-Eintrag · Sendebericht-Upload für Fax/E-Mail</p>
        </div>
        <button className="btn btn-primary" onClick={() => setShowNew(true)}>+ Schreiben erstellen</button>
      </div>

      <div className="card">
        <div className="table-wrap">
          <table className="tbl">
            <thead><tr><th>SV-Nr.</th><th>Datum</th><th>Betreff / Partner</th><th>Kanal</th><th>Status</th><th>Versandnachweis</th></tr></thead>
            <tbody>
              {journal.length === 0 && <tr><td colSpan={6} className="muted">Noch kein Schriftverkehr protokolliert.</td></tr>}
              {journal.map((j) => (
                <tr key={j.id}>
                  <td className="mono">{j.svNr}</td>
                  <td className="num">{fmtDate(j.datum)}</td>
                  <td><strong>{j.titel}</strong><div className="muted" style={{ fontSize: 11.5 }}>{j.partner} {j.aktenzeichen ? `· AZ: ${j.aktenzeichen}` : ""}</div></td>
                  <td><Pill label={j.kanal} /></td>
                  <td><Pill label={j.status} /></td>
                  <td>
                    {j.versandnachweisLink ? (
                      <a href={j.versandnachweisLink} target="_blank" rel="noreferrer">{j.versandnachweisName || "Nachweis ↗"}</a>
                    ) : (
                      <label className="btn btn-sm" style={{ cursor: "pointer" }}>
                        Sendebericht hochladen
                        <input type="file" hidden onChange={async (e) => {
                          const f = e.target.files?.[0];
                          if (!f) return;
                          try {
                            await api.uploadVersandnachweis(j.id, f, j.kanal);
                            toast("Versandnachweis gespeichert", "ok"); load();
                          } catch (err: any) { toast(err.message, "err"); }
                        }} />
                      </label>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {showNew && (
        <Modal title="Schreiben erstellen (DIN 5008 / Gesamt-PDF)" onClose={() => setShowNew(false)} footer={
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
                if (b) setForm((f) => ({ ...f, empfaengerName: b.name, empfaengerAnschrift: b.anschrift, empfaengerEmail: b.email, empfaengerFax: b.fax, aktenzeichen: b.aktenzeichen }));
              }}>
                <option value="">— manuell —</option>{beteiligte.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
              </select>
            </div>
            <div className="field"><label>Versandkanal</label>
              <select className="select" value={form.kanal} onChange={(e) => setForm({ ...form, kanal: e.target.value })}>
                <option>Fax</option><option>E-Mail</option><option>Brief / Post</option><option>Einschreiben</option><option>Online-Portal</option>
              </select>
            </div>
            <div className="field"><label>Empfänger *</label><input className="input" value={form.empfaengerName} onChange={(e) => setForm({ ...form, empfaengerName: e.target.value })} /></div>
            <div className="field"><label>Journal-Titel *</label><input className="input" value={form.titel} onChange={(e) => setForm({ ...form, titel: e.target.value })} /></div>
            <div className="field col-span-2"><label>Anschrift</label><textarea className="textarea" style={{ minHeight: 54 }} value={form.empfaengerAnschrift} onChange={(e) => setForm({ ...form, empfaengerAnschrift: e.target.value })} /></div>
            <div className="field"><label>E-Mail</label><input className="input" value={form.empfaengerEmail} onChange={(e) => setForm({ ...form, empfaengerEmail: e.target.value })} /></div>
            <div className="field"><label>Fax-Nummer</label><input className="input" value={form.empfaengerFax} onChange={(e) => setForm({ ...form, empfaengerFax: e.target.value })} /></div>
            <div className="field"><label>Betreff *</label><input className="input" value={form.betreff} onChange={(e) => setForm({ ...form, betreff: e.target.value })} /></div>
            <div className="field"><label>Ausgabeformat</label>
              <select className="select" value={form.format} onChange={(e) => setForm({ ...form, format: e.target.value })}>
                <option value="gesamt_pdf">Gesamt-PDF (Anschreiben + Deckblatt + Anlagen)</option>
                <option value="pdf">DIN-5008 PDF</option>
                <option value="docx">Word-Datei (.docx)</option>
                <option value="eml">E-Mail-Entwurf (.eml)</option>
              </select>
            </div>
            <div className="field col-span-2"><label>Brieftext</label><textarea className="textarea" style={{ minHeight: 110 }} value={form.text} onChange={(e) => setForm({ ...form, text: e.target.value })} /></div>
            <div className="field"><label>Anlagen (optional)</label><input type="file" multiple className="input" onChange={(e) => setFiles(Array.from(e.target.files || []))} /></div>
            <div className="field-check"><input id="incB" type="checkbox" checked={form.includeBank} onChange={(e) => setForm({ ...form, includeBank: e.target.checked })} /><label htmlFor="incB" style={{ margin: 0 }}>Bankverbindung in Fußzeile</label></div>
          </div>
        </Modal>
      )}
    </div>
  );
}

/* Berichtszentrale, Audit & Nummernkreise */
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

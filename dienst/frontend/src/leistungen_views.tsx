import React, { useEffect, useState } from "react";
import { api, Bescheid, Beteiligter, fmtDate, fmtEur, FristItem, Leistungsakte, Meta, Person, Rechtsbehelf, ZahlungItem } from "./api";
import { Kpi, Modal, Pill } from "./ui";

type ToastFn = (text: string, kind?: "ok" | "err" | "info") => void;

export function LeistungsaktenView({ meta, personen, beteiligte, personId, toast }: { meta: Meta; personen: Person[]; beteiligte: Beteiligter[]; personId: number; toast: ToastFn }) {
  const [rows, setRows] = useState<Leistungsakte[]>([]);
  const [sel, setSel] = useState<Leistungsakte | null>(null);
  const [bescheide, setBescheide] = useState<Bescheid[]>([]);
  const [showNew, setShowNew] = useState(false);
  const [form, setForm] = useState({ titel: "", leistungsart: "Bürgergeld", rechtsgebiet: "SGB II", behoerde: "", beteiligterId: "", aktenzeichen: "", antragAm: meta.today, bwzVon: "", bwzBis: "", betragMonat: "", personId: String(personId || ""), prioritaet: "Normal" });

  const load = () => api.leistungen(personId).then((r) => { setRows(r); if (sel) setSel(r.find((x) => x.id === sel.id) || null); }).catch((e) => toast(e.message, "err"));
  useEffect(() => { load(); }, [personId]);
  useEffect(() => {
    if (sel) api.bescheide(personId, sel.id).then(setBescheide).catch(() => setBescheide([]));
    else setBescheide([]);
  }, [sel?.id]);

  return (
    <div>
      <div className="page-head">
        <div>
          <h1 className="page-title">Leistungsakten (F-YYYY-XXXX)</h1>
          <p className="page-sub">Antragstellung bis Auszahlung · § 88 SGG Untätigkeitsprüfung · Bescheide &amp; PDF-Akte</p>
        </div>
        <button className="btn btn-primary" onClick={() => { setForm((f) => ({ ...f, personId: String(personId || "") })); setShowNew(true); }}>+ Leistungsakte anlegen</button>
      </div>
      <div className="split">
        <div className="card">
          <div className="table-wrap">
            <table className="tbl">
              <thead><tr><th>Akten-Nr.</th><th>Leistung / Behörde</th><th>Person</th><th className="num">€/Monat</th><th>Status</th></tr></thead>
              <tbody>
                {rows.length === 0 && <tr><td colSpan={5} className="muted">Keine Leistungsakten für die gewählte Person.</td></tr>}
                {rows.map((l) => (
                  <tr key={l.id} className={`clickable ${sel?.id === l.id ? "selected" : ""}`} onClick={() => setSel(l)}>
                    <td className="mono">{l.aktenNr}</td>
                    <td><strong>{l.titel}</strong><div className="muted" style={{ fontSize: 11.5 }}>{l.leistungsart} · {l.behoerde || "–"}</div></td>
                    <td>{l.personName || "–"}</td>
                    <td className="num">{fmtEur(l.betragMonat)}</td>
                    <td>
                      <Pill label={l.status} />
                      {l.untaetigkeit?.faellig && <div style={{ marginTop: 2 }}><Pill label="§ 88 SGG!" tone="err" /></div>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
        <div className="card">
          <div className="card-head">
            <h2 className="card-title">{sel ? `${sel.aktenNr} · ${sel.titel}` : "Akte auswählen"}</h2>
            {sel && <a className="btn btn-sm btn-primary" href={`/api/leistungen/${sel.id}/pdf`} target="_blank" rel="noreferrer">Akte PDF</a>}
          </div>
          {!sel ? <div className="card-body muted">Wählen Sie links eine Leistungsakte.</div> : (
            <div className="card-body">
              {sel.untaetigkeit && (
                <div className={`banner ${sel.untaetigkeit.faellig ? "banner-err" : "banner-info"}`}>{sel.untaetigkeit.hinweis}</div>
              )}
              <div className="form-grid" style={{ marginBottom: 12 }}>
                <div><span className="muted">Behörde:</span> <strong>{sel.behoerde || "–"}</strong></div>
                <div><span className="muted">Aktenzeichen:</span> <span className="mono">{sel.aktenzeichen || "–"}</span></div>
                <div><span className="muted">Antrag am:</span> {fmtDate(sel.antragAm)}</div>
                <div><span className="muted">BWZ:</span> {fmtDate(sel.bwzVon)} – {fmtDate(sel.bwzBis)}</div>
              </div>
              <h3 style={{ fontSize: 12.5, margin: "8px 0 6px" }}>Zugeordnete Bescheide ({bescheide.length})</h3>
              <ul style={{ margin: 0, paddingLeft: 18 }}>
                {bescheide.length === 0 && <li className="muted">Noch keine Bescheide erfasst.</li>}
                {bescheide.map((b) => (
                  <li key={b.id}>{fmtDate(b.bescheiddatum)} · <strong>{b.titel}</strong> ({fmtEur(b.betragMonat)}/Mon.) {b.rechtsbehelfsfristAm ? `– Frist: ${fmtDate(b.rechtsbehelfsfristAm)}` : ""}</li>
                ))}
              </ul>
            </div>
          )}
        </div>
      </div>

      {showNew && (
        <Modal title="Neue Leistungsakte anlegen" onClose={() => setShowNew(false)} footer={
          <>
            <button className="btn" onClick={() => setShowNew(false)}>Abbrechen</button>
            <button className="btn btn-primary" onClick={async () => {
              try {
                const r = await api.createLeistung({ ...form, personId: Number(form.personId || 0), beteiligterId: Number(form.beteiligterId || 0) });
                toast(`Leistungsakte ${r.aktenNr} angelegt`, "ok"); setShowNew(false); load();
              } catch (e: any) { toast(e.message, "err"); }
            }}>Anlegen</button>
          </>
        }>
          <div className="form-grid">
            <div className="field"><label>Leistungsart</label>
              <select className="select" value={form.leistungsart} onChange={(e) => setForm({ ...form, leistungsart: e.target.value })}>
                {meta.rules.leistungsarten.map((l) => <option key={l}>{l}</option>)}
              </select>
            </div>
            <div className="field"><label>Rechtsgebiet</label>
              <select className="select" value={form.rechtsgebiet} onChange={(e) => setForm({ ...form, rechtsgebiet: e.target.value })}>
                <option>SGB II</option><option>SGB III</option><option>SGB VIII</option><option>SGB IX</option><option>SGB XII</option><option>WoGG</option><option>BKGG</option><option>EStG</option><option>UVG</option>
              </select>
            </div>
            <div className="field"><label>Titel *</label><input className="input" value={form.titel} onChange={(e) => setForm({ ...form, titel: e.target.value })} /></div>
            <div className="field"><label>Person *</label>
              <select className="select" value={form.personId} onChange={(e) => setForm({ ...form, personId: e.target.value })}>
                <option value="">— bitte wählen —</option>{personen.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            </div>
            <div className="field"><label>Behörde (Kontakte)</label>
              <select className="select" value={form.beteiligterId} onChange={(e) => {
                const b = beteiligte.find((x) => x.id === Number(e.target.value));
                setForm({ ...form, beteiligterId: e.target.value, behoerde: b?.name || form.behoerde, aktenzeichen: b?.aktenzeichen || form.aktenzeichen });
              }}>
                <option value="">— manuell —</option>{beteiligte.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
              </select>
            </div>
            <div className="field"><label>Aktenzeichen</label><input className="input" value={form.aktenzeichen} onChange={(e) => setForm({ ...form, aktenzeichen: e.target.value })} /></div>
            <div className="field"><label>Antrag am</label><input type="date" className="input" value={form.antragAm} onChange={(e) => setForm({ ...form, antragAm: e.target.value })} /></div>
            <div className="field"><label>Betrag / Monat (€)</label><input className="input" value={form.betragMonat} onChange={(e) => setForm({ ...form, betragMonat: e.target.value })} /></div>
            <div className="field"><label>BWZ von</label><input type="date" className="input" value={form.bwzVon} onChange={(e) => setForm({ ...form, bwzVon: e.target.value })} /></div>
            <div className="field"><label>BWZ bis</label><input type="date" className="input" value={form.bwzBis} onChange={(e) => setForm({ ...form, bwzBis: e.target.value })} /></div>
          </div>
        </Modal>
      )}
    </div>
  );
}

/* Bescheide + Bescheidvergleich + Monatsbeträge */
export function BescheideView({ personId, meta, personen, toast }: { personId: number; meta: Meta; personen: Person[]; toast: ToastFn }) {
  const [rows, setRows] = useState<Bescheid[]>([]);
  const [akten, setAkten] = useState<Leistungsakte[]>([]);
  const [altId, setAltId] = useState("");
  const [neuId, setNeuId] = useState("");
  const [vgl, setVgl] = useState<any>(null);
  const [showNew, setShowNew] = useState(false);
  const [form, setForm] = useState({ titel: "", leistungsakteId: "", bescheidart: "Bewilligungsbescheid", bescheiddatum: meta.today, zugangAm: "", betragMonat: "", vorlaeufig: false, personId: String(personId || ""), monatsJson: "" });

  const load = () => {
    api.bescheide(personId).then(setRows).catch((e) => toast(e.message, "err"));
    api.leistungen(personId).then(setAkten).catch(() => {});
  };
  useEffect(() => { load(); }, [personId]);

  return (
    <div>
      <div className="page-head">
        <div>
          <h1 className="page-title">Bescheide &amp; Bescheidvergleich</h1>
          <p className="page-sub">Automatische Widerspruchsfrist (SGB X / § 193 BGB) · Monatsbeträge &amp; Differenz-PDF</p>
        </div>
        <button className="btn btn-primary" onClick={() => setShowNew(true)}>+ Bescheid erfassen</button>
      </div>

      <div className="card">
        <div className="card-head"><h2 className="card-title">Bescheidvergleich (vorläufig vs. endgültig / geändert)</h2></div>
        <div className="card-body">
          <div className="toolbar" style={{ marginBottom: 10 }}>
            <select className="select" style={{ width: 260 }} value={altId} onChange={(e) => setAltId(e.target.value)}>
              <option value="">Alter Bescheid …</option>{rows.map((b) => <option key={b.id} value={b.id}>{fmtDate(b.bescheiddatum)} · {b.titel}</option>)}
            </select>
            <select className="select" style={{ width: 260 }} value={neuId} onChange={(e) => setNeuId(e.target.value)}>
              <option value="">Neuer Bescheid …</option>{rows.map((b) => <option key={b.id} value={b.id}>{fmtDate(b.bescheiddatum)} · {b.titel}</option>)}
            </select>
            <button className="btn btn-primary" disabled={!altId || !neuId} onClick={async () => {
              try { setVgl(await api.vergleichBescheide(Number(altId), Number(neuId))); } catch (e: any) { toast(e.message, "err"); }
            }}>Vergleichen</button>
            {vgl && <a className="btn" href={`/api/bescheide/vergleich/pdf?altId=${altId}&neuId=${neuId}`} target="_blank" rel="noreferrer">Vergleich PDF</a>}
          </div>
          {vgl && (
            <div>
              <div className="kpi-grid">
                <Kpi label="Summe alt" value={fmtEur(vgl.summeAlt)} />
                <Kpi label="Summe neu" value={fmtEur(vgl.summeNeu)} />
                <Kpi label="Differenz" value={fmtEur(vgl.differenzGesamt)} hint={vgl.bewertung} tone={vgl.differenzGesamt > 0 ? "ok" : (vgl.differenzGesamt < 0 ? "err" : undefined)} />
              </div>
              <table className="tbl">
                <thead><tr><th>Monat</th><th className="num">Alt</th><th className="num">Neu</th><th className="num">Differenz</th></tr></thead>
                <tbody>{vgl.zeilen.map((z: any) => <tr key={z.monat}><td className="mono">{z.monat}</td><td className="num">{fmtEur(z.alt)}</td><td className="num">{fmtEur(z.neu)}</td><td className="num"><strong>{fmtEur(z.differenz)}</strong></td></tr>)}</tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      <div className="card">
        <div className="table-wrap">
          <table className="tbl">
            <thead><tr><th>Datum</th><th>Titel</th><th>Art</th><th className="num">€/Monat</th><th>Frist bis</th><th>Status</th></tr></thead>
            <tbody>
              {rows.length === 0 && <tr><td colSpan={6} className="muted">Keine Bescheide erfasst.</td></tr>}
              {rows.map((b) => (
                <tr key={b.id}>
                  <td className="num">{fmtDate(b.bescheiddatum)}</td>
                  <td><strong>{b.titel}</strong> {b.vorlaeufig && <Pill label="Vorläufig" tone="warn" />}</td>
                  <td>{b.bescheidart}</td>
                  <td className="num">{fmtEur(b.betragMonat)}</td>
                  <td className="num">{fmtDate(b.rechtsbehelfsfristAm)}</td>
                  <td><Pill label={b.status} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {showNew && (
        <Modal title="Bescheid erfassen" onClose={() => setShowNew(false)} footer={
          <>
            <button className="btn" onClick={() => setShowNew(false)}>Abbrechen</button>
            <button className="btn btn-primary" onClick={async () => {
              try {
                let mb = {};
                if (form.monatsJson.trim()) mb = JSON.parse(form.monatsJson);
                await api.createBescheid({ ...form, personId: Number(form.personId || 0), leistungsakteId: Number(form.leistungsakteId || 0), monatsbetraege: mb, fristAutomatisch: true, fristAnlegen: true });
                toast("Bescheid & Widerspruchsfrist angelegt", "ok"); setShowNew(false); load();
              } catch (e: any) { toast(e.message, "err"); }
            }}>Speichern</button>
          </>
        }>
          <div className="form-grid">
            <div className="field"><label>Leistungsakte</label>
              <select className="select" value={form.leistungsakteId} onChange={(e) => setForm({ ...form, leistungsakteId: e.target.value })}>
                <option value="">— wählen —</option>{akten.map((a) => <option key={a.id} value={a.id}>{a.aktenNr} · {a.titel}</option>)}
              </select>
            </div>
            <div className="field"><label>Bescheidart</label>
              <select className="select" value={form.bescheidart} onChange={(e) => setForm({ ...form, bescheidart: e.target.value })}>
                <option>Bewilligungsbescheid</option><option>Vorläufiger Bescheid</option><option>Änderungsbescheid</option><option>Endgültiger Bescheid</option><option>Ablehnungsbescheid</option><option>Aufhebungs- / Erstattungsbescheid</option>
              </select>
            </div>
            <div className="field col-span-2"><label>Titel *</label><input className="input" value={form.titel} onChange={(e) => setForm({ ...form, titel: e.target.value })} /></div>
            <div className="field"><label>Bescheiddatum</label><input type="date" className="input" value={form.bescheiddatum} onChange={(e) => setForm({ ...form, bescheiddatum: e.target.value })} /></div>
            <div className="field"><label>Zugang am (leer = +4T-Fiktion)</label><input type="date" className="input" value={form.zugangAm} onChange={(e) => setForm({ ...form, zugangAm: e.target.value })} /></div>
            <div className="field"><label>Betrag / Monat (€)</label><input className="input" value={form.betragMonat} onChange={(e) => setForm({ ...form, betragMonat: e.target.value })} /></div>
            <div className="field"><label>Person</label>
              <select className="select" value={form.personId} onChange={(e) => setForm({ ...form, personId: e.target.value })}>
                <option value="">—</option>{personen.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            </div>
            <div className="field col-span-2"><label>Monatsbeträge JSON (optional, z. B. {"{\"2026-01\": 563, \"2026-02\": 563}"})</label>
              <textarea className="textarea mono" value={form.monatsJson} onChange={(e) => setForm({ ...form, monatsJson: e.target.value })} />
            </div>
            <div className="field-check col-span-2" style={{ paddingTop: 0 }}>
              <input id="vorl" type="checkbox" checked={form.vorlaeufig} onChange={(e) => setForm({ ...form, vorlaeufig: e.target.checked })} />
              <label htmlFor="vorl" style={{ margin: 0 }}>Vorläufiger Bescheid</label>
            </div>
          </div>
        </Modal>
      )}
    </div>
  );
}

/* Rechtsbehelfe (§ 88 SGG Monitor) */
export function RechtsbehelfeView({ meta, personId, toast }: { meta: Meta; personId: number; toast: ToastFn }) {
  const [rows, setRows] = useState<Rechtsbehelf[]>([]);
  const [akten, setAkten] = useState<Leistungsakte[]>([]);
  const [showNew, setShowNew] = useState(false);
  const [form, setForm] = useState({ titel: "", art: "Widerspruch", leistungsakteId: "", eingereichtAm: meta.today, versandart: "Fax", aktenzeichen: "" });
  const load = () => {
    api.rechtsbehelfe(personId).then(setRows).catch((e) => toast(e.message, "err"));
    api.leistungen(personId).then(setAkten).catch(() => {});
  };
  useEffect(() => { load(); }, [personId]);

  return (
    <div>
      <div className="page-head">
        <div>
          <h1 className="page-title">Rechtsbehelfe &amp; Untätigkeits-Monitor</h1>
          <p className="page-sub">Widersprüche, Überprüfungsanträge (§ 44 SGB X), Klagen &amp; § 88 SGG (3 Mon. Widerspruch / 6 Mon. Antrag)</p>
        </div>
        <button className="btn btn-primary" onClick={() => setShowNew(true)}>+ Rechtsbehelf anlegen</button>
      </div>
      <div className="card">
        <div className="table-wrap">
          <table className="tbl">
            <thead><tr><th>Nr.</th><th>Art / Titel</th><th>Eingereicht</th><th>Status</th><th>§ 88 SGG</th></tr></thead>
            <tbody>
              {rows.length === 0 && <tr><td colSpan={5} className="muted">Keine Rechtsbehelfe erfasst.</td></tr>}
              {rows.map((r) => (
                <tr key={r.id}>
                  <td className="mono">{r.rbNr}</td>
                  <td><strong>{r.titel}</strong><div className="muted" style={{ fontSize: 11.5 }}>{r.art} · {r.versandart}</div></td>
                  <td className="num">{fmtDate(r.eingereichtAm)}</td>
                  <td><Pill label={r.status} /></td>
                  <td>{r.untaetigkeit ? <Pill label={r.untaetigkeit.faellig ? "Klage zulässig!" : `noch ${r.untaetigkeit.tage} T.`} tone={r.untaetigkeit.faellig ? "err" : "info"} /> : "–"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
      {showNew && (
        <Modal title="Rechtsbehelf erfassen" onClose={() => setShowNew(false)} footer={
          <>
            <button className="btn" onClick={() => setShowNew(false)}>Abbrechen</button>
            <button className="btn btn-primary" onClick={async () => {
              try {
                await api.createRechtsbehelf({ ...form, personId, leistungsakteId: Number(form.leistungsakteId || 0) });
                toast("Rechtsbehelf angelegt", "ok"); setShowNew(false); load();
              } catch (e: any) { toast(e.message, "err"); }
            }}>Speichern</button>
          </>
        }>
          <div className="form-grid">
            <div className="field"><label>Art</label>
              <select className="select" value={form.art} onChange={(e) => setForm({ ...form, art: e.target.value })}>
                {meta.rules.rechtsbehelf_arten.map((a) => <option key={a}>{a}</option>)}
              </select>
            </div>
            <div className="field"><label>Leistungsakte</label>
              <select className="select" value={form.leistungsakteId} onChange={(e) => setForm({ ...form, leistungsakteId: e.target.value })}>
                <option value="">— wählen —</option>{akten.map((a) => <option key={a.id} value={a.id}>{a.aktenNr} · {a.titel}</option>)}
              </select>
            </div>
            <div className="field col-span-2"><label>Titel *</label><input className="input" value={form.titel} onChange={(e) => setForm({ ...form, titel: e.target.value })} /></div>
            <div className="field"><label>Eingereicht am</label><input type="date" className="input" value={form.eingereichtAm} onChange={(e) => setForm({ ...form, eingereichtAm: e.target.value })} /></div>
            <div className="field"><label>Versandart</label>
              <select className="select" value={form.versandart} onChange={(e) => setForm({ ...form, versandart: e.target.value })}><option>Fax</option><option>Post</option><option>Einschreiben</option><option>E-Mail</option><option>Online-Portal</option></select>
            </div>
          </div>
        </Modal>
      )}
    </div>
  );
}

/* Fristen & Fristenrechner */
export function FristenView({ meta, personId, toast }: { meta: Meta; personId: number; toast: ToastFn }) {
  const [rows, setRows] = useState<FristItem[]>([]);
  const [calc, setCalc] = useState({ ereignisDatum: meta.today, rechtsgebiet: "SGB", bekanntgabeFiktion: true, monate: "1", tage: "0" });
  const [res, setRes] = useState<any>(null);
  const load = () => api.fristen(personId).then(setRows).catch((e) => toast(e.message, "err"));
  useEffect(() => { load(); }, [personId]);

  return (
    <div>
      <div className="page-head">
        <div>
          <h1 className="page-title">Fristen, Aufgaben &amp; Fristenrechner</h1>
          <p className="page-sub">Gesetzliche Berechnung nach SGB X / AO inkl. Zugangsfiktion &amp; § 193 BGB Wochenendverschiebung</p>
        </div>
      </div>
      <div className="card">
        <div className="card-head"><h2 className="card-title">Fristenrechner</h2></div>
        <div className="card-body">
          <div className="toolbar">
            <input type="date" className="input" style={{ width: 155 }} value={calc.ereignisDatum} onChange={(e) => setCalc({ ...calc, ereignisDatum: e.target.value })} />
            <select className="select" style={{ width: 110 }} value={calc.rechtsgebiet} onChange={(e) => setCalc({ ...calc, rechtsgebiet: e.target.value })}><option>SGB</option><option>AO</option><option>BGB</option></select>
            <input type="number" className="input" style={{ width: 90 }} value={calc.monate} onChange={(e) => setCalc({ ...calc, monate: e.target.value })} placeholder="Mon." />
            <label style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 12.5 }}>
              <input type="checkbox" checked={calc.bekanntgabeFiktion} onChange={(e) => setCalc({ ...calc, bekanntgabeFiktion: e.target.checked })} /> +4T-Fiktion
            </label>
            <button className="btn btn-primary" onClick={async () => setRes(await api.rechnerFrist({ ...calc, monate: Number(calc.monate), tage: Number(calc.tage) }))}>Berechnen</button>
          </div>
          {res && (
            <div className="banner banner-info" style={{ marginTop: 10, marginBottom: 0 }}>
              <strong>Bekanntgabe:</strong> {fmtDate(res.bekanntgabeDatum)} · <strong>Fristende:</strong> {fmtDate(res.fristEnde)} · <strong>Vorwarnung (-7 T.):</strong> {fmtDate(res.vorwarnungDatum)}
            </div>
          )}
        </div>
      </div>
      <div className="card">
        <div className="table-wrap">
          <table className="tbl">
            <thead><tr><th>Fällig</th><th>Rest</th><th>Modul</th><th>Frist / Aufgabe</th><th>Priorität</th><th>Status</th><th>Aktion</th></tr></thead>
            <tbody>
              {rows.length === 0 && <tr><td colSpan={7} className="muted">Keine Fristen eingetragen.</td></tr>}
              {rows.map((f) => (
                <tr key={f.id}>
                  <td className="num">{fmtDate(f.faelligAm)}</td>
                  <td className="num">{f.tageBis !== null ? <Pill label={`${f.tageBis} T.`} tone={f.tageBis <= 7 ? "err" : (f.tageBis <= 21 ? "warn" : "neutral")} /> : "–"}</td>
                  <td><Pill label={f.modul} /></td>
                  <td><strong>{f.titel}</strong></td>
                  <td>{f.prioritaet}</td>
                  <td><Pill label={f.status} /></td>
                  <td>{f.status === "Offen" && <button className="btn btn-sm" onClick={async () => { await api.updateFrist(f.id, { status: "Erledigt" }); toast("Frist erledigt", "ok"); load(); }}>Erledigen</button>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

/* Zahlungen & Forderungen (personentreue Übergabe an InvoiceDesk!) */
export function ForderungenView({ personId, meta, personen, toast }: { personId: number; meta: Meta; personen: Person[]; toast: ToastFn }) {
  const [rows, setRows] = useState<ZahlungItem[]>([]);
  const [showNew, setShowNew] = useState(false);
  const [form, setForm] = useState({ titel: "", art: "Forderung", betrag: "", faelligAm: meta.today, empfaenger: "", aktenzeichen: "", iban: "", personId: String(personId || "") });
  const load = () => api.zahlungen(personId).then(setRows).catch((e) => toast(e.message, "err"));
  useEffect(() => { load(); }, [personId]);

  return (
    <div>
      <div className="page-head">
        <div>
          <h1 className="page-title">Zahlungen &amp; Forderungen</h1>
          <p className="page-sub">Personentreue Übergabe an InvoiceDesk (verhindert Fehlzuordnungen an die Standard-Person)</p>
        </div>
        <div className="toolbar">
          <a className="btn" href={`/api/berichte/forderungen.pdf${personId ? `?personId=${personId}` : ""}`} target="_blank" rel="noreferrer">PDF-Übersicht</a>
          <button className="btn btn-primary" onClick={() => setShowNew(true)}>+ Eintrag</button>
        </div>
      </div>
      <div className="card">
        <div className="table-wrap">
          <table className="tbl">
            <thead><tr><th>Fällig</th><th>Art</th><th>Titel / Empfänger</th><th>Person</th><th className="num">Betrag</th><th>Status</th><th>InvoiceDesk</th></tr></thead>
            <tbody>
              {rows.length === 0 && <tr><td colSpan={7} className="muted">Keine Zahlungen oder Forderungen vorhanden.</td></tr>}
              {rows.map((z) => (
                <tr key={z.id}>
                  <td className="num">{fmtDate(z.faelligAm)}</td>
                  <td><Pill label={z.art} /></td>
                  <td><strong>{z.titel}</strong><div className="muted" style={{ fontSize: 11.5 }}>{z.empfaenger} · {z.aktenzeichen}</div></td>
                  <td>{z.personName || <Pill label="Person fehlt!" tone="err" />}</td>
                  <td className="num"><strong>{fmtEur(z.betrag)}</strong></td>
                  <td><Pill label={z.status} /></td>
                  <td>
                    {z.uebergebenRechnungId ? <Pill label={`Übergeben (#${z.uebergebenRechnungId})`} tone="ok" /> : (
                      (z.art === "Forderung" || z.art === "Rückforderung") && (
                        <button className="btn btn-sm btn-primary" onClick={async () => {
                          try {
                            const r = await api.uebergabeInvoiceDesk(z.id);
                            toast(`Personentreu an InvoiceDesk übergeben (${r.rechnungsNr})`, "ok"); load();
                          } catch (e: any) { toast(e.message, "err"); }
                        }}>An InvoiceDesk</button>
                      )
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
      {showNew && (
        <Modal title="Zahlung / Forderung anlegen" onClose={() => setShowNew(false)} footer={
          <>
            <button className="btn" onClick={() => setShowNew(false)}>Abbrechen</button>
            <button className="btn btn-primary" onClick={async () => {
              try {
                await api.createZahlung({ ...form, personId: Number(form.personId || 0) });
                toast("Eintrag gespeichert", "ok"); setShowNew(false); load();
              } catch (e: any) { toast(e.message, "err"); }
            }}>Speichern</button>
          </>
        }>
          <div className="form-grid">
            <div className="field"><label>Art</label>
              <select className="select" value={form.art} onChange={(e) => setForm({ ...form, art: e.target.value })}><option>Forderung</option><option>Rückforderung</option><option>Nachzahlung</option><option>Auszahlung</option></select>
            </div>
            <div className="field"><label>Person * (für personentreue Übergabe)</label>
              <select className="select" value={form.personId} onChange={(e) => setForm({ ...form, personId: e.target.value })}>
                <option value="">— bitte wählen —</option>{personen.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            </div>
            <div className="field col-span-2"><label>Titel *</label><input className="input" value={form.titel} onChange={(e) => setForm({ ...form, titel: e.target.value })} /></div>
            <div className="field"><label>Betrag (€)</label><input className="input" value={form.betrag} onChange={(e) => setForm({ ...form, betrag: e.target.value })} /></div>
            <div className="field"><label>Fällig am</label><input type="date" className="input" value={form.faelligAm} onChange={(e) => setForm({ ...form, faelligAm: e.target.value })} /></div>
            <div className="field"><label>Empfänger / Kasse</label><input className="input" value={form.empfaenger} onChange={(e) => setForm({ ...form, empfaenger: e.target.value })} /></div>
            <div className="field"><label>Kassenzeichen / AZ</label><input className="input" value={form.aktenzeichen} onChange={(e) => setForm({ ...form, aktenzeichen: e.target.value })} /></div>
          </div>
        </Modal>
      )}
    </div>
  );
}

/* Beteiligte & Kontakte */
export function BeteiligteView({ toast }: { toast: ToastFn }) {
  const [rows, setRows] = useState<Beteiligter[]>([]);
  const [showNew, setShowNew] = useState(false);
  const [form, setForm] = useState({ name: "", art: "Behörde", kategorie: "Sonstiges", anschrift: "", email: "", telefon: "", fax: "", kundennummer: "", aktenzeichen: "", iban: "" });
  const load = () => api.beteiligte().then(setRows).catch((e) => toast(e.message, "err"));
  useEffect(() => { load(); }, []);

  return (
    <div>
      <div className="page-head">
        <div><h1 className="page-title">Beteiligte, Behörden &amp; Kontakte</h1><p className="page-sub">Zentrale Stammdaten für Auto-Befüllung in Rechnungen, Verträgen, Leistungsakten &amp; Schreiben</p></div>
        <button className="btn btn-primary" onClick={() => setShowNew(true)}>+ Kontakt anlegen</button>
      </div>
      <div className="card">
        <div className="table-wrap">
          <table className="tbl">
            <thead><tr><th>Name</th><th>Art</th><th>Kd.-Nr. / AZ</th><th>E-Mail / Fax</th><th>IBAN (maskiert)</th></tr></thead>
            <tbody>
              {rows.length === 0 && <tr><td colSpan={5} className="muted">Keine Kontakte angelegt.</td></tr>}
              {rows.map((b) => (
                <tr key={b.id}><td><strong>{b.name}</strong><div className="muted" style={{ fontSize: 11.5 }}>{b.anschrift}</div></td><td><Pill label={b.art} /></td><td className="mono">{b.kundennummer || b.aktenzeichen || "–"}</td><td>{b.email || b.fax || "–"}</td><td className="mono">{b.ibanMaskiert || "–"}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
      {showNew && (
        <Modal title="Neuen Kontakt anlegen" onClose={() => setShowNew(false)} footer={
          <>
            <button className="btn" onClick={() => setShowNew(false)}>Abbrechen</button>
            <button className="btn btn-primary" onClick={async () => { await api.createBeteiligter(form); toast("Kontakt gespeichert", "ok"); setShowNew(false); load(); }}>Speichern</button>
          </>
        }>
          <div className="form-grid">
            <div className="field"><label>Name *</label><input className="input" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></div>
            <div className="field"><label>Art</label><select className="select" value={form.art} onChange={(e) => setForm({ ...form, art: e.target.value })}><option>Behörde</option><option>Gläubiger / Anbieter</option><option>Arbeitgeber</option><option>Vermieter</option><option>Gericht / Anwalt</option><option>Versicherung</option></select></div>
            <div className="field col-span-2"><label>Anschrift</label><textarea className="textarea" value={form.anschrift} onChange={(e) => setForm({ ...form, anschrift: e.target.value })} /></div>
            <div className="field"><label>E-Mail</label><input className="input" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></div>
            <div className="field"><label>Fax</label><input className="input" value={form.fax} onChange={(e) => setForm({ ...form, fax: e.target.value })} /></div>
            <div className="field"><label>Kundennummer</label><input className="input" value={form.kundennummer} onChange={(e) => setForm({ ...form, kundennummer: e.target.value })} /></div>
            <div className="field"><label>Aktenzeichen</label><input className="input" value={form.aktenzeichen} onChange={(e) => setForm({ ...form, aktenzeichen: e.target.value })} /></div>
          </div>
        </Modal>
      )}
    </div>
  );
}

import React, { useEffect, useState } from "react";
import { api, BankTx, Beteiligter, fmtDate, fmtEur, Meta, Person, Ratenplan, Rechnung, triggerDownload, Vertrag } from "./api";
import { ConfirmModal, Kpi, Modal, Pill } from "./ui";

type ToastFn = (text: string, kind?: "ok" | "err" | "info") => void;

export function DashboardView({
  personId,
  onNav,
  toast,
}: {
  personId: number;
  onNav: (route: string) => void;
  toast: ToastFn;
}) {
  const [data, setData] = useState<any>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    api.dashboard(personId).then(setData).catch((e) => setErr(e.message));
  }, [personId]);

  if (err) return <div className="banner banner-err">Dashboard konnte nicht geladen werden: {err}</div>;
  if (!data) return <div className="muted">Lade Kennzahlen …</div>;

  const inv = data.invoice;
  const lei = data.leistungen;
  return (
    <div>
      <div className="page-head">
        <div>
          <h1 className="page-title">Arbeitsplatz-Übersicht</h1>
          <p className="page-sub">Konsolidierter Status über InvoiceDesk, Leistungsakten, Steuerakten und Fristen</p>
        </div>
        <div className="toolbar">
          <button className="btn" onClick={() => onNav("posteingang")}>Posteingang ({inv.posteingang})</button>
          <button className="btn btn-primary" onClick={() => onNav("rechnungen")}>+ Rechnung erfassen</button>
          <button className="btn" onClick={() => onNav("schreiben")}>Schreiben erstellen</button>
        </div>
      </div>

      <div className="kpi-grid">
        <Kpi label="Offene Rechnungen" value={fmtEur(inv.offeneSumme)} hint={`${inv.offeneRechnungen} Posten · ${inv.ueberfaellige} überfällig`} tone={inv.ueberfaellige > 0 ? "err" : undefined} />
        <Kpi label="SEPA-freigegeben" value={fmtEur(inv.sepaSumme)} hint={`${inv.sepaBereit} manuell freigegeben`} tone={inv.sepaBereit > 0 ? "ok" : undefined} />
        <Kpi label="Ratenpläne (Rest)" value={fmtEur(inv.ratenRestsumme)} hint={`${inv.aktiveRatenplaene} aktive Pläne`} />
        <Kpi label="Fixkosten / Monat" value={fmtEur(inv.fixkostenMonat)} hint={`${inv.aktiveVertraege} aktive Verträge`} />
        <Kpi label="Leistungen / Monat" value={fmtEur(lei.monatlicheLeistungen)} hint={`${lei.aktiveAkten} aktive Leistungsakten`} tone="ok" />
        <Kpi label="Untätigkeit (§ 88 SGG)" value={String(lei.untaetigkeitWarnungen)} hint={`${lei.offeneRechtsbehelfe} offene Rechtsbehelfe`} tone={lei.untaetigkeitWarnungen > 0 ? "warn" : undefined} />
      </div>

      <div className="grid-2">
        <div className="card">
          <div className="card-head">
            <h2 className="card-title">Kritische Fristen (nächste 30 Tage)</h2>
            <button className="btn btn-sm" onClick={() => onNav("fristen")}>Alle Fristen</button>
          </div>
          <div className="table-wrap">
            <table className="tbl">
              <thead><tr><th>Fällig</th><th>Modul</th><th>Frist / Aufgabe</th><th>Rest</th></tr></thead>
              <tbody>
                {data.fristen.kritisch.length === 0 && (
                  <tr><td colSpan={4} className="muted">Keine kritischen Fristen in den nächsten 30 Tagen.</td></tr>
                )}
                {data.fristen.kritisch.map((f: any) => (
                  <tr key={f.id}>
                    <td className="num">{fmtDate(f.faelligAm)}</td>
                    <td><Pill label={f.modul} /></td>
                    <td>{f.titel}</td>
                    <td className="num">{f.tageBis !== null ? <Pill label={`${f.tageBis} T.`} tone={f.tageBis <= 7 ? "err" : "warn"} /> : "–"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="card">
          <div className="card-head">
            <h2 className="card-title">Schnellaktionen &amp; Berichte</h2>
            <button className="btn btn-sm" onClick={() => { api.dashboard(personId).then(setData); toast("Übersicht aktualisiert", "ok"); }}>Aktualisieren</button>
          </div>
          <div className="card-body" style={{ display: "grid", gap: 8 }}>
            <div className="banner banner-info" style={{ marginBottom: 4 }}>
              <strong>Offener Bankabgleich:</strong> {inv.offeneBankbuchungen} Buchung(en) · <strong>Forderungen offen:</strong> {fmtEur(lei.forderungenOffen)} · <strong>Steuerakten offen:</strong> {data.steuer.offen}
            </div>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
              <button className="btn" onClick={() => onNav("bank")}>Bank CSV importieren</button>
              <button className="btn" onClick={() => onNav("sepa")}>SEPA-Zahlungslauf</button>
              <button className="btn" onClick={() => onNav("vertraege")}>Vertragsakten</button>
              <button className="btn" onClick={() => onNav("leistungen")}>Leistungsakten</button>
              <button className="btn" onClick={() => onNav("steuer")}>Steuerakten (VZ)</button>
              <a className="btn" href={`/api/berichte/rechnungen.pdf${personId ? `?personId=${personId}` : ""}`} target="_blank" rel="noreferrer">Rechnungsbuch PDF</a>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Posteingang (absteigend sortiert, Dateinamen bleiben unverändert!) */
/* ------------------------------------------------------------------ */
export function PosteingangView({
  meta,
  personen,
  personId,
  vertraege,
  leistungen,
  toast,
}: {
  meta: Meta;
  personen: Person[];
  personId: number;
  vertraege: Vertrag[];
  leistungen: any[];
  toast: ToastFn;
}) {
  const [rows, setRows] = useState<any[]>([]);
  const [sel, setSel] = useState<any>(null);
  const [analysis, setAnalysis] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState<any>({
    zielTyp: "archiv", kategorie: "Sonstiges", dokumentart: "Sonstiges Schreiben",
    datum: "", betrag: "", aktenzeichen: "", vz: "", vertragId: "", leistungsakteId: "",
    personId: String(personId || ""), notizen: "", alsRechnungAnlegen: false, glaeubiger: "", rechnungsnummer: "", faelligAm: "", iban: "", belegart: "Rechnung",
  });

  const load = () => api.posteingang().then((r) => { setRows(r); if (sel) setSel(r.find((x: any) => x.driveItemId === sel.driveItemId) || null); }).catch((e) => toast(e.message, "err"));
  useEffect(() => { load(); }, []);

  const pick = async (item: any) => {
    setSel(item);
    setAnalysis(null);
    setForm((f: any) => ({
      ...f,
      kategorie: item.kategorie || "Sonstiges",
      dokumentart: item.dokumentart || "Sonstiges Schreiben",
      datum: item.datum || "",
      betrag: item.betrag ?? "",
      aktenzeichen: item.aktenzeichen || "",
      vz: item.vz || "",
      personId: String(personId || ""),
    }));
  };

  const runAnalyse = async () => {
    if (!sel) return;
    setBusy(true);
    try {
      const res = await api.analysePosteingang(sel.driveItemId, sel.name);
      setAnalysis(res);
      setForm((f: any) => ({
        ...f,
        kategorie: res.kategorie || f.kategorie,
        dokumentart: res.dokumentart || f.dokumentart,
        datum: res.datum || f.datum,
        betrag: res.betrag ?? f.betrag,
        aktenzeichen: res.aktenzeichen || f.aktenzeichen,
        vz: res.vz || f.vz,
        belegart: res.belegart || f.belegart,
        rechnungsnummer: res.rechnungsnummer || f.rechnungsnummer,
        faelligAm: res.faelligAm || f.faelligAm,
        iban: res.iban || f.iban,
        zielTyp: res.kategorie === "Steuer" ? "steuer" : (res.belegart ? "rechnung" : f.zielTyp),
        alsRechnungAnlegen: Boolean(res.belegart),
      }));
      toast("Erkennung abgeschlossen – Original-Dateiname bleibt unverändert", "ok");
    } catch (e: any) {
      toast(e.message, "err");
    } finally {
      setBusy(false);
    }
  };

  const doSort = async () => {
    if (!sel) return;
    if ((form.kategorie === "Steuer" || form.zielTyp === "steuer") && !/^20\d{2}$/.test(form.vz || "")) {
      toast("Bei Steuer-Dokumenten bitte den Veranlagungszeitraum (VZ, z. B. 2025) angeben.", "err");
      return;
    }
    setBusy(true);
    try {
      const res = await api.einordnen(sel.driveItemId, {
        ...form,
        dateiname: sel.name, // Originalname bleibt unverändert!
        personId: Number(form.personId || 0),
        vertragId: Number(form.vertragId || 0),
        leistungsakteId: Number(form.leistungsakteId || 0),
      });
      toast(`Einsortiert nach ${res.folder} (${res.name})`, "ok");
      setSel(null);
      setAnalysis(null);
      load();
    } catch (e: any) {
      toast(e.message, "err");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <div className="page-head">
        <div>
          <h1 className="page-title">Posteingang &amp; Einsortierung</h1>
          <p className="page-sub">Absteigend nach Eingangsdatum · Original-Dateinamen werden durch die Erkennung nicht verändert · Steuer immer mit VZ</p>
        </div>
        <div className="toolbar">
          <label className="btn btn-primary" style={{ cursor: "pointer" }}>
            Dateien hochladen
            <input type="file" multiple hidden onChange={async (e) => {
              if (!e.target.files?.length) return;
              try {
                const r = await api.uploadPosteingang(e.target.files);
                toast(`${r.uploaded.length} Datei(en) hochgeladen`, "ok");
                load();
              } catch (err: any) { toast(err.message, "err"); }
              e.target.value = "";
            }} />
          </label>
          <button className="btn" onClick={load}>Aktualisieren</button>
        </div>
      </div>

      <div className="split">
        <div className="card">
          <div className="card-head"><h2 className="card-title">Eingangskorb ({rows.length}, neueste zuerst)</h2></div>
          <div className="table-wrap">
            <table className="tbl">
              <thead><tr><th>Datum</th><th>Original-Dateiname</th><th>Größe</th><th>Kategorie</th></tr></thead>
              <tbody>
                {rows.length === 0 && <tr><td colSpan={4} className="muted">Der Posteingang ist leer.</td></tr>}
                {rows.map((r) => (
                  <tr key={r.driveItemId} className={`clickable ${sel?.driveItemId === r.driveItemId ? "selected" : ""}`} onClick={() => pick(r)}>
                    <td className="num">{fmtDate(r.created)}</td>
                    <td style={{ fontWeight: 500 }}>{r.name}</td>
                    <td className="num muted">{Math.round(r.size / 1024)} KB</td>
                    <td>{r.kategorie ? <Pill label={r.kategorie} /> : <span className="muted">–</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="card">
          <div className="card-head">
            <h2 className="card-title">{sel ? sel.name : "Dokument auswählen"}</h2>
            {sel && <button className="btn btn-sm btn-primary" disabled={busy} onClick={runAnalyse}>{busy ? "Prüfe …" : "Dokument erkennen"}</button>}
          </div>
          {!sel ? (
            <div className="card-body muted">Wählen Sie links ein Dokument aus, um Vorschau und SharePoint-Metadaten zu bearbeiten.</div>
          ) : (
            <div className="card-body">
              {analysis?.hinweise?.length > 0 && (
                <div className="banner banner-info">{analysis.hinweise.join(" · ")}</div>
              )}
              <div className="banner banner-ok" style={{ padding: "6px 10px" }}>
                Dateiname bleibt unverändert: <span className="mono">{sel.name}</span>
              </div>
              <iframe className="preview-frame" style={{ height: 240, marginBottom: 12 }} title="Vorschau" src={`/api/datei/${encodeURIComponent(sel.driveItemId)}?name=${encodeURIComponent(sel.name)}&inline=true`} />
              <div className="form-grid">
                <div className="field">
                  <label>Ziel-Ablage</label>
                  <select className="select" value={form.zielTyp} onChange={(e) => setForm({ ...form, zielTyp: e.target.value })}>
                    <option value="archiv">Archiv / Kategorie (ohne Jahr)</option>
                    <option value="vertrag">Vertragsakte</option>
                    <option value="leistung">Leistungsakte</option>
                    <option value="steuer">Steuerakte (VZ erforderlich)</option>
                    <option value="rechnung">Rechnungsablage</option>
                  </select>
                </div>
                <div className="field">
                  <label>SharePoint-Kategorie</label>
                  <select className="select" value={form.kategorie} onChange={(e) => setForm({ ...form, kategorie: e.target.value })}>
                    {meta.rules.kategorien.map((k) => <option key={k}>{k}</option>)}
                  </select>
                </div>
                {(form.kategorie === "Steuer" || form.zielTyp === "steuer") && (
                  <div className="field col-span-2">
                    <label>Veranlagungszeitraum (VZ) * – Pflicht bei Steuer</label>
                    <input className="input" placeholder="z. B. 2025" value={form.vz} onChange={(e) => setForm({ ...form, vz: e.target.value })} />
                  </div>
                )}
                {form.zielTyp === "vertrag" && (
                  <div className="field col-span-2">
                    <label>Vertragsakte</label>
                    <select className="select" value={form.vertragId} onChange={(e) => setForm({ ...form, vertragId: e.target.value })}>
                      <option value="">— bitte wählen —</option>
                      {vertraege.map((v) => <option key={v.id} value={v.id}>{v.aktenNr} · {v.titel}</option>)}
                    </select>
                  </div>
                )}
                {form.zielTyp === "leistung" && (
                  <div className="field col-span-2">
                    <label>Leistungsakte</label>
                    <select className="select" value={form.leistungsakteId} onChange={(e) => setForm({ ...form, leistungsakteId: e.target.value })}>
                      <option value="">— bitte wählen —</option>
                      {leistungen.map((l) => <option key={l.id} value={l.id}>{l.aktenNr} · {l.titel}</option>)}
                    </select>
                  </div>
                )}
                <div className="field">
                  <label>Dokumentart</label>
                  <select className="select" value={form.dokumentart} onChange={(e) => setForm({ ...form, dokumentart: e.target.value })}>
                    {meta.rules.dokumentarten.map((d) => <option key={d}>{d}</option>)}
                  </select>
                </div>
                <div className="field">
                  <label>Person / Haushalt</label>
                  <select className="select" value={form.personId} onChange={(e) => setForm({ ...form, personId: e.target.value })}>
                    <option value="">— allgemein —</option>
                    {personen.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                  </select>
                </div>
                <div className="field"><label>Dokumentdatum</label><input type="date" className="input" value={form.datum} onChange={(e) => setForm({ ...form, datum: e.target.value })} /></div>
                <div className="field"><label>Betrag (€)</label><input className="input" placeholder="0,00" value={form.betrag} onChange={(e) => setForm({ ...form, betrag: e.target.value })} /></div>
                <div className="field col-span-2"><label>Aktenzeichen / Kundennummer</label><input className="input" value={form.aktenzeichen} onChange={(e) => setForm({ ...form, aktenzeichen: e.target.value })} /></div>
                <div className="field-check col-span-2" style={{ paddingTop: 4 }}>
                  <input id="mkRe" type="checkbox" checked={form.alsRechnungAnlegen} onChange={(e) => setForm({ ...form, alsRechnungAnlegen: e.target.checked })} />
                  <label htmlFor="mkRe" style={{ margin: 0 }}>Gleichzeitig im Rechnungseingangsbuch anlegen (ohne automatische SEPA-Freigabe)</label>
                </div>
              </div>
              <div style={{ display: "flex", justifyContent: "flex-end", marginTop: 12 }}>
                <button className="btn btn-primary" disabled={busy} onClick={doSort}>Metadaten speichern &amp; einsortieren</button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Rechnungseingangsbuch (Duplettenprüfung, dynamische Belegart, SEPA) */
/* ------------------------------------------------------------------ */
export function RechnungenView({
  meta, personen, beteiligte, vertraege, personId, toast,
}: {
  meta: Meta; personen: Person[]; beteiligte: Beteiligter[]; vertraege: Vertrag[]; personId: number; toast: ToastFn;
}) {
  const [rows, setRows] = useState<Rechnung[]>([]);
  const [filter, setFilter] = useState("");
  const [showNew, setShowNew] = useState(false);
  const [dupWarn, setDupWarn] = useState<any[] | null>(null);
  const [form, setForm] = useState<any>({
    titel: "", belegart: "Rechnung", glaeubiger: "", rechnungsnummer: "",
    rechnungsdatum: meta.today, faelligAm: "", betrag: "", iban: "", bic: "",
    verwendungszweck: "", kategorie: "Finanzen", personId: String(personId || ""),
    vertragId: "", beteiligterId: "", sepaManuellBestaetigt: false, sepaFreigegeben: false, notizen: "",
  });

  const load = () => api.rechnungen(personId).then(setRows).catch((e) => toast(e.message, "err"));
  useEffect(() => { load(); }, [personId]);

  const filtered = rows.filter((r) => !filter || `${r.rechnungsNr} ${r.titel} ${r.glaeubiger} ${r.rechnungsnummer} ${r.status}`.toLowerCase().includes(filter.toLowerCase()));

  const save = async (ignoreDuplicates = false) => {
    try {
      const res = await api.createRechnung({
        ...form,
        personId: Number(form.personId || 0),
        vertragId: Number(form.vertragId || 0),
        beteiligterId: Number(form.beteiligterId || 0),
        ignoreDuplicates,
      });
      if (res.duplicateWarning) {
        setDupWarn(res.duplicates);
        return;
      }
      toast(`Beleg ${res.rechnungsNr} gespeichert`, "ok");
      setShowNew(false);
      setDupWarn(null);
      load();
    } catch (e: any) { toast(e.message, "err"); }
  };

  return (
    <div>
      <div className="page-head">
        <div>
          <h1 className="page-title">Rechnungseingangsbuch</h1>
          <p className="page-sub">Duplettenprüfung · Dynamische Felder nach Belegart · SEPA-Freigabe ausschließlich manuell</p>
        </div>
        <div className="toolbar">
          <input className="input" style={{ width: 220 }} placeholder="Suchen …" value={filter} onChange={(e) => setFilter(e.target.value)} />
          <a className="btn" href={`/api/berichte/rechnungen.pdf${personId ? `?personId=${personId}` : ""}`} target="_blank" rel="noreferrer">PDF-Bericht</a>
          <button className="btn btn-primary" onClick={() => { setForm((f: any) => ({ ...f, personId: String(personId || ""), sepaFreigegeben: false, sepaManuellBestaetigt: false })); setDupWarn(null); setShowNew(true); }}>+ Beleg erfassen</button>
        </div>
      </div>

      <div className="card">
        <div className="table-wrap">
          <table className="tbl">
            <thead>
              <tr><th>Nr.</th><th>Belegart</th><th>Gläubiger / Titel</th><th>Ext. Re.-Nr.</th><th>Fällig</th><th className="num">Betrag</th><th>Status</th><th>SEPA</th><th>Aktion</th></tr>
            </thead>
            <tbody>
              {filtered.length === 0 && <tr><td colSpan={9} className="muted">Keine Rechnungen gefunden.</td></tr>}
              {filtered.map((r) => (
                <tr key={r.id}>
                  <td className="mono">{r.rechnungsNr}</td>
                  <td><Pill label={r.belegart} /></td>
                  <td><strong>{r.glaeubiger || r.titel}</strong><div className="muted" style={{ fontSize: 11.5 }}>{r.titel}{r.periode ? ` · ${r.periode}` : ""}</div></td>
                  <td className="mono">{r.rechnungsnummer || "–"}</td>
                  <td className="num">{fmtDate(r.faelligAm)}</td>
                  <td className="num"><strong>{fmtEur(r.betrag)}</strong></td>
                  <td><Pill label={r.status} /></td>
                  <td>
                    <label style={{ display: "inline-flex", alignItems: "center", gap: 4, fontSize: 11.5, cursor: "pointer" }}>
                      <input type="checkbox" checked={r.sepaFreigegeben} onChange={async (e) => {
                        try {
                          await api.updateRechnung(r.id, { sepaFreigegeben: e.target.checked });
                          toast(e.target.checked ? "Manuell für SEPA freigegeben" : "SEPA-Freigabe entfernt", "ok");
                          load();
                        } catch (err: any) { toast(err.message, "err"); }
                      }} />
                      {r.sepaFreigegeben ? "Frei" : "Nein"}
                    </label>
                  </td>
                  <td>
                    {r.status !== "Bezahlt" && (
                      <button className="btn btn-sm" onClick={async () => {
                        try { await api.updateRechnung(r.id, { status: "Bezahlt" }); toast("Als bezahlt markiert", "ok"); load(); } catch (err: any) { toast(err.message, "err"); }
                      }}>Bezahlt</button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {showNew && (
        <Modal
          title="Neuen Beleg erfassen"
          onClose={() => setShowNew(false)}
          footer={
            <>
              <button className="btn" onClick={() => setShowNew(false)}>Abbrechen</button>
              {dupWarn && <button className="btn btn-danger" onClick={() => save(true)}>Trotz Duplettenwarnung speichern</button>}
              <button className="btn btn-primary" onClick={() => save(false)}>Prüfen &amp; Speichern</button>
            </>
          }
        >
          {dupWarn && (
            <div className="banner banner-warn">
              <strong>Mögliche Duplette erkannt!</strong>
              <ul style={{ margin: "6px 0 0 18px" }}>
                {dupWarn.map((d) => <li key={d.id}>#{d.id} {d.rechnungsnummer} ({fmtEur(d.betrag)}) – {d.gruende.join(", ")} [{d.score}%]</li>)}
              </ul>
            </div>
          )}
          <div className="form-grid">
            <div className="field">
              <label>Belegart</label>
              <select className="select" value={form.belegart} onChange={(e) => setForm({ ...form, belegart: e.target.value })}>
                {meta.rules.belegarten.map((b) => <option key={b}>{b}</option>)}
              </select>
            </div>
            <div className="field">
              <label>Kontakt übernehmen (Beteiligte)</label>
              <select className="select" value={form.beteiligterId} onChange={(e) => {
                const b = beteiligte.find((x) => x.id === Number(e.target.value));
                setForm({ ...form, beteiligterId: e.target.value, glaeubiger: b?.name || form.glaeubiger, iban: b?.iban || form.iban, bic: b?.bic || form.bic });
              }}>
                <option value="">— manuell —</option>
                {beteiligte.map((b) => <option key={b.id} value={b.id}>{b.name} ({b.art})</option>)}
              </select>
            </div>
            <div className="field"><label>Gläubiger / Empfänger *</label><input className="input" value={form.glaeubiger} onChange={(e) => setForm({ ...form, glaeubiger: e.target.value })} /></div>
            <div className="field"><label>Titel / Kurzbeschreibung *</label><input className="input" value={form.titel} onChange={(e) => setForm({ ...form, titel: e.target.value })} /></div>
            <div className="field"><label>Externe Rechnungsnummer</label><input className="input" value={form.rechnungsnummer} onChange={(e) => setForm({ ...form, rechnungsnummer: e.target.value })} /></div>
            <div className="field"><label>Betrag (€) *</label><input className="input" placeholder="0,00" value={form.betrag} onChange={(e) => setForm({ ...form, betrag: e.target.value })} /></div>
            <div className="field"><label>Rechnungsdatum</label><input type="date" className="input" value={form.rechnungsdatum} onChange={(e) => setForm({ ...form, rechnungsdatum: e.target.value })} /></div>
            <div className="field"><label>Fällig am</label><input type="date" className="input" value={form.faelligAm} onChange={(e) => setForm({ ...form, faelligAm: e.target.value })} /></div>
            <div className="field"><label>Person / Haushalt</label>
              <select className="select" value={form.personId} onChange={(e) => setForm({ ...form, personId: e.target.value })}>
                <option value="">— allgemein —</option>
                {personen.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            </div>
            <div className="field"><label>Vertragsakte (optional)</label>
              <select className="select" value={form.vertragId} onChange={(e) => setForm({ ...form, vertragId: e.target.value })}>
                <option value="">— keine —</option>
                {vertraege.map((v) => <option key={v.id} value={v.id}>{v.aktenNr} · {v.titel}</option>)}
              </select>
            </div>
            <div className="field"><label>IBAN (Empfänger)</label><input className="input mono" placeholder="DE..." value={form.iban} onChange={(e) => setForm({ ...form, iban: e.target.value })} /></div>
            <div className="field"><label>Verwendungszweck</label><input className="input" value={form.verwendungszweck} onChange={(e) => setForm({ ...form, verwendungszweck: e.target.value })} /></div>
            {form.belegart === "Mahnung" && (
              <div className="banner banner-err col-span-2" style={{ margin: 0 }}>Mahnung: Bitte Mahngebühr, Ursprungsrechnungsnummer und Zahlungsfrist im Titel/Notizfeld vermerken.</div>
            )}
            <div className="field col-span-2 field-check" style={{ paddingTop: 2 }}>
              <input id="sepaMan" type="checkbox" checked={form.sepaFreigegeben} onChange={(e) => setForm({ ...form, sepaFreigegeben: e.target.checked, sepaManuellBestaetigt: e.target.checked })} />
              <label htmlFor="sepaMan" style={{ margin: 0 }}>Explizit manuell für den nächsten SEPA-Zahlungslauf freigeben (Standard: AUS)</label>
            </div>
          </div>
        </Modal>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Ratenzahlungspläne + Zahlungsbuchung + PDF-Nachverfolgungsformular */
/* ------------------------------------------------------------------ */
export function RatenplaeneView({ personen, personId, meta, toast }: { personen: Person[]; personId: number; meta: Meta; toast: ToastFn }) {
  const [rows, setRows] = useState<Ratenplan[]>([]);
  const [sel, setSel] = useState<Ratenplan | null>(null);
  const [showNew, setShowNew] = useState(false);
  const [form, setForm] = useState({ titel: "", glaeubiger: "", aktenzeichen: "", gesamtbetrag: "", anzahlRaten: "6", rateBetrag: "", ersteRateAm: meta.today, personId: String(personId || "") });
  const load = () => api.ratenplaene(personId).then((r) => { setRows(r); if (sel) setSel(r.find((x) => x.id === sel.id) || null); }).catch((e) => toast(e.message, "err"));
  useEffect(() => { load(); }, [personId]);

  return (
    <div>
      <div className="page-head">
        <div>
          <h1 className="page-title">Ratenzahlungspläne</h1>
          <p className="page-sub">Ratenplan-Generator, Zahlungsbuchung &amp; druckbares PDF-Nachverfolgungsformular</p>
        </div>
        <button className="btn btn-primary" onClick={() => setShowNew(true)}>+ Ratenplan anlegen</button>
      </div>
      <div className="split">
        <div className="card">
          <div className="table-wrap">
            <table className="tbl">
              <thead><tr><th>Nr.</th><th>Gläubiger / Plan</th><th className="num">Gesamt</th><th className="num">Rest</th><th>Status</th></tr></thead>
              <tbody>
                {rows.length === 0 && <tr><td colSpan={5} className="muted">Keine Ratenpläne vorhanden.</td></tr>}
                {rows.map((p) => (
                  <tr key={p.id} className={`clickable ${sel?.id === p.id ? "selected" : ""}`} onClick={() => setSel(p)}>
                    <td className="mono">{p.planNr}</td>
                    <td><strong>{p.glaeubiger || p.titel}</strong><div className="muted" style={{ fontSize: 11.5 }}>{p.titel}</div></td>
                    <td className="num">{fmtEur(p.summary.planSumme)}</td>
                    <td className="num"><strong>{fmtEur(p.summary.restbetrag)}</strong></td>
                    <td><Pill label={p.status} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
        <div className="card">
          <div className="card-head">
            <h2 className="card-title">{sel ? `${sel.planNr} · ${sel.titel}` : "Plan auswählen"}</h2>
            {sel && <a className="btn btn-sm btn-primary" href={`/api/ratenplaene/${sel.id}/pdf`} target="_blank" rel="noreferrer">PDF-Formular drucken</a>}
          </div>
          {!sel ? <div className="card-body muted">Wählen Sie einen Ratenplan, um Raten abzuhaken oder das PDF-Nachverfolgungsformular zu öffnen.</div> : (
            <div className="card-body" style={{ padding: 0 }}>
              <div className="table-wrap">
                <table className="tbl">
                  <thead><tr><th>#</th><th>Fällig</th><th className="num">Soll</th><th className="num">Gezahlt</th><th>Status</th><th>Aktion</th></tr></thead>
                  <tbody>
                    {sel.raten.map((rt) => (
                      <tr key={rt.nr}>
                        <td className="num">{rt.nr}</td>
                        <td className="num">{fmtDate(rt.faelligAm)}</td>
                        <td className="num">{fmtEur(rt.planBetrag)}</td>
                        <td className="num">{fmtEur(rt.gezahltBetrag)}</td>
                        <td><Pill label={rt.status} /></td>
                        <td>
                          {rt.status !== "Bezahlt" && (
                            <button className="btn btn-sm" onClick={async () => {
                              try {
                                await api.buchenRate(sel.id, rt.nr, { gezahltBetrag: rt.planBetrag });
                                toast(`Rate #${rt.nr} als bezahlt verbucht`, "ok");
                                load();
                              } catch (err: any) { toast(err.message, "err"); }
                            }}>Buchen</button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      </div>

      {showNew && (
        <Modal title="Neuen Ratenzahlungsplan erstellen" onClose={() => setShowNew(false)} footer={
          <>
            <button className="btn" onClick={() => setShowNew(false)}>Abbrechen</button>
            <button className="btn btn-primary" onClick={async () => {
              try {
                await api.createRatenplan({ ...form, personId: Number(form.personId || 0) });
                toast("Ratenplan erstellt", "ok"); setShowNew(false); load();
              } catch (e: any) { toast(e.message, "err"); }
            }}>Plan erzeugen</button>
          </>
        }>
          <div className="form-grid">
            <div className="field"><label>Titel *</label><input className="input" value={form.titel} onChange={(e) => setForm({ ...form, titel: e.target.value })} /></div>
            <div className="field"><label>Gläubiger *</label><input className="input" value={form.glaeubiger} onChange={(e) => setForm({ ...form, glaeubiger: e.target.value })} /></div>
            <div className="field"><label>Aktenzeichen</label><input className="input" value={form.aktenzeichen} onChange={(e) => setForm({ ...form, aktenzeichen: e.target.value })} /></div>
            <div className="field"><label>Gesamtbetrag (€) *</label><input className="input" value={form.gesamtbetrag} onChange={(e) => setForm({ ...form, gesamtbetrag: e.target.value })} /></div>
            <div className="field"><label>Anzahl Raten</label><input type="number" className="input" value={form.anzahlRaten} onChange={(e) => setForm({ ...form, anzahlRaten: e.target.value })} /></div>
            <div className="field"><label>Alternativ feste Rate (€)</label><input className="input" placeholder="optional" value={form.rateBetrag} onChange={(e) => setForm({ ...form, rateBetrag: e.target.value })} /></div>
            <div className="field"><label>Erste Rate am</label><input type="date" className="input" value={form.ersteRateAm} onChange={(e) => setForm({ ...form, ersteRateAm: e.target.value })} /></div>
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

/* ------------------------------------------------------------------ */
/* Kontoumsätze (CSV-Deduplizierung + Vertrags-Abgleich-Sperre)        */
/* ------------------------------------------------------------------ */
export function BankView({ personId, rechnungen, vertraege, toast }: { personId: number; rechnungen: Rechnung[]; vertraege: Vertrag[]; toast: ToastFn }) {
  const [rows, setRows] = useState<BankTx[]>([]);
  const [sel, setSel] = useState<BankTx | null>(null);
  const [zielTyp, setZielTyp] = useState("vertrag");
  const [zielId, setZielId] = useState("");
  const load = () => api.bank(personId).then(setRows).catch((e) => toast(e.message, "err"));
  useEffect(() => { load(); }, [personId]);

  return (
    <div>
      <div className="page-head">
        <div>
          <h1 className="page-title">Kontoumsätze &amp; Bankabgleich</h1>
          <p className="page-sub">SHA-256-Deduplizierung beim CSV-Import · Fest mit einem Vertrag abgeglichene Buchungen sind gegen Rechnungs-Umzuordnung gesperrt</p>
        </div>
        <label className="btn btn-primary" style={{ cursor: "pointer" }}>
          Kontoauszug-CSV importieren
          <input type="file" accept=".csv,.txt" hidden onChange={async (e) => {
            const f = e.target.files?.[0];
            if (!f) return;
            try {
              const r = await api.importBank(f, personId);
              toast(`Importiert: ${r.imported} · Duplikate übersprungen: ${r.skippedDuplicates}`, "ok");
              load();
            } catch (err: any) { toast(err.message, "err"); }
            e.target.value = "";
          }} />
        </label>
      </div>
      <div className="card">
        <div className="table-wrap">
          <table className="tbl">
            <thead><tr><th>Datum</th><th>Gegenkonto / Verwendungszweck</th><th className="num">Betrag</th><th>Status</th><th>Aktion</th></tr></thead>
            <tbody>
              {rows.length === 0 && <tr><td colSpan={5} className="muted">Noch keine Kontoumsätze importiert.</td></tr>}
              {rows.map((tx) => (
                <tr key={tx.id}>
                  <td className="num">{fmtDate(tx.buchungsdatum)}</td>
                  <td><strong>{tx.gegenkonto || tx.titel}</strong><div className="muted" style={{ fontSize: 11.5 }}>{tx.verwendungszweck}</div></td>
                  <td className="num" style={{ color: tx.betrag < 0 ? "#991b1b" : "#166534", fontWeight: 600 }}>{fmtEur(tx.betrag)}</td>
                  <td><Pill label={tx.abgleichStatus} /> {tx.gesperrt && <Pill label="Vertrags-Lock" tone="err" />}</td>
                  <td>
                    {tx.gesperrt ? <span className="muted" style={{ fontSize: 11.5 }}>Gesperrt</span> : (
                      <button className="btn btn-sm" onClick={() => { setSel(tx); setZielTyp("rechnung"); setZielId(""); }}>Abgleichen</button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {sel && (
        <Modal title={`Buchung abgleichen · ${fmtEur(sel.betrag)}`} size="sm" onClose={() => setSel(null)} footer={
          <>
            <button className="btn" onClick={() => setSel(null)}>Abbrechen</button>
            <button className="btn btn-primary" onClick={async () => {
              try {
                await api.abgleichenBank(sel.id, { zielTyp, rechnungId: zielTyp === "rechnung" ? Number(zielId) : 0, vertragId: zielTyp === "vertrag" ? Number(zielId) : 0 });
                toast("Buchung abgeglichen", "ok"); setSel(null); load();
              } catch (e: any) { toast(e.message, "err"); }
            }}>Zuordnen</button>
          </>
        }>
          <div className="form-grid">
            <div className="field col-span-2">
              <label>Abgleich-Ziel</label>
              <select className="select" value={zielTyp} onChange={(e) => { setZielTyp(e.target.value); setZielId(""); }}>
                <option value="vertrag">Vertrag (wird fest gesperrt!)</option>
                <option value="rechnung">Rechnung (als bezahlt markieren)</option>
                <option value="ignorieren">Ignorieren</option>
              </select>
            </div>
            {zielTyp === "vertrag" && (
              <div className="field col-span-2"><label>Vertragsakte</label>
                <select className="select" value={zielId} onChange={(e) => setZielId(e.target.value)}>
                  <option value="">— wählen —</option>{vertraege.map((v) => <option key={v.id} value={v.id}>{v.aktenNr} · {v.titel}</option>)}
                </select>
              </div>
            )}
            {zielTyp === "rechnung" && (
              <div className="field col-span-2"><label>Rechnung</label>
                <select className="select" value={zielId} onChange={(e) => setZielId(e.target.value)}>
                  <option value="">— wählen —</option>{rechnungen.map((r) => <option key={r.id} value={r.id}>{r.rechnungsNr} · {r.glaeubiger} ({fmtEur(r.betrag)})</option>)}
                </select>
              </div>
            )}
          </div>
        </Modal>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* SEPA-Zahlungsläufe (pain.001.003.03 XML)                            */
/* ------------------------------------------------------------------ */
export function SepaView({ personId, meta, toast }: { personId: number; meta: Meta; toast: ToastFn }) {
  const [rechnungen, setRechnungen] = useState<Rechnung[]>([]);
  const [laeufe, setLaeufe] = useState<any[]>([]);
  const [picked, setPicked] = useState<number[]>([]);
  const [execDate, setExecDate] = useState(meta.today);
  const [confirmOpen, setConfirmOpen] = useState(false);

  const load = () => {
    api.rechnungen(personId).then((r) => {
      const eligible = r.filter((x) => x.sepaFreigegeben && x.status !== "Bezahlt" && x.status !== "Storniert");
      setRechnungen(eligible);
      setPicked(eligible.map((x) => x.id));
    });
    api.sepaLaeufe(personId).then(setLaeufe);
  };
  useEffect(() => { load(); }, [personId]);

  const sum = rechnungen.filter((r) => picked.includes(r.id)).reduce((s, r) => s + r.betrag, 0);

  return (
    <div>
      <div className="page-head">
        <div>
          <h1 className="page-title">SEPA-Zahlungsläufe (pain.001.003.03)</h1>
          <p className="page-sub">Es werden ausschließlich manuell freigegebene Rechnungen aufgenommen</p>
        </div>
        <div className="toolbar">
          <input type="date" className="input" style={{ width: 160 }} value={execDate} onChange={(e) => setExecDate(e.target.value)} />
          <button className="btn btn-primary" disabled={picked.length === 0} onClick={() => setConfirmOpen(true)}>XML erstellen ({picked.length} · {fmtEur(sum)})</button>
        </div>
      </div>

      <div className="card">
        <div className="card-head"><h2 className="card-title">Freigegebene Posten ({rechnungen.length})</h2></div>
        <div className="table-wrap">
          <table className="tbl">
            <thead><tr><th>Ausw.</th><th>Nr.</th><th>Empfänger</th><th>IBAN (maskiert)</th><th>Fällig</th><th className="num">Betrag</th></tr></thead>
            <tbody>
              {rechnungen.length === 0 && <tr><td colSpan={6} className="muted">Keine manuell für SEPA freigegebenen Rechnungen vorhanden.</td></tr>}
              {rechnungen.map((r) => (
                <tr key={r.id}>
                  <td><input type="checkbox" checked={picked.includes(r.id)} onChange={(e) => setPicked((p) => e.target.checked ? [...p, r.id] : p.filter((x) => x !== r.id))} /></td>
                  <td className="mono">{r.rechnungsNr}</td>
                  <td>{r.glaeubiger}</td>
                  <td className="mono">{r.ibanMaskiert || "fehlt!"}</td>
                  <td className="num">{fmtDate(r.faelligAm)}</td>
                  <td className="num"><strong>{fmtEur(r.betrag)}</strong></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="card">
        <div className="card-head"><h2 className="card-title">Exportierte Zahlungsläufe</h2></div>
        <div className="table-wrap">
          <table className="tbl">
            <thead><tr><th>Lauf-Nr.</th><th>Ausführung</th><th className="num">Posten</th><th className="num">Summe</th><th>Datei</th></tr></thead>
            <tbody>
              {laeufe.length === 0 && <tr><td colSpan={5} className="muted">Noch keine Zahlungsläufe exportiert.</td></tr>}
              {laeufe.map((l) => (
                <tr key={l.id}><td className="mono">{l.laufNr}</td><td className="num">{fmtDate(l.ausfuehrungsdatum)}</td><td className="num">{l.anzahl}</td><td className="num">{fmtEur(l.summe)}</td><td className="mono">{l.xmlDateiname}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {confirmOpen && (
        <ConfirmModal
          title="SEPA-XML exportieren?"
          message={`Es wird eine pain.001.003.03-Datei mit ${picked.length} Posten über insgesamt ${fmtEur(sum)} zum Ausführungstermin ${fmtDate(execDate)} erstellt.`}
          confirmLabel="XML erzeugen & herunterladen"
          onCancel={() => setConfirmOpen(false)}
          onConfirm={async () => {
            setConfirmOpen(false);
            try {
              const res = await api.exportSepa({ rechnungIds: picked, ausfuehrungsdatum: execDate, personId });
              triggerDownload(res.blob, res.filename);
              toast(`SEPA-XML ${res.filename} erstellt (${res.count} Posten)`, "ok");
              load();
            } catch (e: any) { toast(e.message, "err"); }
          }}
        />
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Vertragsakten (kategoriebasiert, period. Rechnungen, Split-Screen)  */
/* ------------------------------------------------------------------ */
export function VertraegeView({ meta, personen, beteiligte, personId, toast }: { meta: Meta; personen: Person[]; beteiligte: Beteiligter[]; personId: number; toast: ToastFn }) {
  const [rows, setRows] = useState<Vertrag[]>([]);
  const [sel, setSel] = useState<Vertrag | null>(null);
  const [spOpen, setSpOpen] = useState(false); // einklappbare SharePoint-Ansicht!
  const [docs, setDocs] = useState<any[]>([]);
  const [selDoc, setSelDoc] = useState<any>(null);
  const [showNew, setShowNew] = useState(false);
  const [form, setForm] = useState<any>({ kategorie: "Wohnen", typId: "mietvertrag", titel: "", partner: "", beteiligterId: "", vertragsnummer: "", kundennummer: "", betrag: "", intervall: "monatlich", beginn: "", ende: "", personId: String(personId || ""), notizen: "", zusatzdaten: {} });

  const load = () => api.vertraege(personId).then((r) => { setRows(r); if (sel) setSel(r.find((x) => x.id === sel.id) || null); }).catch((e) => toast(e.message, "err"));
  useEffect(() => { load(); }, [personId]);

  useEffect(() => {
    if (sel?.ordnerPfad) {
      api.ordnerDateien(sel.ordnerPfad).then(setDocs).catch(() => setDocs([]));
    } else setDocs([]);
    setSelDoc(null);
  }, [sel?.id]);

  const catTypes = meta.aktentypen.filter((t) => t.kategorie === form.kategorie);
  const activeType = meta.aktentypen.find((t) => t.id === form.typId) || catTypes[0];

  return (
    <div>
      <div className="page-head">
        <div>
          <h1 className="page-title">Vertragsakten</h1>
          <p className="page-sub">Kategoriebasierte Typen &amp; Zusatzfelder · Periodische Rechnungen mit Duplettenschutz · Journal/PDF · Split-Screen-Vorschau</p>
        </div>
        <button className="btn btn-primary" onClick={() => setShowNew(true)}>+ Akte anlegen</button>
      </div>

      <div className="split">
        <div className="card">
          <div className="table-wrap">
            <table className="tbl">
              <thead><tr><th>Nr.</th><th>Kategorie / Titel</th><th>Partner</th><th className="num">Beitrag</th><th>Status</th></tr></thead>
              <tbody>
                {rows.length === 0 && <tr><td colSpan={5} className="muted">Keine Vertragsakten vorhanden.</td></tr>}
                {rows.map((v) => (
                  <tr key={v.id} className={`clickable ${sel?.id === v.id ? "selected" : ""}`} onClick={() => setSel(v)}>
                    <td className="mono">{v.aktenNr}</td>
                    <td><strong>{v.titel}</strong><div className="muted" style={{ fontSize: 11.5 }}>{v.kategorie} · {v.typLabel}</div></td>
                    <td>{v.partner || "–"}</td>
                    <td className="num">{fmtEur(v.betrag)}<div className="muted" style={{ fontSize: 11 }}>{v.intervall}</div></td>
                    <td><Pill label={v.status} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="card">
          <div className="card-head">
            <h2 className="card-title">{sel ? `${sel.aktenNr} · ${sel.titel}` : "Akte auswählen"}</h2>
            {sel && (
              <div className="toolbar">
                <button className="btn btn-sm btn-primary" onClick={async () => {
                  try {
                    const r = await api.createVertragsRechnung(sel.id);
                    if (r.duplicateWarning) toast(`Bereits vorhanden: ${r.rechnungsnummer} (${r.periode})`, "info");
                    else toast(`Vertragsrechnung ${r.rechnungsNr} (${r.periode}) erzeugt`, "ok");
                    load();
                  } catch (e: any) { toast(e.message, "err"); }
                }}>Periodische Rechnung</button>
                <a className="btn btn-sm" href={`/api/vertraege/${sel.id}/pdf`} target="_blank" rel="noreferrer">Journal PDF</a>
              </div>
            )}
          </div>
          {!sel ? <div className="card-body muted">Wählen Sie eine Vertragsakte aus, um Details, Dokumente und die SharePoint-Verknüpfung zu öffnen.</div> : (
            <div className="card-body">
              <div className="form-grid" style={{ marginBottom: 12 }}>
                <div><span className="muted">Partner:</span> <strong>{sel.partner || "–"}</strong></div>
                <div><span className="muted">Vertrags-/Kundennr.:</span> <span className="mono">{sel.vertragsnummer || sel.kundennummer || "–"}</span></div>
                <div><span className="muted">Nächste Rechnung:</span> {fmtDate(sel.naechsteRechnungAm)}</div>
                <div><span className="muted">Laufzeit:</span> {fmtDate(sel.beginn)} – {fmtDate(sel.ende)}</div>
              </div>

              <button className="btn btn-sm" onClick={() => setSpOpen((o) => !o)} style={{ marginBottom: 10 }}>
                {spOpen ? "▼ SharePoint-Integration einklappen" : "▶ SharePoint-Integration & Ordnerpfad anzeigen"}
              </button>
              {spOpen && (
                <div className="banner banner-info">
                  <div><strong>Ablageordner:</strong> <span className="mono">{sel.ordnerPfad || "–"}</span></div>
                  {sel.ordnerUrl && <a href={sel.ordnerUrl} target="_blank" rel="noreferrer">In SharePoint öffnen ↗</a>}
                </div>
              )}

              <h3 style={{ fontSize: 12.5, margin: "8px 0 6px" }}>Dokumente im Aktenordner ({docs.length})</h3>
              <div style={{ display: "flex", flexDirection: "column", gap: 4, marginBottom: 8 }}>
                {docs.length === 0 && <div className="muted">Noch keine Dokumente abgelegt.</div>}
                {docs.map((d) => (
                  <button key={d.driveItemId} className={`btn btn-sm ${selDoc?.driveItemId === d.driveItemId ? "btn-primary" : ""}`} style={{ justifyContent: "space-between" }} onClick={() => setSelDoc(d)}>
                    <span className="truncate">{d.name}</span><span className="muted">{fmtDate(d.datum || d.created)}</span>
                  </button>
                ))}
              </div>
              {selDoc && (
                <div style={{ borderTop: "1px solid var(--border)", paddingTop: 10 }}>
                  <iframe className="preview-frame" style={{ height: 220, marginBottom: 8 }} title="Dokumentvorschau" src={`/api/datei/${encodeURIComponent(selDoc.driveItemId)}?name=${encodeURIComponent(selDoc.name)}&inline=true`} />
                  <div className="form-grid">
                    <div className="field"><label>Dokumentart</label>
                      <select className="select" value={selDoc.dokumentart || ""} onChange={(e) => setSelDoc({ ...selDoc, dokumentart: e.target.value })}>
                        {meta.rules.dokumentarten.map((x) => <option key={x}>{x}</option>)}
                      </select>
                    </div>
                    <div className="field"><label>Datum</label><input type="date" className="input" value={selDoc.datum || ""} onChange={(e) => setSelDoc({ ...selDoc, datum: e.target.value })} /></div>
                  </div>
                  <div style={{ marginTop: 8, textAlign: "right" }}>
                    <button className="btn btn-sm btn-primary" onClick={async () => {
                      await api.updateAblageMeta(selDoc.listItemId, { dokumentart: selDoc.dokumentart, datum: selDoc.datum });
                      toast("Metadaten gespeichert", "ok");
                    }}>Metadaten speichern</button>
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {showNew && (
        <Modal title="Neue Akte nach Archiv-Kategorie anlegen" onClose={() => setShowNew(false)} footer={
          <>
            <button className="btn" onClick={() => setShowNew(false)}>Abbrechen</button>
            <button className="btn btn-primary" onClick={async () => {
              try {
                const r = await api.createVertrag({ ...form, personId: Number(form.personId || 0), beteiligterId: Number(form.beteiligterId || 0) });
                toast(`Akte ${r.aktenNr} angelegt`, "ok"); setShowNew(false); load();
              } catch (e: any) { toast(e.message, "err"); }
            }}>Akte anlegen</button>
          </>
        }>
          <div className="form-grid">
            <div className="field"><label>Archiv-Kategorie</label>
              <select className="select" value={form.kategorie} onChange={(e) => {
                const k = e.target.value;
                const first = meta.aktentypen.find((t) => t.kategorie === k);
                setForm({ ...form, kategorie: k, typId: first?.id || "allgemein", zusatzdaten: {} });
              }}>
                {meta.rules.kategorien.filter((k) => k !== "Steuer").map((k) => <option key={k}>{k}</option>)}
              </select>
            </div>
            <div className="field"><label>Aktentyp</label>
              <select className="select" value={form.typId} onChange={(e) => setForm({ ...form, typId: e.target.value, zusatzdaten: {} })}>
                {catTypes.map((t) => <option key={t.id} value={t.id}>{t.label}</option>)}
              </select>
            </div>
            <div className="field"><label>Titel *</label><input className="input" value={form.titel} onChange={(e) => setForm({ ...form, titel: e.target.value })} /></div>
            <div className="field"><label>Vertragspartner (aus Liste)</label>
              <select className="select" value={form.beteiligterId} onChange={(e) => {
                const b = beteiligte.find((x) => x.id === Number(e.target.value));
                setForm({ ...form, beteiligterId: e.target.value, partner: b?.name || form.partner, kundennummer: b?.kundennummer || form.kundennummer });
              }}>
                <option value="">— manuell —</option>{beteiligte.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
              </select>
            </div>
            <div className="field"><label>Partner-Name</label><input className="input" value={form.partner} onChange={(e) => setForm({ ...form, partner: e.target.value })} /></div>
            <div className="field"><label>Vertragsnummer</label><input className="input" value={form.vertragsnummer} onChange={(e) => setForm({ ...form, vertragsnummer: e.target.value })} /></div>
            <div className="field"><label>Betrag (€)</label><input className="input" value={form.betrag} onChange={(e) => setForm({ ...form, betrag: e.target.value })} /></div>
            <div className="field"><label>Intervall</label>
              <select className="select" value={form.intervall} onChange={(e) => setForm({ ...form, intervall: e.target.value })}>
                <option>monatlich</option><option>vierteljährlich</option><option>halbjährlich</option><option>jährlich</option><option>einmalig</option>
              </select>
            </div>
            <div className="field"><label>Beginn</label><input type="date" className="input" value={form.beginn} onChange={(e) => setForm({ ...form, beginn: e.target.value })} /></div>
            <div className="field"><label>Person</label>
              <select className="select" value={form.personId} onChange={(e) => setForm({ ...form, personId: e.target.value })}>
                <option value="">— allgemein —</option>{personen.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            </div>
            {activeType?.fields?.slice(0, 6).map((af) => (
              <div className="field" key={af.key}>
                <label>{af.label}</label>
                {af.kind === "select" ? (
                  <select className="select" value={form.zusatzdaten[af.key] || ""} onChange={(e) => setForm({ ...form, zusatzdaten: { ...form.zusatzdaten, [af.key]: e.target.value } })}>
                    <option value="">—</option>{af.options.map((o) => <option key={o}>{o}</option>)}
                  </select>
                ) : (
                  <input className="input" placeholder={af.placeholder} value={form.zusatzdaten[af.key] || ""} onChange={(e) => setForm({ ...form, zusatzdaten: { ...form.zusatzdaten, [af.key]: e.target.value } })} />
                )}
              </div>
            ))}
          </div>
        </Modal>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Liquiditätsplanung (30 / 60 / 90 Tage)                              */
/* ------------------------------------------------------------------ */
export function LiquiditaetView({ personId }: { personId: number }) {
  const [saldo, setSaldo] = useState("0");
  const [data, setData] = useState<any>(null);
  const load = () => api.liquiditaet(personId, Number(saldo.replace(",", ".")) || 0).then(setData);
  useEffect(() => { load(); }, [personId]);

  return (
    <div>
      <div className="page-head">
        <div>
          <h1 className="page-title">Liquiditätsplanung (30 / 60 / 90 Tage)</h1>
          <p className="page-sub">Offene Rechnungen, Ratenpläne, Vertragsfixkosten und bewilligte Leistungen</p>
        </div>
        <div className="toolbar">
          <input className="input" style={{ width: 140 }} placeholder="Startsaldo €" value={saldo} onChange={(e) => setSaldo(e.target.value)} />
          <button className="btn btn-primary" onClick={load}>Berechnen</button>
        </div>
      </div>
      {data && (
        <div className="card">
          <div className="table-wrap">
            <table className="tbl">
              <thead><tr><th>Horizont</th><th className="num">Einnahmen (Leist.)</th><th className="num">Rechnungen</th><th className="num">Raten</th><th className="num">Fixkosten</th><th className="num">Netto</th><th className="num">Prognose-Saldo</th></tr></thead>
              <tbody>
                {data.horizonte.map((h: any) => (
                  <tr key={h.tage}>
                    <td><strong>{h.tage} Tage</strong></td>
                    <td className="num" style={{ color: "#166534" }}>{fmtEur(h.einnahmenLeistungen)}</td>
                    <td className="num">{fmtEur(h.rechnungen)}</td>
                    <td className="num">{fmtEur(h.raten)}</td>
                    <td className="num">{fmtEur(h.fixkosten)}</td>
                    <td className="num" style={{ fontWeight: 700, color: h.netto >= 0 ? "#166534" : "#991b1b" }}>{fmtEur(h.netto)}</td>
                    <td className="num" style={{ fontWeight: 700 }}>{fmtEur(h.prognoseSaldo)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}

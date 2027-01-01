import React, { useEffect, useState } from "react";
import {
  api, BankTx, Beteiligter, fmtDate, fmtEur, Meta, notifyDataChanged, openAkteFenster,
  Person, Ratenplan, Rechnung, triggerDownload, Vertrag, ViewMode,
} from "./api";
import { ConfirmModal, KeyValGrid, Kpi, Modal, OpenAkteBtn, Pill, VertragBadge } from "./ui";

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
  const load = () => api.dashboard(personId).then(setData).catch((e) => setErr(e.message));
  useEffect(() => {
    load();
    const h = () => load();
    window.addEventListener("id365-data-changed", h);
    return () => window.removeEventListener("id365-data-changed", h);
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
          <p className="page-sub">Konsolidierter 360°-Status über InvoiceDesk, Verträge, Versicherungen, Fallakten (SGB), Steuerakten (AO/EStG) &amp; eAkten-DMS</p>
        </div>
        <div className="toolbar">
          <button className="btn btn-win" onClick={() => onNav("eakten")}>📁 eAkten-Schrank (DMS)</button>
          <button className="btn" onClick={() => onNav("posteingang")}>Posteingang ({inv.posteingang})</button>
          <button className="btn btn-primary" onClick={() => openAkteFenster("rechnungen", "neu")}>+ Rechnung erfassen ↗</button>
          <button className="btn" onClick={() => openAkteFenster("vertraege", "neu")}>+ Vertrag anlegen ↗</button>
          <button className="btn" onClick={() => onNav("schreiben")}>Schreiben erstellen</button>
        </div>
      </div>

      <div className="kpi-grid">
        <Kpi label="Offene Rechnungen" value={fmtEur(inv.offeneSumme)} hint={`${inv.offeneRechnungen} Posten · ${inv.ueberfaellige} überfällig`} tone={inv.ueberfaellige > 0 ? "err" : undefined} />
        <Kpi label="SEPA-freigegeben" value={fmtEur(inv.sepaSumme)} hint={`${inv.sepaBereit} manuell freigegeben`} tone={inv.sepaBereit > 0 ? "ok" : undefined} />
        <Kpi label="Ratenpläne (Rest)" value={fmtEur(inv.ratenRestsumme)} hint={`${inv.aktiveRatenplaene} aktive Pläne`} />
        <Kpi label="Fixkosten / Monat" value={fmtEur(inv.fixkostenMonat)} hint={`${inv.aktiveVertraege} aktive Verträge`} />
        <Kpi label="Leistungen / Monat" value={fmtEur(lei.monatlicheLeistungen)} hint={`${lei.aktiveAkten} aktive Fallakten`} tone="ok" />
        <Kpi label="Untätigkeit (§ 88 SGG)" value={String(lei.untaetigkeitWarnungen)} hint={`${lei.offeneRechtsbehelfe} offene Rechtsbehelfe`} tone={lei.untaetigkeitWarnungen > 0 ? "warn" : undefined} />
      </div>

      <div className="grid-2">
        <div className="card">
          <div className="card-head">
            <h2 className="card-title">Kritische Fristen &amp; Stichtage (nächste 30 Tage)</h2>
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
                  <tr key={f.id} className="clickable" onClick={() => onNav("fristen")}>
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
            <h2 className="card-title">Fachbereiche, eAkten &amp; Direktstart</h2>
            <button className="btn btn-sm" onClick={() => { load(); toast("Übersicht aktualisiert", "ok"); }}>Aktualisieren</button>
          </div>
          <div className="card-body" style={{ display: "grid", gap: 8 }}>
            <div className="banner banner-info" style={{ marginBottom: 4 }}>
              <strong>Offener Bankabgleich:</strong> {inv.offeneBankbuchungen} Buchung(en) · <strong>Forderungen offen:</strong> {fmtEur(lei.forderungenOffen)} · <strong>Steuerakten offen:</strong> {data.steuer.offen}
            </div>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
              <button className="btn btn-win" onClick={() => onNav("eakten")}>📁 eAkten-Schrank (DMS)</button>
              <button className="btn" onClick={() => onNav("vertraege")}>Vertragsakten (24 Typen)</button>
              <button className="btn" onClick={() => onNav("lohn")}>Lohn &amp; Arbeitsvertrag</button>
              <button className="btn" onClick={() => onNav("versicherungen")}>Versicherungen &amp; Schäden</button>
              <button className="btn" onClick={() => onNav("nebenkosten")}>Nebenkosten &amp; Zähler</button>
              <button className="btn" onClick={() => onNav("leistungen")}>Fallakten (PROSOZ/A2LL)</button>
              <button className="btn" onClick={() => onNav("steuer")}>Steuerakten (AO/EStG)</button>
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
  meta, personen, personId, vertraege, leistungen, toast,
}: {
  meta: Meta; personen: Person[]; personId: number; vertraege: Vertrag[]; leistungen: any[]; toast: ToastFn;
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
        dateiname: sel.name,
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
          <p className="page-sub">Absteigend nach Eingangsdatum · Original-Dateinamen werden niemals verändert · Steuer immer mit VZ</p>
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
              {analysis?.hinweise?.length > 0 && <div className="banner banner-info">{analysis.hinweise.join(" · ")}</div>}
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
                      {vertraege.map((v) => <option key={v.id} value={v.id}>{v.aktenNr} · {v.titel} ({v.partner})</option>)}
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
/* Rechnungseingangsbuch (360°-Detail, Edit, Delete, Beleg-Split)      */

/* ------------------------------------------------------------------ */
/* Rechnungen & Zahlungsfreigabe (Vollbreite + eigenes Aktenfenster)  */
/* ------------------------------------------------------------------ */
export function RechnungenView({
  meta, personen, vertraege, personId, toast,
}: {
  meta: Meta; personen: Person[]; beteiligte: Beteiligter[]; vertraege: Vertrag[];
  personId: number; viewMode?: ViewMode; onNav: (r: string) => void; toast: ToastFn;
}) {
  const [rows, setRows] = useState<Rechnung[]>([]);
  const [statusFilter, setStatusFilter] = useState("");
  const [katFilter, setKatFilter] = useState("");
  const [q, setQ] = useState("");

  const load = () => api.rechnungen(personId).then(setRows).catch((e) => toast(e.message, "err"));
  useEffect(() => {
    load();
    const h = () => load();
    window.addEventListener("id365-data-changed", h);
    return () => window.removeEventListener("id365-data-changed", h);
  }, [personId]);

  const filtered = rows.filter((r) => {
    if (statusFilter && r.status !== statusFilter) return false;
    if (katFilter && r.kategorie !== katFilter) return false;
    if (q && !`${r.rechnungsNr} ${r.titel} ${r.glaeubiger} ${r.rechnungsnummer} ${r.verwendungszweck}`.toLowerCase().includes(q.toLowerCase())) return false;
    return true;
  });

  const offen = filtered.filter((r) => r.status !== "Bezahlt" && r.status !== "Storniert");
  const sumOffen = offen.reduce((s, r) => s + Number(r.betrag || 0), 0);
  const ueberfaellig = offen.filter((r) => (r.faelligAm && r.faelligAm < meta.today) || /mahnung/i.test(r.status || ""));
  const sepaFrei = offen.filter((r) => r.sepaFreigegeben);

  return (
    <div>
      <div className="page-head">
        <div>
          <h1 className="page-title">Rechnungseingangsbuch &amp; Belegakten</h1>
          <p className="page-sub">Übersichtliche Vollbreiten-Liste · Manuelle SEPA-Freigabe · Doppelklick öffnet die Rechnungsmaske samt Beleg-eAkte im neuen Fenster</p>
        </div>
        <div className="toolbar">
          <a className="btn" href={`/api/berichte/rechnungen.pdf${personId ? `?personId=${personId}` : ""}`} target="_blank" rel="noreferrer">PDF-Rechnungsbuch</a>
          <button className="btn btn-primary" onClick={() => openAkteFenster("rechnungen", "neu")}>+ Rechnung &amp; Beleg erfassen ↗</button>
        </div>
      </div>

      <div className="kpi-grid">
        <Kpi label="Offene Forderungen" value={fmtEur(sumOffen)} hint={`${offen.length} unbezahlte Posten`} tone={sumOffen > 0 ? "warn" : "ok"} />
        <Kpi label="Überfällig / Mahnung" value={String(ueberfaellig.length)} hint={fmtEur(ueberfaellig.reduce((s, x) => s + x.betrag, 0))} tone={ueberfaellig.length > 0 ? "err" : "ok"} />
        <Kpi label="SEPA manuell freigegeben" value={fmtEur(sepaFrei.reduce((s, x) => s + x.betrag, 0))} hint={`${sepaFrei.length} Posten bereit für XML-Lauf`} tone={sepaFrei.length > 0 ? "ok" : undefined} />
        <Kpi label="Gesamtbestand (Filter)" value={String(filtered.length)} hint={`${rows.filter((r) => r.status === "Bezahlt").length} erledigt`} />
      </div>

      <div className="card">
        <div className="card-head">
          <div className="toolbar" style={{ flex: 1 }}>
            <input className="input" style={{ maxWidth: 280 }} placeholder="Gläubiger, Rechnungs-Nr., Betreff …" value={q} onChange={(e) => setQ(e.target.value)} />
            <select className="select" style={{ maxWidth: 175 }} value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
              <option value="">Alle Status</option>
              <option>Offen</option><option>In Prüfung</option><option>Teilbezahlt</option><option>Mahnung</option><option>Bezahlt</option><option>Storniert</option>
            </select>
            <select className="select" style={{ maxWidth: 195 }} value={katFilter} onChange={(e) => setKatFilter(e.target.value)}>
              <option value="">Alle Kategorien</option>
              {meta.rules.kategorien.map((k) => <option key={k} value={k}>{k}</option>)}
            </select>
          </div>
          <span className="muted" style={{ fontSize: 12 }}>Doppelklick öffnet Rechnung &amp; eAkte im neuen Fenster</span>
        </div>
        <div className="table-wrap">
          <table className="tbl">
            <thead>
              <tr>
                <th>Beleg-Nr.</th>
                <th>Gläubiger / Gegenstand</th>
                <th>Verknüpfter Vertrag</th>
                <th>Fällig am</th>
                <th className="num">Betrag</th>
                <th>SEPA-Freigabe</th>
                <th>Status</th>
                <th>Belegakte &amp; Bearbeiten</th>
              </tr>
            </thead>
            <tbody>
              {filtered.length === 0 && <tr><td colSpan={8} className="muted">Keine Rechnungen für diesen Filter gefunden.</td></tr>}
              {filtered.map((r) => (
                <tr key={r.id} className="clickable" onDoubleClick={() => openAkteFenster("rechnungen", r.id)}>
                  <td className="mono">
                    <strong>{r.rechnungsNr}</strong>
                    <div className="muted" style={{ fontSize: 11 }}>{r.belegart || "Rechnung"}</div>
                  </td>
                  <td>
                    <strong>{r.glaeubiger || r.titel}</strong>
                    <div className="muted" style={{ fontSize: 11.5 }}>
                      {r.titel}{r.rechnungsnummer ? ` · Rg.-Nr. ${r.rechnungsnummer}` : ""}{r.personId ? ` · ${personen.find((p) => p.id === r.personId)?.name || ""}` : ""}
                    </div>
                  </td>
                  <td>{r.vertragId ? <VertragBadge vertragId={r.vertragId} vertraege={vertraege} /> : <span className="muted">–</span>}</td>
                  <td className="num">
                    {fmtDate(r.faelligAm)}
                    {r.faelligAm && r.faelligAm < meta.today && r.status !== "Bezahlt" && <div><Pill label="Überfällig" tone="err" /></div>}
                  </td>
                  <td className="num"><strong>{fmtEur(r.betrag)}</strong></td>
                  <td>
                    <button
                      type="button"
                      className={`btn btn-sm ${r.sepaFreigegeben ? "btn-primary" : ""}`}
                      title="Manuelle SEPA-Freigabe ein-/ausschalten (niemals automatisch)"
                      onClick={async (e) => {
                        e.stopPropagation();
                        try {
                          await api.freigabeRechnung(r.id, !r.sepaFreigegeben);
                          notifyDataChanged("rechnungen");
                          load();
                          toast(!r.sepaFreigegeben ? "Manuell für SEPA freigegeben" : "SEPA-Freigabe entzogen", "info");
                        } catch (err: any) { toast(err.message, "err"); }
                      }}
                    >
                      {r.sepaFreigegeben ? "✓ Freigegeben" : "Freigeben"}
                    </button>
                  </td>
                  <td><Pill label={r.status} /></td>
                  <td><OpenAkteBtn modul="rechnungen" recordId={r.id} label="📁 Belegakte & Bearbeiten ↗" /></td>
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
/* Ratenzahlungspläne (360°-Detail, Edit, Delete, Ratenbuchung & PDF) */
/* ------------------------------------------------------------------ */
export function RatenplaeneView({ personen, personId, meta, toast }: { personen: Person[]; personId: number; meta: Meta; toast: ToastFn }) {
  const [rows, setRows] = useState<Ratenplan[]>([]);
  const [sel, setSel] = useState<Ratenplan | null>(null);
  const [showNew, setShowNew] = useState(false);
  const [editPlan, setEditPlan] = useState<any | null>(null);
  const [delPlan, setDelPlan] = useState<Ratenplan | null>(null);
  const [form, setForm] = useState({ titel: "", glaeubiger: "", aktenzeichen: "", gesamtbetrag: "", anzahlRaten: "6", rateBetrag: "", ersteRateAm: meta.today, personId: String(personId || ""), notizen: "" });
  const load = () => api.ratenplaene(personId).then((r) => { setRows(r); if (sel) setSel(r.find((x) => x.id === sel.id) || r[0] || null); else if (r[0]) setSel(r[0]); }).catch((e) => toast(e.message, "err"));
  useEffect(() => { load(); }, [personId]);

  return (
    <div>
      <div className="page-head">
        <div>
          <h1 className="page-title">Ratenzahlungspläne</h1>
          <p className="page-sub">Ratenplan-Generator, Bearbeitung, Zahlungsbuchung &amp; druckbares PDF-Nachverfolgungsformular</p>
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
            {sel && (
              <div className="toolbar">
                <OpenAkteBtn modul="ratenplaene" recordId={sel.id} label="📁 eAkte & Bearbeiten ↗" />
                <a className="btn btn-sm btn-primary" href={`/api/ratenplaene/${sel.id}/pdf`} target="_blank" rel="noreferrer">PDF-Formular</a>
                <button className="btn btn-sm btn-danger" onClick={() => setDelPlan(sel)}>Löschen</button>
              </div>
            )}
          </div>
          {!sel ? <div className="card-body muted">Wählen Sie einen Ratenplan aus.</div> : (
            <div className="card-body">
              <KeyValGrid items={[
                { label: "Gläubiger", value: sel.glaeubiger || "–" },
                { label: "Aktenzeichen", value: <span className="mono">{sel.aktenzeichen || "–"}</span> },
                { label: "Gezahlt / Gesamt", value: `${fmtEur(sel.summary.gezahltSumme)} / ${fmtEur(sel.summary.planSumme)}` },
                { label: "Offene Raten", value: `${sel.summary.offeneRaten} von ${sel.summary.anzahlRaten}` },
              ]} />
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
            <div className="field"><label>Gesamtbetrag (€) *</label><input className="input num" value={form.gesamtbetrag} onChange={(e) => setForm({ ...form, gesamtbetrag: e.target.value })} /></div>
            <div className="field"><label>Anzahl Raten</label><input type="number" className="input" value={form.anzahlRaten} onChange={(e) => setForm({ ...form, anzahlRaten: e.target.value })} /></div>
            <div className="field"><label>Alternativ feste Rate (€)</label><input className="input num" placeholder="optional" value={form.rateBetrag} onChange={(e) => setForm({ ...form, rateBetrag: e.target.value })} /></div>
            <div className="field"><label>Erste Rate am</label><input type="date" className="input" value={form.ersteRateAm} onChange={(e) => setForm({ ...form, ersteRateAm: e.target.value })} /></div>
            <div className="field"><label>Person</label>
              <select className="select" value={form.personId} onChange={(e) => setForm({ ...form, personId: e.target.value })}>
                <option value="">— allgemein —</option>{personen.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            </div>
            <div className="field col-span-2"><label>Notizen</label><textarea className="textarea" value={form.notizen} onChange={(e) => setForm({ ...form, notizen: e.target.value })} /></div>
          </div>
        </Modal>
      )}

      {editPlan && (
        <Modal title="Ratenplan-Stammdaten bearbeiten" onClose={() => setEditPlan(null)} footer={
          <>
            <button className="btn" onClick={() => setEditPlan(null)}>Abbrechen</button>
            <button className="btn btn-primary" onClick={async () => {
              try { await api.updateRatenplan(editPlan.id, editPlan); toast("Ratenplan aktualisiert", "ok"); setEditPlan(null); load(); } catch (e: any) { toast(e.message, "err"); }
            }}>Speichern</button>
          </>
        }>
          <div className="form-grid">
            <div className="field"><label>Titel</label><input className="input" value={editPlan.titel} onChange={(e) => setEditPlan({ ...editPlan, titel: e.target.value })} /></div>
            <div className="field"><label>Gläubiger</label><input className="input" value={editPlan.glaeubiger} onChange={(e) => setEditPlan({ ...editPlan, glaeubiger: e.target.value })} /></div>
            <div className="field"><label>Aktenzeichen</label><input className="input" value={editPlan.aktenzeichen} onChange={(e) => setEditPlan({ ...editPlan, aktenzeichen: e.target.value })} /></div>
            <div className="field"><label>Status</label><select className="select" value={editPlan.status} onChange={(e) => setEditPlan({ ...editPlan, status: e.target.value })}><option>Aktiv</option><option>Pausiert</option><option>Erledigt</option></select></div>
            <div className="field col-span-2"><label>Notizen</label><textarea className="textarea" value={editPlan.notizen} onChange={(e) => setEditPlan({ ...editPlan, notizen: e.target.value })} /></div>
          </div>
        </Modal>
      )}

      {delPlan && (
        <ConfirmModal title="Ratenplan löschen?" message={`Ratenplan ${delPlan.planNr} (${delPlan.titel}) wirklich löschen?`} danger confirmLabel="Löschen" onCancel={() => setDelPlan(null)} onConfirm={async () => {
          try { await api.deleteRatenplan(delPlan.id); toast("Ratenplan gelöscht", "ok"); setDelPlan(null); setSel(null); load(); } catch (e: any) { toast(e.message, "err"); }
        }} />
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
  const [delTx, setDelTx] = useState<BankTx | null>(null);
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
            <thead><tr><th>Datum</th><th>Gegenkonto / Verwendungszweck</th><th>Vertrag / Beleg</th><th className="num">Betrag</th><th>Status</th><th>Aktion</th></tr></thead>
            <tbody>
              {rows.length === 0 && <tr><td colSpan={6} className="muted">Noch keine Kontoumsätze importiert.</td></tr>}
              {rows.map((tx) => (
                <tr key={tx.id}>
                  <td className="num">{fmtDate(tx.buchungsdatum)}</td>
                  <td><strong>{tx.gegenkonto || tx.titel}</strong><div className="muted" style={{ fontSize: 11.5 }}>{tx.verwendungszweck}</div></td>
                  <td>{tx.vertragId ? <VertragBadge vertragId={tx.vertragId} vertraege={vertraege} /> : tx.rechnungId ? <Pill label={`Beleg #${tx.rechnungId}`} tone="info" /> : "–"}</td>
                  <td className="num" style={{ color: tx.betrag < 0 ? "#991b1b" : "#166534", fontWeight: 600 }}>{fmtEur(tx.betrag)}</td>
                  <td><Pill label={tx.abgleichStatus} /> {tx.gesperrt && <Pill label="Vertrags-Lock" tone="err" />}</td>
                  <td style={{ whiteSpace: "nowrap" }}>
                    {!tx.gesperrt && <button className="btn btn-sm" onClick={() => { setSel(tx); setZielTyp("rechnung"); setZielId(""); }}>Abgleichen</button>}{" "}
                    <button className="btn btn-sm btn-danger" onClick={() => setDelTx(tx)}>✕</button>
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

      {delTx && (
        <ConfirmModal title="Kontoumsatz löschen?" message={`Buchung "${delTx.gegenkonto || delTx.titel}" (${fmtEur(delTx.betrag)}) löschen?`} danger confirmLabel="Löschen" onCancel={() => setDelTx(null)} onConfirm={async () => {
          try { await api.deleteBank(delTx.id); toast("Buchung gelöscht", "ok"); setDelTx(null); load(); } catch (e: any) { toast(e.message, "err"); }
        }} />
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
/* Vertragsakten: Alle vertragsspezifischen Felder + Fachfunktionen   */

/* ------------------------------------------------------------------ */
/* Vertragsakten (24 Vertragstypen, Fachrechner & eAkte im Fenster)   */
/* ------------------------------------------------------------------ */
export function VertraegeView({
  meta, personen, personId, onChanged, toast,
}: {
  meta: Meta; personen: Person[]; beteiligte: Beteiligter[]; personId: number; viewMode?: ViewMode;
  onNav: (r: string) => void; onChanged?: () => void; toast: ToastFn;
}) {
  const [rows, setRows] = useState<Vertrag[]>([]);
  const [katFilter, setKatFilter] = useState("");
  const [typFilter, setTypFilter] = useState("");
  const [q, setQ] = useState("");

  const load = () => api.vertraege(personId).then((r) => { setRows(r); if (onChanged) onChanged(); }).catch((e) => toast(e.message, "err"));
  useEffect(() => {
    load();
    const h = () => load();
    window.addEventListener("id365-data-changed", h);
    return () => window.removeEventListener("id365-data-changed", h);
  }, [personId]);

  const filtered = rows.filter((v) => {
    if (katFilter && v.kategorie !== katFilter) return false;
    if (typFilter && v.typId !== typFilter) return false;
    if (q && !`${v.aktenNr} ${v.titel} ${v.partner} ${v.vertragsnummer} ${v.kundennummer} ${v.typLabel || ""}`.toLowerCase().includes(q.toLowerCase())) return false;
    return true;
  });

  const aktiv = filtered.filter((v) => v.status === "Aktiv");
  const monatsFix = aktiv.reduce((s, v) => {
    const b = Number(v.betrag || 0);
    const iv = (v.intervall || "monatlich").toLowerCase();
    if (iv.startsWith("j")) return s + b / 12;
    if (iv.startsWith("q") || iv.includes("viertel")) return s + b / 3;
    if (iv.startsWith("halb")) return s + b / 6;
    return s + b;
  }, 0);
  const typCount = new Set(rows.map((v) => v.typId).filter(Boolean)).size;

  return (
    <div>
      <div className="page-head">
        <div>
          <h1 className="page-title">Vertragsakten-Register (24 Vertragstypen &amp; eAkte)</h1>
          <p className="page-sub">Alle typspezifischen Vertragsfelder, Fachrechner (§ 558 BGB Mieterhöhung, Strom/Gas-Jahresprognose, AfA, Kündigungsschreiben) &amp; Vertrags-eAkte im eigenen Fenster</p>
        </div>
        <div className="toolbar">
          <button className="btn btn-primary" onClick={() => openAkteFenster("vertraege", "neu")}>+ Neue Vertragsakte eröffnen ↗</button>
        </div>
      </div>

      <div className="kpi-grid">
        <Kpi label="Aktive Vertragsakten" value={String(aktiv.length)} hint={`${filtered.length} Verträge gesamt im Filter`} />
        <Kpi label="Monatliche Belastung" value={fmtEur(monatsFix)} hint="Umgerechnet auf Monatsbasis" />
        <Kpi label="Jahresvolumen" value={fmtEur(monatsFix * 12)} hint="Laufende Vertragsbindung / Jahr" />
        <Kpi label="Aktentypen genutzt" value={`${typCount} / ${meta.aktentypen.length}`} hint="Spezifische Fachmasken verfügbar" tone="ok" />
      </div>

      <div className="card">
        <div className="card-head">
          <div className="toolbar" style={{ flex: 1 }}>
            <input className="input" style={{ maxWidth: 270 }} placeholder="Akten-Nr., Vertrag, Partner, Nr. suchen …" value={q} onChange={(e) => setQ(e.target.value)} />
            <select className="select" style={{ maxWidth: 190 }} value={katFilter} onChange={(e) => setKatFilter(e.target.value)}>
              <option value="">Alle Kategorien</option>
              {Array.from(new Set(meta.aktentypen.map((t) => t.kategorie))).map((k) => <option key={k} value={k}>{k}</option>)}
            </select>
            <select className="select" style={{ maxWidth: 230 }} value={typFilter} onChange={(e) => setTypFilter(e.target.value)}>
              <option value="">Alle {meta.aktentypen.length} Vertragstypen</option>
              {meta.aktentypen.map((t) => <option key={t.id} value={t.id}>{t.label}</option>)}
            </select>
          </div>
          <span className="muted" style={{ fontSize: 12 }}>Doppelklick öffnet die typspezifische Vertragsmaske inkl. eAkte im neuen Fenster</span>
        </div>
        <div className="table-wrap">
          <table className="tbl">
            <thead>
              <tr>
                <th>Akten-Nr.</th>
                <th>Vertragsbezeichnung &amp; Partner</th>
                <th>Vertragstyp (Schema)</th>
                <th>Vertrags- / Kd.-Nr.</th>
                <th>Beginn / Ablauf</th>
                <th>Künd.-Frist</th>
                <th className="num">Beitrag / Entgelt</th>
                <th>Status</th>
                <th>Vertragsakte &amp; Fachmaske</th>
              </tr>
            </thead>
            <tbody>
              {filtered.length === 0 && <tr><td colSpan={9} className="muted">Keine Vertragsakten für diesen Filter gefunden.</td></tr>}
              {filtered.map((v) => {
                const typ = meta.aktentypen.find((t) => t.id === v.typId);
                return (
                  <tr key={v.id} className="clickable" onDoubleClick={() => openAkteFenster("vertraege", v.id)}>
                    <td className="mono"><strong>{v.aktenNr}</strong></td>
                    <td>
                      <strong>{v.titel}</strong>
                      <div className="muted" style={{ fontSize: 11.5 }}>{v.partner || "–"}{v.personId ? ` · ${personen.find((p) => p.id === v.personId)?.name || ""}` : ""}</div>
                    </td>
                    <td><Pill label={typ?.label || v.typLabel || v.typId || "Vertrag"} tone="info" /></td>
                    <td className="mono">{v.vertragsnummer || v.kundennummer || "–"}</td>
                    <td className="num">{fmtDate(v.beginn)}{v.ende ? ` – ${fmtDate(v.ende)}` : ""}</td>
                    <td className="num">{v.kuendigungsfristMonate ? `${v.kuendigungsfristMonate} Mon.` : "–"}</td>
                    <td className="num"><strong>{fmtEur(v.betrag)}</strong> <span className="muted" style={{ fontSize: 11 }}>/{(v.intervall || "mtl.").slice(0, 3)}</span></td>
                    <td><Pill label={v.status || "Aktiv"} /></td>
                    <td><OpenAkteBtn modul="vertraege" recordId={v.id} label="📁 Vertragsakte & Bearbeiten ↗" /></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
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
          <input className="input num" style={{ width: 140 }} placeholder="Startsaldo €" value={saldo} onChange={(e) => setSaldo(e.target.value)} />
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

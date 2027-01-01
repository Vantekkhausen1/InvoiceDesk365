import React, { useEffect, useState } from "react";
import {
  api, Beteiligter, fmtDate, fmtEur, Meta, openAkteFenster, openInSchreiben,
  Person, Rechnung, Vertrag, ViewMode,
} from "./api";
import { Kpi, OpenAkteBtn, Pill, VertragBadge } from "./ui";

type ToastFn = (text: string, kind?: "ok" | "err" | "info") => void;

function useLiveReload(cb: () => void, deps: any[]) {
  useEffect(() => {
    cb();
    const h = () => cb();
    window.addEventListener("id365-data-changed", h);
    return () => window.removeEventListener("id365-data-changed", h);
  }, deps);
}

/* ==========================================================================
   1. LOHNABRECHNUNGEN & JAHRESLOHNKONTO (29-FELDER-MASKE IM NEUEN FENSTER)
   ========================================================================== */
export function LohnView({
  personen, vertraege, personId, toast,
}: {
  personen: Person[]; vertraege: Vertrag[]; personId: number; viewMode?: ViewMode;
  onNav?: (r: string) => void; toast: ToastFn;
}) {
  const [rows, setRows] = useState<any[]>([]);
  const [jahr, setJahr] = useState<string>("");
  const [vertragFilter, setVertragFilter] = useState<number>(0);
  const [q, setQ] = useState("");

  const load = () => api.lohn(personId).then(setRows).catch((e) => toast(e.message, "err"));
  useLiveReload(load, [personId]);

  const arbeitsVertraege = vertraege.filter((v) => v.typId === "Arbeitsvertrag" || v.typId === "Nebenjob / Minijob" || v.kategorie === "Einkommen");
  const jahre = Array.from(new Set(rows.map((r) => String(r.monat || "").slice(0, 4)).filter(Boolean))).sort().reverse();

  const filtered = rows.filter((r) => {
    if (jahr && String(r.monat || "").slice(0, 4) !== jahr) return false;
    if (vertragFilter && Number(r.vertragId || 0) !== vertragFilter) return false;
    if (q && !`${r.titel} ${r.arbeitgeber} ${r.monat} ${r.vertragTitel || ""}`.toLowerCase().includes(q.toLowerCase())) return false;
    return true;
  });

  const getBrutto = (r: any) => Number(r.gesamtbrutto ?? r.brutto ?? 0);
  const getAusz = (r: any) => Number(r.auszahlungsbetrag ?? r.nettoverdienst ?? r.auszahlung ?? r.netto ?? 0);
  const getSteuer = (r: any) => Number(r.lohnsteuer || 0) + Number(r.soli || 0) + Number(r.kirchensteuer || 0);
  const getSv = (r: any) => Number(r.kvAn || 0) + Number(r.rvAn || 0) + Number(r.avAn || 0) + Number(r.pvAn || 0);

  const sumBrutto = filtered.reduce((s, r) => s + getBrutto(r), 0);
  const sumNetto = filtered.reduce((s, r) => s + getAusz(r), 0);
  const sumSteuer = filtered.reduce((s, r) => s + getSteuer(r), 0);
  const sumSv = filtered.reduce((s, r) => s + getSv(r), 0);
  const ohneVertrag = filtered.filter((r) => !r.vertragId).length;

  return (
    <div>
      <div className="page-head">
        <div>
          <h1 className="page-title">Lohnabrechnungen &amp; Jahreslohnkonto</h1>
          <p className="page-sub">29-Felder-Entgeltabrechnung (Brutto, LSt/SolZ/KiSt, KV/RV/AV/PV, bAV, VWL, Stunden &amp; Gleitzeit) · Verknüpft mit Arbeitsvertrag &amp; Lohn-eAkte</p>
        </div>
        <div className="toolbar">
          <button className="btn btn-primary" onClick={() => openAkteFenster("lohn", "neu")}>+ Lohnabrechnung erfassen ↗</button>
        </div>
      </div>

      <div className="kpi-grid">
        <Kpi label="Gesamt-Brutto (Auswahl)" value={fmtEur(sumBrutto)} hint={`${filtered.length} Abrechnung(en)`} />
        <Kpi label="Überweisungsbetrag" value={fmtEur(sumNetto)} hint="Ausgezahltes Entgelt" tone="ok" />
        <Kpi label="LSt · SolZ · KiSt" value={fmtEur(sumSteuer)} hint="Relevant für Anlage N" />
        <Kpi label="AN-Sozialabgaben" value={fmtEur(sumSv)} hint="KV + RV + AV + PV (Anlage Vorsorge)" />
        <Kpi label="Vertragszuordnung" value={ohneVertrag === 0 ? "100 % verknüpft" : `${ohneVertrag} offen`} hint={`${arbeitsVertraege.length} Arbeitsvertrag/-verträge`} tone={ohneVertrag > 0 ? "warn" : "ok"} />
      </div>

      <div className="card">
        <div className="card-head">
          <div className="toolbar" style={{ flex: 1 }}>
            <input className="input" style={{ maxWidth: 280 }} placeholder="Suche nach Monat, Arbeitgeber, Vertrag …" value={q} onChange={(e) => setQ(e.target.value)} />
            <select className="select" style={{ maxWidth: 150 }} value={jahr} onChange={(e) => setJahr(e.target.value)}>
              <option value="">Alle Jahre</option>
              {jahre.map((j) => <option key={j} value={j}>Jahr {j}</option>)}
            </select>
            <select className="select" style={{ maxWidth: 260 }} value={vertragFilter} onChange={(e) => setVertragFilter(Number(e.target.value))}>
              <option value={0}>Alle Arbeitsverträge</option>
              {arbeitsVertraege.map((v) => <option key={v.id} value={v.id}>{v.aktenNr} · {v.titel}</option>)}
            </select>
          </div>
          <span className="muted" style={{ fontSize: 12 }}>Doppelklick öffnet Lohnmaske &amp; eAkte im neuen Fenster</span>
        </div>
        <div className="table-wrap">
          <table className="tbl">
            <thead>
              <tr>
                <th>Periode</th>
                <th>Arbeitgeber &amp; Bezeichnung</th>
                <th>Zugeordneter Arbeitsvertrag</th>
                <th>StKl.</th>
                <th className="num">Gesamtbrutto</th>
                <th className="num">Steuern</th>
                <th className="num">SV (AN)</th>
                <th className="num">Auszahlung</th>
                <th>Art</th>
                <th>Akte &amp; Maske</th>
              </tr>
            </thead>
            <tbody>
              {filtered.length === 0 && (
                <tr><td colSpan={10} className="muted">Keine Lohnabrechnungen für diesen Filter vorhanden.</td></tr>
              )}
              {filtered.map((r) => (
                <tr key={r.id} className="clickable" onDoubleClick={() => openAkteFenster("lohn", r.id)}>
                  <td className="mono"><strong>{r.monat || "–"}</strong></td>
                  <td>
                    <strong>{r.arbeitgeber || r.titel}</strong>
                    <div className="muted" style={{ fontSize: 11.5 }}>{r.titel}{r.personId ? ` · ${personen.find((p) => p.id === r.personId)?.name || ""}` : ""}</div>
                  </td>
                  <td><VertragBadge vertragId={r.vertragId} vertragTitel={r.vertragTitel} vertragAktenNr={r.vertragAktenNr} autoMatched={r.vertragAutoMatched} vertraege={vertraege} /></td>
                  <td className="mono">{r.steuerklasse || r.fachdaten?.steuerklasse || "–"}</td>
                  <td className="num">{fmtEur(getBrutto(r))}</td>
                  <td className="num">{fmtEur(getSteuer(r))}</td>
                  <td className="num">{fmtEur(getSv(r))}</td>
                  <td className="num"><strong>{fmtEur(getAusz(r))}</strong></td>
                  <td><Pill label={r.art || "Erst-Abrechnung"} /></td>
                  <td><OpenAkteBtn modul="lohn" recordId={r.id} label="📁 eAkte & Bearbeiten ↗" /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

/* ==========================================================================
   2. ABWESENHEITEN, URLAUBSKONTO & ARBEITSUNFÄHIGKEIT (eAU)
   ========================================================================== */
export function AbwesenheitenView({
  vertraege, personId, toast,
}: {
  personen: Person[]; vertraege: Vertrag[]; personId: number; viewMode?: ViewMode;
  onNav?: (r: string) => void; toast: ToastFn;
}) {
  const [rows, setRows] = useState<any[]>([]);
  const [konto, setKonto] = useState<any>(null);
  const [artFilter, setArtFilter] = useState("");

  const load = () => {
    api.abwesenheiten(personId).then(setRows).catch((e) => toast(e.message, "err"));
    api.abwesenheitenKonto(personId).then(setKonto).catch(() => {});
  };
  useLiveReload(load, [personId]);

  const arbeitsVertraege = vertraege.filter((v) => v.typId === "Arbeitsvertrag" || v.typId === "Nebenjob / Minijob" || v.kategorie === "Einkommen");
  const jahresAnspruch = konto?.urlaubAnspruch ?? (arbeitsVertraege.reduce((s, v) => s + Number(v.zusatzdaten?.urlaubstage || 30), 0) || 30);
  const urlaubGenommen = konto?.urlaubGenommen ?? rows.filter((r) => r.art === "Urlaub").reduce((s, r) => s + Number(r.tage || 0), 0);
  const restUrlaub = konto?.resturlaub ?? Math.max(0, jahresAnspruch - urlaubGenommen);
  const auTage = konto?.krankheitstage ?? rows.filter((r) => /krank/i.test(r.art || "")).reduce((s, r) => s + Number(r.tage || 0), 0);
  const homeofficeTage = konto?.homeofficeTage ?? rows.filter((r) => r.art === "Homeoffice").reduce((s, r) => s + Number(r.tage || 0), 0);

  const filtered = rows.filter((r) => !artFilter || r.art === artFilter);

  return (
    <div>
      <div className="page-head">
        <div>
          <h1 className="page-title">Abwesenheiten, Urlaubskonto &amp; eAU-Nachweise</h1>
          <p className="page-sub">Urlaubsanspruch direkt aus Arbeitsvertrag · Krankmeldungen (EFZ-Frist 6 Wochen / Krankengeld), Sonderurlaub &amp; Homeoffice-Tage (Anlage N)</p>
        </div>
        <div className="toolbar">
          <button className="btn btn-primary" onClick={() => openAkteFenster("abwesenheiten", "neu")}>+ Abwesenheit / AU erfassen ↗</button>
        </div>
      </div>

      <div className="kpi-grid">
        <Kpi label="Urlaubsanspruch / Jahr" value={`${jahresAnspruch} Tage`} hint={arbeitsVertraege[0] ? `Aus ${arbeitsVertraege[0].titel}` : "Inkl. Resturlaub"} />
        <Kpi label="Urlaub genommen" value={`${urlaubGenommen} Tage`} hint="Erholungsurlaub" />
        <Kpi label="Verbleibender Resturlaub" value={`${restUrlaub} Tage`} hint="Aktuelles Urlaubskonto" tone={restUrlaub > 0 ? "ok" : "warn"} />
        <Kpi label="Krankheit / AU-Tage" value={`${auTage} Tage`} hint={auTage >= 42 ? "Achtung: 42-Tage-EFZ-Grenze (§ 3 EntgFG)!" : "Innerhalb Entgeltfortzahlung"} tone={auTage >= 42 ? "err" : undefined} />
        <Kpi label="Homeoffice-Tage" value={`${homeofficeTage} Tage`} hint={`Steuerpauschale ${fmtEur(Math.min(homeofficeTage * 6, 1260))}`} />
      </div>

      <div className="card">
        <div className="card-head">
          <div className="toolbar">
            <select className="select" style={{ maxWidth: 240 }} value={artFilter} onChange={(e) => setArtFilter(e.target.value)}>
              <option value="">Alle Abwesenheitsarten</option>
              {Array.from(new Set(rows.map((r) => r.art).filter(Boolean))).map((a) => <option key={a} value={a}>{a}</option>)}
            </select>
          </div>
          <span className="muted" style={{ fontSize: 12 }}>Doppelklick öffnet Bearbeitungsmaske &amp; Personal-/Attest-eAkte</span>
        </div>
        <div className="table-wrap">
          <table className="tbl">
            <thead>
              <tr>
                <th>Zeitraum</th>
                <th>Art</th>
                <th>Bezeichnung / Anlass</th>
                <th>Zugeordneter Arbeitsvertrag</th>
                <th className="num">Arbeitstage</th>
                <th>eAU / Attest</th>
                <th>Status</th>
                <th>Akte &amp; Maske</th>
              </tr>
            </thead>
            <tbody>
              {filtered.length === 0 && <tr><td colSpan={8} className="muted">Keine Abwesenheiten vorhanden.</td></tr>}
              {filtered.map((r) => (
                <tr key={r.id} className="clickable" onDoubleClick={() => openAkteFenster("abwesenheiten", r.id)}>
                  <td className="num"><strong>{fmtDate(r.von)}</strong> – {fmtDate(r.bis)}</td>
                  <td><Pill label={r.art || "Urlaub"} /></td>
                  <td><strong>{r.titel || r.art}</strong></td>
                  <td><VertragBadge vertragId={r.vertragId} vertragTitel={r.vertragTitel} vertragAktenNr={r.vertragAktenNr} autoMatched={r.vertragAutoMatched} vertraege={vertraege} /></td>
                  <td className="num"><strong>{r.tage} T.</strong></td>
                  <td>{r.attest ? <Pill label={r.attest} tone="info" /> : "–"}</td>
                  <td><Pill label={r.status || "Genehmigt"} /></td>
                  <td><OpenAkteBtn modul="abwesenheiten" recordId={r.id} label="📁 eAkte & Bearbeiten ↗" /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

/* ==========================================================================
   3. VERSICHERUNGS-COCKPIT (8-SÄULEN-BEDARFSMATRIX, POLICEN & SCHADENMELDUNG)
   ========================================================================== */
export function VersicherungenView({
  personen, personId, onNav, toast,
}: {
  meta: Meta; personen: Person[]; beteiligte: Beteiligter[]; personId: number;
  onNav: (r: string) => void; onChanged?: () => void; toast: ToastFn;
}) {
  const [cockpit, setCockpit] = useState<any>(null);
  const [q, setQ] = useState("");

  const load = () => api.versicherungenCockpit(personId).then(setCockpit).catch((e) => toast(e.message, "err"));
  useLiveReload(load, [personId]);

  const policen: any[] = cockpit?.policen || [];
  const matrix: any[] = cockpit?.bedarfsmatrix || [];
  const kpis = cockpit?.kpis || { aktivePolicen: 0, praemieJahr: 0, praemieMonat: 0, offeneSchaeden: 0, gefordertGesamt: 0, ausgezahltGesamt: 0 };
  const luecken = matrix.filter((m) => !m.abgedeckt).length;

  const filtered = policen.filter((p) => {
    if (q && !`${p.titel} ${p.partner} ${p.vertragsnummer} ${p.zusatzdaten?.versicherungszweig || ""}`.toLowerCase().includes(q.toLowerCase())) return false;
    return true;
  });

  return (
    <div>
      <div className="page-head">
        <div>
          <h1 className="page-title">Versicherungs-Cockpit &amp; Policenverwaltung</h1>
          <p className="page-sub">8-Säulen-Versorgungsanalyse, Versicherungssummen, Selbstbeteiligungen, Ablauf-/Kündigungsfristen, Beitragsbescheinigungen (§ 10 EStG) &amp; Policen-eAkte</p>
        </div>
        <div className="toolbar">
          <button className="btn" onClick={() => onNav("schaeden")}>Schadensfälle ({kpis.offeneSchaeden || 0})</button>
          <button className="btn" onClick={() => openAkteFenster("schaeden", "neu")}>+ Schadensfall melden ↗</button>
          <button className="btn btn-primary" onClick={() => openAkteFenster("versicherungen", "neu")}>+ Neue Police anlegen ↗</button>
        </div>
      </div>

      <div className="kpi-grid">
        <Kpi label="Aktive Policen" value={String(kpis.aktivePolicen)} hint="Versicherungsverträge im Bestand" />
        <Kpi label="Jahresprämien gesamt" value={fmtEur(kpis.praemieJahr)} hint={`${fmtEur(kpis.praemieMonat)} / Monat`} />
        <Kpi label="Deckungscheck (8 Säulen)" value={luecken === 0 ? "Vollständig" : `${8 - luecken} / 8 abgedeckt`} hint={`${luecken} offene Bedarfssäule(n)`} tone={luecken > 2 ? "warn" : "ok"} />
        <Kpi label="Schadenregulierung" value={`${kpis.offeneSchaeden || 0} offen`} hint={`Erstattet: ${fmtEur(kpis.ausgezahltGesamt || 0)}`} tone={(kpis.offeneSchaeden || 0) > 0 ? "warn" : "ok"} />
      </div>

      {matrix.length > 0 && (
        <div className="card">
          <div className="card-head">
            <h2 className="card-title">8-Säulen-Deckungs- &amp; Bedarfsmatrix (Klick öffnet Police bzw. Neuanlage im neuen Fenster)</h2>
          </div>
          <div className="card-body">
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(225px, 1fr))", gap: 10 }}>
              {matrix.map((m: any) => {
                const pol0 = m.policen?.[0];
                return (
                  <div
                    key={m.saeule}
                    onClick={() => m.abgedeckt && pol0?.id ? openAkteFenster("versicherungen", pol0.id) : openAkteFenster("versicherungen", "neu")}
                    style={{
                      border: `1px solid ${m.abgedeckt ? "#bbf7d0" : "#fde68a"}`,
                      background: m.abgedeckt ? "#f0fdf4" : "#fffbeb",
                      borderRadius: 8, padding: "10px 12px", cursor: "pointer",
                    }}
                  >
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
                      <strong style={{ fontSize: 12.8 }}>{m.saeule}</strong>
                      <Pill label={m.abgedeckt ? "Abgedeckt" : "Offen"} tone={m.abgedeckt ? "ok" : "warn"} />
                    </div>
                    <div className="muted" style={{ fontSize: 11.5, marginTop: 4 }}>
                      {m.abgedeckt ? `${pol0?.partner || pol0?.titel} (${pol0?.aktenNr}) ↗` : `${m.empfehlung} – + Police anlegen ↗`}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      )}

      <div className="card">
        <div className="card-head">
          <div className="toolbar" style={{ flex: 1 }}>
            <input className="input" style={{ maxWidth: 280 }} placeholder="Police, Versicherer, Schein-Nr. suchen …" value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
          <span className="muted" style={{ fontSize: 12 }}>Doppelklick öffnet Policen-Maske inkl. Versicherungs-eAkte im neuen Fenster</span>
        </div>
        <div className="table-wrap">
          <table className="tbl">
            <thead>
              <tr>
                <th>Akten-Nr.</th>
                <th>Police &amp; Versicherer</th>
                <th>Sparte</th>
                <th>Vers.-Schein-Nr.</th>
                <th className="num">Deckungssumme</th>
                <th className="num">SB</th>
                <th className="num">Beitrag</th>
                <th>Ablauf / Schäden</th>
                <th>Status</th>
                <th>Police &amp; eAkte</th>
              </tr>
            </thead>
            <tbody>
              {filtered.length === 0 && <tr><td colSpan={10} className="muted">Noch keine Versicherungspolicen angelegt.</td></tr>}
              {filtered.map((p: any) => (
                <tr key={p.id} className="clickable" onDoubleClick={() => openAkteFenster("versicherungen", p.id)}>
                  <td className="mono"><strong>{p.aktenNr}</strong></td>
                  <td>
                    <strong>{p.titel}</strong>
                    <div className="muted" style={{ fontSize: 11.5 }}>{p.partner || "–"}{p.personId ? ` · ${personen.find((x) => x.id === p.personId)?.name || ""}` : ""}</div>
                  </td>
                  <td><Pill label={p.zusatzdaten?.versicherungszweig || p.vertragsart || "Versicherung"} tone="info" /></td>
                  <td className="mono">{p.vertragsnummer || "–"}</td>
                  <td className="num">{p.zusatzdaten?.deckungssumme ? fmtEur(Number(p.zusatzdaten.deckungssumme)) : "–"}</td>
                  <td className="num">{fmtEur(Number(p.zusatzdaten?.selbstbeteiligung ?? 0))}</td>
                  <td className="num"><strong>{fmtEur(p.betrag)}</strong> <span className="muted" style={{ fontSize: 11 }}>/{(p.intervall || "mtl.").slice(0, 3)}</span></td>
                  <td className="num">{fmtDate(p.ende)}{p.schaedenAnzahl ? <div className="muted" style={{ fontSize: 11 }}>{p.schaedenAnzahl} Schadenfall</div> : null}</td>
                  <td><Pill label={p.status || "Aktiv"} /></td>
                  <td><OpenAkteBtn modul="versicherungen" recordId={p.id} label="📁 Police & eAkte ↗" /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

/* ==========================================================================
   4. SCHADENSFÄLLE & REGULIERUNGSAKTE
   ========================================================================== */
export function SchaedenView({
  vertraege, personId, toast,
}: {
  personen: Person[]; vertraege: Vertrag[]; rechnungen: Rechnung[]; personId: number; viewMode?: ViewMode;
  onNav?: (r: string) => void; toast: ToastFn;
}) {
  const [rows, setRows] = useState<any[]>([]);
  const [q, setQ] = useState("");

  const load = () => api.schaeden(personId).then(setRows).catch((e) => toast(e.message, "err"));
  useLiveReload(load, [personId]);

  const filtered = rows.filter((r) => !q || `${r.titel} ${r.schadensNr} ${r.versicherer} ${r.status}`.toLowerCase().includes(q.toLowerCase()));
  const sumGefordert = filtered.reduce((s, r) => s + Number(r.gefordert || 0), 0);
  const sumSb = filtered.reduce((s, r) => s + Number(r.selbstbeteiligung || 0), 0);
  const sumAusgezahlt = filtered.reduce((s, r) => s + Number(r.ausgezahlt || 0), 0);
  const sumOffen = Math.max(0, sumGefordert - sumSb - sumAusgezahlt);

  return (
    <div>
      <div className="page-head">
        <div>
          <h1 className="page-title">Schadensfälle &amp; Versicherungsregulierung</h1>
          <p className="page-sub">Schadenhergang, Policen-Zuordnung, Selbstbeteiligung, Regulierungsabrechnung &amp; Schaden-eAkte (Fotos, Gutachten, Regulierungsbescheid)</p>
        </div>
        <button className="btn btn-primary" onClick={() => openAkteFenster("schaeden", "neu")}>+ Schadensfall anlegen ↗</button>
      </div>

      <div className="kpi-grid">
        <Kpi label="Schadensfälle" value={String(filtered.length)} hint="Erfasste Schadenakten" />
        <Kpi label="Geltend gemacht" value={fmtEur(sumGefordert)} hint="Eingereichte Forderung" />
        <Kpi label="Selbstbeteiligung (SB)" value={fmtEur(sumSb)} hint="Vertraglicher Eigenanteil" />
        <Kpi label="Bereits ausgezahlt" value={fmtEur(sumAusgezahlt)} hint="Reguliert durch Versicherer" tone="ok" />
        <Kpi label="Offene Regulierung" value={fmtEur(sumOffen)} hint="Ausstehende Differenz" tone={sumOffen > 0 ? "warn" : "ok"} />
      </div>

      <div className="card">
        <div className="card-head">
          <input className="input" style={{ maxWidth: 300 }} placeholder="Schaden-Nr., Ereignis, Versicherer suchen …" value={q} onChange={(e) => setQ(e.target.value)} />
          <span className="muted" style={{ fontSize: 12 }}>Doppelklick öffnet Schadenmaske &amp; Schaden-eAkte im neuen Fenster</span>
        </div>
        <div className="table-wrap">
          <table className="tbl">
            <thead>
              <tr>
                <th>Schaden-Nr.</th>
                <th>Schadensdatum</th>
                <th>Schadenereignis &amp; Versicherer</th>
                <th>Zugeordnete Versicherungspolice</th>
                <th className="num">Gefordert</th>
                <th className="num">SB</th>
                <th className="num">Ausgezahlt</th>
                <th>Status</th>
                <th>Schadenakte</th>
              </tr>
            </thead>
            <tbody>
              {filtered.length === 0 && <tr><td colSpan={9} className="muted">Keine Schadensfälle erfasst.</td></tr>}
              {filtered.map((r) => (
                <tr key={r.id} className="clickable" onDoubleClick={() => openAkteFenster("schaeden", r.id)}>
                  <td className="mono"><strong>{r.schadensNr || `SCH-${r.id}`}</strong></td>
                  <td className="num">{fmtDate(r.schadensdatum)}</td>
                  <td>
                    <strong>{r.titel}</strong>
                    <div className="muted" style={{ fontSize: 11.5 }}>{r.versicherer || "–"}{r.aktenzeichen ? ` · Az. ${r.aktenzeichen}` : ""}</div>
                  </td>
                  <td><VertragBadge vertragId={r.vertragId} vertragTitel={r.vertragTitel} vertragAktenNr={r.vertragAktenNr} autoMatched={r.vertragAutoMatched} vertraege={vertraege} /></td>
                  <td className="num">{fmtEur(r.gefordert)}</td>
                  <td className="num">{fmtEur(r.selbstbeteiligung)}</td>
                  <td className="num"><strong>{fmtEur(r.ausgezahlt)}</strong></td>
                  <td><Pill label={r.status || "Gemeldet"} /></td>
                  <td><OpenAkteBtn modul="schaeden" recordId={r.id} label="📁 Schadenakte & Bearbeiten ↗" /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

/* ==========================================================================
   5. GESUNDHEITSAUSGABEN, REZEPTE & BELASTUNGSGRENZE (§ 62 SGB V)
   ========================================================================== */
export function GesundheitView({
  vertraege, personId, onNav, toast,
}: {
  personen: Person[]; vertraege: Vertrag[]; rechnungen: Rechnung[]; personId: number; viewMode?: ViewMode;
  onNav: (r: string) => void; toast: ToastFn;
}) {
  const [rows, setRows] = useState<any[]>([]);
  const [bruttoJahr, setBruttoJahr] = useState<number>(41400);
  const [chronisch, setChronisch] = useState<boolean>(false);

  const load = () => api.gesundheit(personId).then(setRows).catch((e) => toast(e.message, "err"));
  useLiveReload(load, [personId]);

  const getErst = (r: any) => Number(r.fachdaten?.erstattetKasse || 0) + Number(r.fachdaten?.erstattetZusatz || 0);
  const getEig = (r: any) => Math.max(0, Number(r.kosten || 0) - getErst(r)) + Number(r.zuzahlung || 0);

  const sumRechnung = rows.reduce((s, r) => s + Number(r.kosten || 0) + Number(r.zuzahlung || 0), 0);
  const sumErstattung = rows.reduce((s, r) => s + getErst(r), 0);
  const sumEigenanteil = rows.reduce((s, r) => s + getEig(r), 0);
  const sumZuzahlung = rows.reduce((s, r) => s + Number(r.zuzahlung || 0), 0);
  const grenze = Math.max(0, bruttoJahr * (chronisch ? 0.01 : 0.02));
  const ueberschuss = Math.max(0, sumZuzahlung - grenze);
  const pct = grenze > 0 ? Math.min(100, Math.round((sumZuzahlung / grenze) * 100)) : 0;

  return (
    <div>
      <div className="page-head">
        <div>
          <h1 className="page-title">Gesundheit, Arztrechnungen &amp; § 62 SGB V Belastungsgrenze</h1>
          <p className="page-sub">Krankenkassen-Erstattung, PKV/Beihilfe, Zuzahlungsbefreiung (§ 62 SGB V: 2 % regulär / 1 % chronisch) &amp; § 33 EStG Übergabe</p>
        </div>
        <div className="toolbar">
          <button
            className="btn"
            onClick={() => openInSchreiben({
              titel: "Antrag auf Zuzahlungsbefreiung (§ 62 SGB V)",
              betreff: "Antrag auf Befreiung von den gesetzlichen Zuzahlungen gem. § 62 SGB V / Erstattung überzahlter Zuzahlungen",
              text: `Sehr geehrte Damen und Herren,\n\nhiermit beantrage ich die Prüfung meiner persönlichen Belastungsgrenze nach § 62 SGB V (${chronisch ? "1 % bei schwerwiegender chronischer Erkrankung" : "2 % der jährlichen Bruttoeinnahmen"}).\n\nBisher geleistete gesetzliche Zuzahlungen: ${fmtEur(sumZuzahlung)}\nGesamte Krankheits-Eigenanteile: ${fmtEur(sumEigenanteil)}\nMaßgebliche Belastungsgrenze (vorläufig): ${fmtEur(grenze)}\n\nDie entsprechenden Originalquittungen liegen als Anlage bei.\n\nMit freundlichen Grüßen`,
            }, onNav)}
          >
            Befreiungsantrag (§ 62 SGB V) erstellen
          </button>
          <button className="btn btn-primary" onClick={() => openAkteFenster("gesundheit", "neu")}>+ Beleg / Rezept erfassen ↗</button>
        </div>
      </div>

      <div className="kpi-grid">
        <Kpi label="Gesamtaufwendungen" value={fmtEur(sumRechnung)} hint={`${rows.length} Belege / Rezepte`} />
        <Kpi label="Erstattet (Kasse / Zusatz)" value={fmtEur(sumErstattung)} hint="GKV, PKV, Beihilfe, Zusatzpolice" tone="ok" />
        <Kpi label="Eigenanteil (§ 33 EStG)" value={fmtEur(sumEigenanteil)} hint="Automatisch für Steuerakte bereit" />
        <Kpi label={`Belastungsgrenze (${chronisch ? "1 %" : "2 %"})`} value={fmtEur(grenze)} hint={ueberschuss > 0 ? `Befreiung erreicht (+${fmtEur(ueberschuss)})!` : `Zuzahlungen: ${fmtEur(sumZuzahlung)} (${pct} %)`} tone={ueberschuss > 0 ? "ok" : undefined} />
      </div>

      <div className="card">
        <div className="card-body" style={{ display: "flex", flexWrap: "wrap", gap: 16, alignItems: "center", justifyContent: "space-between" }}>
          <div className="toolbar">
            <label style={{ fontSize: 12, fontWeight: 700 }}>Maßgebliches Bruttoeinkommen (€/Jahr):</label>
            <input className="input num" style={{ width: 140 }} type="number" value={bruttoJahr} onChange={(e) => setBruttoJahr(Number(e.target.value))} />
            <label style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 12.5, cursor: "pointer" }}>
              <input type="checkbox" checked={chronisch} onChange={(e) => setChronisch(e.target.checked)} />
              Chronisch krank (1 %-Grenze gem. § 62 Abs. 1 S. 2 SGB V)
            </label>
          </div>
          <div style={{ flex: 1, minWidth: 240 }}>
            <div style={{ height: 10, background: "#e2e8f0", borderRadius: 999, overflow: "hidden" }}>
              <div style={{ width: `${pct}%`, height: "100%", background: ueberschuss > 0 ? "#166534" : "#0f766e" }} />
            </div>
          </div>
        </div>
      </div>

      <div className="card">
        <div className="card-head">
          <h2 className="card-title">Rezepte, Heil-/Hilfsmittel &amp; Arztrechnungen ({rows.length})</h2>
          <span className="muted" style={{ fontSize: 12 }}>Doppelklick öffnet Gesundheitsmaske &amp; Beleg-eAkte im neuen Fenster</span>
        </div>
        <div className="table-wrap">
          <table className="tbl">
            <thead>
              <tr>
                <th>Datum</th>
                <th>Arzt / Leistungserbringer</th>
                <th>Belegart</th>
                <th>Krankenkassen- / Zusatzpolice</th>
                <th className="num">Kosten / Zuz.</th>
                <th className="num">Erstattet</th>
                <th className="num">Eigenanteil</th>
                <th>Status</th>
                <th>Belegakte</th>
              </tr>
            </thead>
            <tbody>
              {rows.length === 0 && <tr><td colSpan={9} className="muted">Noch keine Gesundheitsbelege erfasst.</td></tr>}
              {rows.map((r) => (
                <tr key={r.id} className="clickable" onDoubleClick={() => openAkteFenster("gesundheit", r.id)}>
                  <td className="num">{fmtDate(r.datum)}</td>
                  <td><strong>{r.arzt || r.titel}</strong><div className="muted" style={{ fontSize: 11.5 }}>{r.titel}{r.icd ? ` · ICD ${r.icd}` : ""}</div></td>
                  <td><Pill label={r.art || "Arztrechnung"} /></td>
                  <td><VertragBadge vertragId={r.vertragId} vertragTitel={r.vertragTitel} vertragAktenNr={r.vertragAktenNr} autoMatched={r.vertragAutoMatched} vertraege={vertraege} /></td>
                  <td className="num">{fmtEur(Number(r.kosten || 0) + Number(r.zuzahlung || 0))}</td>
                  <td className="num">{fmtEur(getErst(r))}</td>
                  <td className="num"><strong>{fmtEur(getEig(r))}</strong></td>
                  <td><Pill label={r.fachdaten?.einreichungsStatus || "Erfasst"} /></td>
                  <td><OpenAkteBtn modul="gesundheit" recordId={r.id} label="📁 Belegakte & Bearbeiten ↗" /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

/* ==========================================================================
   6. ZÄHLERSTÄNDE & VERBRAUCHSKONTROLLE (STROM, GAS, WASSER, HEIZUNG)
   ========================================================================== */
export function ZaehlerView({
  vertraege, personId, toast,
}: {
  personen: Person[]; vertraege: Vertrag[]; personId: number; meta: Meta; viewMode?: ViewMode;
  onNav?: (r: string) => void; toast: ToastFn;
}) {
  const [rows, setRows] = useState<any[]>([]);
  const [mediumFilter, setMediumFilter] = useState("");

  const load = () => api.zaehler(personId).then(setRows).catch((e) => toast(e.message, "err"));
  useLiveReload(load, [personId]);

  const filtered = rows.filter((r) => !mediumFilter || r.medium === mediumFilter);

  return (
    <div>
      <div className="page-head">
        <div>
          <h1 className="page-title">Zählerstände &amp; Energieverbrauch</h1>
          <p className="page-sub">Zähler-Nr. &amp; Einbauort · Automatische Jahresverbrauchsprognose, Abschlagsprüfung gegen Versorgungsvertrag &amp; Zählerfoto-eAkte</p>
        </div>
        <button className="btn btn-primary" onClick={() => openAkteFenster("zaehler", "neu")}>+ Neuen Zähler anlegen ↗</button>
      </div>

      <div className="kpi-grid">
        <Kpi label="Erfasste Zähler" value={String(rows.length)} hint="Strom, Gas, Wasser & Wärme" />
        <Kpi label="Ablesungen gesamt" value={String(rows.reduce((s, r) => s + (r.ablesungen?.length || 0), 0))} hint="Dokumentierte Zählerstände" />
        <Kpi label="Laufende Abschläge" value={fmtEur(rows.reduce((s, r) => s + Number(r.abschlag || 0), 0))} hint="Summe / Monat" />
        <Kpi label="Empfohlener Abschlag" value={fmtEur(rows.reduce((s, r) => s + Number(r.auswertung?.empfohlenerAbschlag || r.abschlag || 0), 0))} hint="Auf Basis Realverbrauch" tone="ok" />
      </div>

      <div className="card">
        <div className="card-head">
          <select className="select" style={{ maxWidth: 220 }} value={mediumFilter} onChange={(e) => setMediumFilter(e.target.value)}>
            <option value="">Alle Medien (Strom/Gas/Wasser)</option>
            {Array.from(new Set(rows.map((r) => r.medium).filter(Boolean))).map((m) => <option key={m} value={m}>{m}</option>)}
          </select>
          <span className="muted" style={{ fontSize: 12 }}>Doppelklick öffnet Zählermaske, Ablesungshistorie &amp; Foto-eAkte im neuen Fenster</span>
        </div>
        <div className="table-wrap">
          <table className="tbl">
            <thead>
              <tr>
                <th>Zähler-Nr. &amp; Bezeichnung</th>
                <th>Medium</th>
                <th>Versorgungs- / Mietvertrag</th>
                <th>Letzte Ablesung</th>
                <th className="num">Letzter Stand</th>
                <th className="num">Jahresprognose</th>
                <th className="num">Abschlag (Ist / Soll)</th>
                <th>Zählerakte</th>
              </tr>
            </thead>
            <tbody>
              {filtered.length === 0 && <tr><td colSpan={8} className="muted">Noch keine Zähler erfasst.</td></tr>}
              {filtered.map((r) => {
                const abl = r.ablesungen || [];
                const last = abl.length ? abl[abl.length - 1] : null;
                return (
                  <tr key={r.id} className="clickable" onDoubleClick={() => openAkteFenster("zaehler", r.id)}>
                    <td><strong>{r.titel}</strong><div className="muted mono" style={{ fontSize: 11.5 }}>{r.zaehlernummer || "–"} · {r.raum || ""}</div></td>
                    <td><Pill label={r.medium || "Strom"} tone="info" /></td>
                    <td><VertragBadge vertragId={r.vertragId} vertragTitel={r.vertragTitel} vertragAktenNr={r.vertragAktenNr} autoMatched={r.vertragAutoMatched} vertraege={vertraege} /></td>
                    <td className="num">{last ? fmtDate(last.datum) : "–"}</td>
                    <td className="num"><strong>{last ? `${Number(last.stand).toLocaleString("de-DE")} ${r.einheit || "kWh"}` : "–"}</strong></td>
                    <td className="num">{r.auswertung?.jahresverbrauchPrognose ? `${Number(r.auswertung.jahresverbrauchPrognose).toLocaleString("de-DE")} ${r.einheit}` : "–"}</td>
                    <td className="num">{fmtEur(r.abschlag)} {r.auswertung?.empfohlenerAbschlag ? <span className="muted">/ {fmtEur(r.auswertung.empfohlenerAbschlag)}</span> : null}</td>
                    <td><OpenAkteBtn modul="zaehler" recordId={r.id} label="📁 Ableseakte & Bearbeiten ↗" /></td>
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

/* ==========================================================================
   7. NEBENKOSTEN- & HEIZKOSTENPRÜFUNG (§ 2 BetrKV / § 556 Abs. 3 BGB)
   ========================================================================== */
export function NebenkostenView({
  vertraege, personId, toast,
}: {
  personen: Person[]; vertraege: Vertrag[]; leistungen: any[]; personId: number; viewMode?: ViewMode;
  onNav?: (r: string) => void; toast: ToastFn;
}) {
  const [rows, setRows] = useState<any[]>([]);

  const load = () => api.nebenkosten(personId).then(setRows).catch((e) => toast(e.message, "err"));
  useLiveReload(load, [personId]);

  const sumGesamt = rows.reduce((s, r) => s + Number(r.gesamtkosten || 0), 0);
  const sumVoraus = rows.reduce((s, r) => s + Number(r.vorauszahlungen || 0), 0);
  const sumSaldo = rows.reduce((s, r) => s + Number(r.ergebnis || 0), 0);
  const sum35a = rows.reduce((s, r) => s + Number(r.pruefung?.paragraph35aSumme || 0), 0);

  return (
    <div>
      <div className="page-head">
        <div>
          <h1 className="page-title">Betriebs- &amp; Heizkostenabrechnungen (§ 2 BetrKV / § 556 BGB)</h1>
          <p className="page-sub">Ausschlussfrist-Prüfung (§ 556 Abs. 3 BGB), Umlageschlüssel, nicht umlagefähige Kosten, § 35a EStG Bescheinigung, KdU-Antrag (§ 22 SGB II) &amp; Prüf-eAkte</p>
        </div>
        <button className="btn btn-primary" onClick={() => openAkteFenster("nebenkosten", "neu")}>+ Betriebskostenabrechnung prüfen ↗</button>
      </div>

      <div className="kpi-grid">
        <Kpi label="Abrechnungsjahre" value={String(rows.length)} hint="Geprüfte Abrechnungen" />
        <Kpi label="Abgerechnete Gesamtkosten" value={fmtEur(sumGesamt)} hint="Mieteranteil gesamt" />
        <Kpi label="Gezahlte Vorauszahlungen" value={fmtEur(sumVoraus)} hint="Ist-Abschläge" />
        <Kpi label="Gesamtsaldo" value={fmtEur(sumSaldo)} hint={sumSaldo > 0 ? "Nachzahlungen (+)" : "Guthaben (–)"} tone={sumSaldo > 0 ? "warn" : "ok"} />
        <Kpi label="§ 35a EStG Anteil" value={fmtEur(sum35a)} hint={`Steuerabzug 20 % = ${fmtEur(sum35a * 0.2)}`} />
      </div>

      <div className="card">
        <div className="card-head">
          <h2 className="card-title">Betriebskosten-Prüfregister ({rows.length})</h2>
          <span className="muted" style={{ fontSize: 12 }}>Doppelklick öffnet § 2 BetrKV-Prüfmaske &amp; Abrechnungs-eAkte im neuen Fenster</span>
        </div>
        <div className="table-wrap">
          <table className="tbl">
            <thead>
              <tr>
                <th>Zeitraum</th>
                <th>Bezeichnung</th>
                <th>Zugeordneter Mietvertrag</th>
                <th>Zugang (§ 556 III)</th>
                <th className="num">Gesamtkosten</th>
                <th className="num">Vorauszahlungen</th>
                <th className="num">Ergebnis / Saldo</th>
                <th>Prüfstatus</th>
                <th>Prüfakte</th>
              </tr>
            </thead>
            <tbody>
              {rows.length === 0 && <tr><td colSpan={9} className="muted">Noch keine Betriebskostenabrechnungen hinterlegt.</td></tr>}
              {rows.map((r) => (
                <tr key={r.id} className="clickable" onDoubleClick={() => openAkteFenster("nebenkosten", r.id)}>
                  <td className="num"><strong>{fmtDate(r.zeitraumVon)}</strong> – {fmtDate(r.zeitraumBis)}</td>
                  <td>
                    <strong>{r.titel}</strong>
                    {!!r.pruefung?.warnungen?.length && <div style={{ color: "#991b1b", fontSize: 11.5, fontWeight: 600 }}>⚠ {r.pruefung.warnungen.length} Prüfwarnung(en)</div>}
                  </td>
                  <td><VertragBadge vertragId={r.vertragId} vertragTitel={r.vertragTitel} vertragAktenNr={r.vertragAktenNr} autoMatched={r.vertragAutoMatched} vertraege={vertraege} /></td>
                  <td className="num">{fmtDate(r.fachdaten?.zugangAm)} {r.pruefung?.verfristet && <Pill label="§ 556 III verfristet" tone="err" />}</td>
                  <td className="num">{fmtEur(r.gesamtkosten)}</td>
                  <td className="num">{fmtEur(r.vorauszahlungen)}</td>
                  <td className="num" style={{ fontWeight: 700, color: Number(r.ergebnis || 0) > 0 ? "#991b1b" : "#166534" }}>{fmtEur(r.ergebnis)}</td>
                  <td><Pill label={r.status || "In Prüfung"} /></td>
                  <td><OpenAkteBtn modul="nebenkosten" recordId={r.id} label="📁 Prüfakte & Bearbeiten ↗" /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

/* ==========================================================================
   8. UNIVERSELLES VOLLBREITEN-REGISTER (KREDITE, INVENTAR, BUDGETS, BG, ETC.)
   ========================================================================== */
export function GenericRegisterView({
  title, subtitle, endpoint, columns, vertraege, leistungen, steuerakten, personId, toast,
}: {
  title: string;
  subtitle: string;
  endpoint: string;
  columns: { key: string; label: string; fmt?: "eur" | "date" | "pill" }[];
  fields?: any[];
  linkType?: "vertrag" | "leistung" | "steuer";
  vertraege?: Vertrag[];
  leistungen?: any[];
  steuerakten?: any[];
  viewMode?: ViewMode;
  onNav?: (r: string) => void;
  personId: number;
  personen: Person[];
  toast: ToastFn;
}) {
  const [rows, setRows] = useState<any[]>([]);
  const [q, setQ] = useState("");

  const load = () => api.listGeneric(endpoint, personId).then(setRows).catch((e) => toast(e.message, "err"));
  useLiveReload(load, [endpoint, personId]);

  const filtered = rows.filter((r) => !q || JSON.stringify(r).toLowerCase().includes(q.toLowerCase()));

  const renderLink = (r: any) => {
    if (vertraege && r.vertragId) return <VertragBadge vertragId={r.vertragId} vertraege={vertraege} />;
    if (leistungen && r.leistungsakteId) {
      const l = leistungen.find((x: any) => x.id === Number(r.leistungsakteId));
      return <button type="button" className="btn-link" onClick={(e) => { e.stopPropagation(); openAkteFenster("leistungen", Number(r.leistungsakteId)); }}>{l ? `${l.aktenNr} · ${l.titel}` : `Fallakte #${r.leistungsakteId}`} ↗</button>;
    }
    if (steuerakten && r.steuerakteId) {
      const s = steuerakten.find((x: any) => x.id === Number(r.steuerakteId));
      return <button type="button" className="btn-link" onClick={(e) => { e.stopPropagation(); openAkteFenster("steuer", Number(r.steuerakteId)); }}>{s ? `${s.aktenNr} · VZ ${s.vz}` : `Steuerakte #${r.steuerakteId}`} ↗</button>;
    }
    return "–";
  };

  return (
    <div>
      <div className="page-head">
        <div>
          <h1 className="page-title">{title}</h1>
          <p className="page-sub">{subtitle}</p>
        </div>
        <button className="btn btn-primary" onClick={() => openAkteFenster(endpoint, "neu")}>+ Neu anlegen ↗</button>
      </div>

      <div className="card">
        <div className="card-head">
          <input className="input" style={{ maxWidth: 300 }} placeholder="Register durchsuchen …" value={q} onChange={(e) => setQ(e.target.value)} />
          <span className="muted" style={{ fontSize: 12 }}>Doppelklick öffnet Bearbeitungsfenster inkl. eAkte ({filtered.length} Einträge)</span>
        </div>
        <div className="table-wrap">
          <table className="tbl">
            <thead>
              <tr>
                <th>Bezeichnung</th>
                {(vertraege || leistungen || steuerakten) && <th>Verknüpfte Hauptakte</th>}
                {columns.map((c) => <th key={c.key} className={c.fmt === "eur" ? "num" : ""}>{c.label}</th>)}
                <th>Akte &amp; Bearbeiten</th>
              </tr>
            </thead>
            <tbody>
              {filtered.length === 0 && <tr><td colSpan={columns.length + 3} className="muted">Keine Einträge vorhanden.</td></tr>}
              {filtered.map((r) => (
                <tr key={r.id} className="clickable" onDoubleClick={() => openAkteFenster(endpoint, r.id)}>
                  <td><strong>{r.titel || r.name || `#${r.id}`}</strong>{r.notizen && <div className="muted" style={{ fontSize: 11.5 }}>{String(r.notizen).slice(0, 70)}</div>}</td>
                  {(vertraege || leistungen || steuerakten) && <td>{renderLink(r)}</td>}
                  {columns.map((c) => {
                    const v = r[c.key];
                    if (c.fmt === "eur") return <td key={c.key} className="num">{fmtEur(Number(v || 0))}</td>;
                    if (c.fmt === "date") return <td key={c.key} className="num">{fmtDate(v)}</td>;
                    if (c.fmt === "pill") return <td key={c.key}><Pill label={String(v || "–")} /></td>;
                    return <td key={c.key}>{v ?? "–"}</td>;
                  })}
                  <td><OpenAkteBtn modul={endpoint} recordId={r.id} label="📁 eAkte & Bearbeiten ↗" /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

/* ==========================================================================
   9. MICROSOFT 365 & AZURE HUB
   ========================================================================== */
export function M365HubView({ personId, toast }: { personId: number; toast: ToastFn }) {
  const [status, setStatus] = useState<any>(null);
  const [syncing, setSyncing] = useState(false);

  const load = () => api.m365Status(personId).then(setStatus).catch(() => {});
  useEffect(() => { load(); }, [personId]);

  return (
    <div>
      <div className="page-head">
        <div>
          <h1 className="page-title">Microsoft 365, SharePoint-DMS &amp; Azure Container Hub</h1>
          <p className="page-sub">Null-Zusatzkosten-Architektur (0,00 €) · SharePoint-Listen &amp; Dokumentbibliothek „Ablage“ als revisionssicherer eAkten-Speicher</p>
        </div>
        <button className="btn btn-primary" disabled={syncing} onClick={async () => {
          setSyncing(true);
          try {
            const res = await api.m365SyncFristen(personId);
            toast(`Fristen mit M365 synchronisiert (${res?.synced ?? res?.count ?? 0} Einträge)`, "ok");
            load();
          } catch (e: any) { toast(e.message, "err"); } finally { setSyncing(false); }
        }}>{syncing ? "Synchronisiert …" : "Fristen mit Outlook / To-Do abgleichen"}</button>
      </div>

      <div className="kpi-grid">
        <Kpi label="SharePoint-Backend" value={status?.sharepointConnected ? "Verbunden" : "Vorschau / Lokal"} hint="invoicedesk-portal" tone="ok" />
        <Kpi label="Aktive Fachlisten" value="33 Listen" hint="Inkl. Verträge, SGB, Steuer, DMS" />
        <Kpi label="eAkten-Speicher" value="Bibliothek Ablage" hint="Originaldateinamen + Paginierung" tone="ok" />
        <Kpi label="Betriebskosten" value="0,00 € / Monat" hint="M365 Business Premium + Scale-to-Zero" tone="ok" />
      </div>

      <div className="card">
        <div className="card-head"><h2 className="card-title">Architektur- &amp; Synchronisationsstatus (Variante 3 Hybrid)</h2></div>
        <div className="card-body" style={{ display: "grid", gap: 10, fontSize: 13 }}>
          <div><strong>1. Proxmox-VM lokal:</strong> Läuft komplett unverändert weiter (PostgreSQL Read-Only-Abzug per Synchronisationsskript).</div>
          <div><strong>2. SharePoint-Dokumentbibliothek „Ablage“:</strong> Hält alle elektronischen Akten (Vertragsakten, Rechnungsbelege, Personalakten, Schadenakten, Fallakten SGB &amp; Steuerakten) mit Registerblättern 01–06.</div>
          <div><strong>3. Azure Container App (idportal-web):</strong> Greift per Microsoft Graph API direkt auf Listen &amp; eAkten zu und skaliert bei Inaktivität automatisch auf 0 Replikate (0,00 €).</div>
        </div>
      </div>
    </div>
  );
}

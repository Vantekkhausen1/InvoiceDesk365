import React, { useEffect, useState } from "react";
import {
  api, Bescheid, Beteiligter, fmtDate, fmtEur, FristItem,
  Leistungsakte, Meta, openAkteFenster, openInSchreiben, Person,
  Rechtsbehelf, ViewMode, ZahlungItem,
} from "./api";
import { Kpi, OpenAkteBtn, Pill } from "./ui";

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
   1. FALLAKTEN-ÜBERSICHT (ORIENTIERT AN PROSOZ / COLIBRI / A2LL)
   ========================================================================== */
export function LeistungsaktenView({
  personen, personId, onNav, toast,
}: {
  meta: Meta; personen: Person[]; beteiligte: Beteiligter[]; personId: number; viewMode?: ViewMode;
  onNav: (r: string) => void; onChanged?: () => void; toast: ToastFn;
}) {
  const [rows, setRows] = useState<Leistungsakte[]>([]);
  const [rkFilter, setRkFilter] = useState("");
  const [q, setQ] = useState("");

  const load = () => api.leistungen(personId).then(setRows).catch((e) => toast(e.message, "err"));
  useLiveReload(load, [personId]);

  const filtered = rows.filter((a) => {
    if (rkFilter && a.rechtsgebiet !== rkFilter && a.leistungsart !== rkFilter) return false;
    if (q && !`${a.aktenNr} ${a.titel} ${a.behoerde} ${a.aktenzeichen} ${a.fachdaten?.bgNummer || ""}`.toLowerCase().includes(q.toLowerCase())) return false;
    return true;
  });

  const sumMonat = filtered.filter((a) => !/abgeschlossen|eingestellt|abgelehnt/i.test(a.status || "")).reduce((s, a) => s + Number(a.betragMonat || 0), 0);
  const untaetigCount = filtered.filter((a) => a.untaetigkeit?.faellig).length;
  const wbaWarnCount = filtered.filter((a) => {
    if (!a.bwzBis) return false;
    const diff = Math.round((new Date(a.bwzBis).getTime() - Date.now()) / 86400000);
    return diff >= -30 && diff <= 60;
  }).length;

  return (
    <div>
      <div className="page-head">
        <div>
          <h1 className="page-title">Sozial- &amp; Leistungsfallakten (PROSOZ / COLIBRI / A2LL)</h1>
          <p className="page-sub">Leistungsbezieher-Fachverfahren für SGB II, SGB XII, WoGG, BKGG, SGB III &amp; SGB V–XI · BG-Berechnung, KdU (§ 22), Einkommensbereinigung (§ 11b), WBA &amp; Fall-eAkte</p>
        </div>
        <div className="toolbar">
          <button className="btn" onClick={() => onNav("bescheide")}>Bescheid-Vergleich</button>
          <button className="btn" onClick={() => onNav("rechtsbehelfe")}>Rechtsbehelfe (§ 88 SGG)</button>
          <button className="btn btn-primary" onClick={() => openAkteFenster("leistungen", "neu")}>+ Neue Fallakte eröffnen ↗</button>
        </div>
      </div>

      <div className="kpi-grid">
        <Kpi label="Geführte Fallakten" value={String(filtered.length)} hint="Aktive & archivierte Leistungsfälle" />
        <Kpi label="Laufender Anspruch / Monat" value={fmtEur(sumMonat)} hint="Bewilligter Monatsanspruch" tone="ok" />
        <Kpi label="WBA-Vorlauf (≤ 60 Tage)" value={String(wbaWarnCount)} hint="Weiterbewilligungsantrag prüfen" tone={wbaWarnCount > 0 ? "warn" : "ok"} />
        <Kpi label="§ 88 SGG Untätigkeit" value={String(untaetigCount)} hint="Antrag > 6 Mon. ohne Bescheid" tone={untaetigCount > 0 ? "err" : "ok"} />
      </div>

      <div className="card">
        <div className="card-head">
          <div className="toolbar" style={{ flex: 1 }}>
            <input className="input" style={{ maxWidth: 290 }} placeholder="Akten-Nr., BG-Nummer, Träger, Az. suchen …" value={q} onChange={(e) => setQ(e.target.value)} />
            <select className="select" style={{ maxWidth: 230 }} value={rkFilter} onChange={(e) => setRkFilter(e.target.value)}>
              <option value="">Alle Rechtskreise (SGB / WoGG)</option>
              {Array.from(new Set(rows.map((r) => r.rechtsgebiet || r.leistungsart).filter(Boolean))).map((rk) => <option key={rk} value={rk}>{rk}</option>)}
            </select>
          </div>
          <span className="muted" style={{ fontSize: 12 }}>Doppelklick öffnet die vollständige PROSOZ/A2LL-Fallakte inkl. eAkte im neuen Fenster</span>
        </div>
        <div className="table-wrap">
          <table className="tbl">
            <thead>
              <tr>
                <th>Akten-Nr. / BG-Nr.</th>
                <th>Fallbezeichnung &amp; Leistungsträger</th>
                <th>Rechtskreis</th>
                <th>Bewilligungszeitraum (BWZ)</th>
                <th className="num">Zahlbetrag / Mtl.</th>
                <th>Verfahrensstand</th>
                <th>PROSOZ-Maske &amp; eAkte</th>
              </tr>
            </thead>
            <tbody>
              {filtered.length === 0 && <tr><td colSpan={7} className="muted">Keine Fallakten vorhanden.</td></tr>}
              {filtered.map((a) => {
                const restTage = a.bwzBis ? Math.round((new Date(a.bwzBis).getTime() - Date.now()) / 86400000) : null;
                return (
                  <tr key={a.id} className="clickable" onDoubleClick={() => openAkteFenster("leistungen", a.id)}>
                    <td className="mono">
                      <strong>{a.aktenNr}</strong>
                      <div className="muted" style={{ fontSize: 11 }}>{a.fachdaten?.bgNummer || a.aktenzeichen || "–"}</div>
                    </td>
                    <td>
                      <strong>{a.titel}</strong>
                      <div className="muted" style={{ fontSize: 11.5 }}>{a.behoerde || "–"}{a.personId ? ` · ${personen.find((p) => p.id === a.personId)?.name || ""}` : ""}</div>
                    </td>
                    <td><Pill label={a.rechtsgebiet || a.leistungsart || "SGB II"} tone="info" /></td>
                    <td className="num">
                      {fmtDate(a.bwzVon)} – {fmtDate(a.bwzBis)}
                      {restTage !== null && restTage <= 60 && restTage >= -30 && (
                        <div><Pill label={`WBA in ${restTage} T.`} tone={restTage <= 21 ? "err" : "warn"} /></div>
                      )}
                    </td>
                    <td className="num"><strong>{fmtEur(a.betragMonat)}</strong></td>
                    <td><Pill label={a.status || "Laufend"} /></td>
                    <td><OpenAkteBtn modul="leistungen" recordId={a.id} label="📁 Fallakte & PROSOZ-Maske ↗" /></td>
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
   2. BESCHEIDE & SOLL-IST-BESCHEIDPRÜFUNG
   ========================================================================== */
export function BescheideView({ personId, toast }: { personId: number; meta: Meta; personen: Person[]; toast: ToastFn }) {
  const [rows, setRows] = useState<Bescheid[]>([]);
  const [cmpA, setCmpA] = useState<number>(0);
  const [cmpB, setCmpB] = useState<number>(0);
  const [cmpRes, setCmpRes] = useState<any>(null);

  const load = () => api.bescheide(personId).then(setRows).catch((e) => toast(e.message, "err"));
  useLiveReload(load, [personId]);

  useEffect(() => {
    if (cmpA && cmpB && cmpA !== cmpB) {
      api.vergleichBescheide(cmpA, cmpB).then(setCmpRes).catch(() => setCmpRes(null));
    } else {
      setCmpRes(null);
    }
  }, [cmpA, cmpB]);

  return (
    <div>
      <div className="page-head">
        <div>
          <h1 className="page-title">Bescheidregister &amp; Soll-Ist-Prüfung</h1>
          <p className="page-sub">Bekanntgabedatum (§ 37 SGB X Drei-Tages-Fiktion), Rechtsbehelfsfrist, Monatsdifferenz-Vergleich &amp; Bescheid-eAkte</p>
        </div>
        <button className="btn btn-primary" onClick={() => openAkteFenster("bescheide", "neu")}>+ Bescheid erfassen ↗</button>
      </div>

      {rows.length >= 1 && (
        <div className="card">
          <div className="card-head"><h2 className="card-title">Bescheid-Differenzvergleich (Altbescheid vs. Änderungs-/Neubescheid)</h2></div>
          <div className="card-body">
            <div className="toolbar" style={{ marginBottom: cmpRes ? 12 : 0 }}>
              <select className="select" style={{ maxWidth: 340 }} value={cmpA} onChange={(e) => setCmpA(Number(e.target.value))}>
                <option value={0}>– Altbescheid wählen –</option>
                {rows.map((r) => <option key={r.id} value={r.id}>{fmtDate(r.bescheiddatum)} · {r.titel} ({fmtEur(r.betragMonat)}/M.)</option>)}
              </select>
              <span>gegen</span>
              <select className="select" style={{ maxWidth: 340 }} value={cmpB} onChange={(e) => setCmpB(Number(e.target.value))}>
                <option value={0}>– Änderungs-/Neubescheid wählen –</option>
                {rows.map((r) => <option key={r.id} value={r.id}>{fmtDate(r.bescheiddatum)} · {r.titel} ({fmtEur(r.betragMonat)}/M.)</option>)}
              </select>
            </div>
            {cmpRes && (
              <div className="banner banner-info">
                <strong>Gesamtdifferenz über BWZ:</strong> Alt {fmtEur(cmpRes.summeAlt)} → Neu {fmtEur(cmpRes.summeNeu)} (Differenz: <strong>{fmtEur(cmpRes.differenzGesamt)}</strong>)
              </div>
            )}
          </div>
        </div>
      )}

      <div className="card">
        <div className="table-wrap">
          <table className="tbl">
            <thead>
              <tr>
                <th>Bescheiddatum</th>
                <th>Zugang (§ 37 SGB X)</th>
                <th>Bescheid &amp; BWZ</th>
                <th>Bescheidart</th>
                <th className="num">Betrag / Monat</th>
                <th>Rechtsbehelfsfrist</th>
                <th>Status</th>
                <th>Bescheid &amp; eAkte</th>
              </tr>
            </thead>
            <tbody>
              {rows.length === 0 && <tr><td colSpan={8} className="muted">Keine Bescheide erfasst.</td></tr>}
              {rows.map((b) => (
                <tr key={b.id} className="clickable" onDoubleClick={() => openAkteFenster("bescheide", b.id)}>
                  <td className="num">{fmtDate(b.bescheiddatum)}</td>
                  <td className="num">{fmtDate(b.zugangAm)}</td>
                  <td>
                    <strong>{b.titel}</strong>
                    <div className="muted" style={{ fontSize: 11.5 }}>BWZ: {fmtDate(b.bwzVon)} – {fmtDate(b.bwzBis)}</div>
                  </td>
                  <td><Pill label={b.bescheidart || "Bewilligungsbescheid"} /> {b.vorlaeufig && <Pill label="§ 41a vorl." tone="warn" />}</td>
                  <td className="num"><strong>{fmtEur(b.betragMonat)}</strong></td>
                  <td className="num">{fmtDate(b.rechtsbehelfsfristAm)}</td>
                  <td><Pill label={b.status || "In Prüfung"} /></td>
                  <td style={{ whiteSpace: "nowrap" }}>
                    <OpenAkteBtn modul="bescheide" recordId={b.id} label="📁 Bescheid & eAkte ↗" />{" "}
                    <button className="btn btn-sm" onClick={(e) => {
                      e.stopPropagation();
                      openInSchreiben({
                        titel: `Widerspruch gegen Bescheid vom ${fmtDate(b.bescheiddatum)}`,
                        betreff: `Widerspruch gegen Ihren Bescheid vom ${fmtDate(b.bescheiddatum)}`,
                        text: `Sehr geehrte Damen und Herren,\n\ngegen Ihren Bescheid vom ${fmtDate(b.bescheiddatum)} (mir zugegangen am ${fmtDate(b.zugangAm || b.bescheiddatum)}) lege ich hiermit fristwahrend\n\n    W I D E R S P R U C H\n\nein. Gleichzeitig beantrage ich Akteneinsicht nach § 25 SGB X einschließlich der vollständigen Berechnungsbögen.\n\nMit freundlichen Grüßen`,
                        leistungsakteId: b.leistungsakteId,
                      });
                    }}>Widerspruch</button>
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

/* ==========================================================================
   3. RECHTSBEHELFE & § 88 SGG UNTÄTIGKEITSÜBERWACHUNG
   ========================================================================== */
export function RechtsbehelfeView({ personId, toast }: { meta: Meta; personId: number; toast: ToastFn }) {
  const [rows, setRows] = useState<Rechtsbehelf[]>([]);
  const load = () => api.rechtsbehelfe(personId).then(setRows).catch((e) => toast(e.message, "err"));
  useLiveReload(load, [personId]);

  return (
    <div>
      <div className="page-head">
        <div>
          <h1 className="page-title">Rechtsbehelfe, Klagen &amp; § 88 SGG Untätigkeitskontrolle</h1>
          <p className="page-sub">Widerspruch (§ 84 SGG), Überprüfungsantrag (§ 44 SGB X), Einstweiliger Rechtsschutz (§ 86b SGG) &amp; Untätigkeitsklage (§ 88 SGG: 3 / 6 Monate)</p>
        </div>
        <button className="btn btn-primary" onClick={() => openAkteFenster("rechtsbehelfe", "neu")}>+ Rechtsbehelf anlegen ↗</button>
      </div>

      <div className="card">
        <div className="table-wrap">
          <table className="tbl">
            <thead>
              <tr>
                <th>RB-Nr. / Datum</th>
                <th>Verfahrensart</th>
                <th>Gegenstand &amp; Aktenzeichen</th>
                <th>Versandart</th>
                <th>Stichtag § 88 SGG</th>
                <th>Stand</th>
                <th>Verfahrensakte</th>
              </tr>
            </thead>
            <tbody>
              {rows.length === 0 && <tr><td colSpan={7} className="muted">Keine Rechtsbehelfe anhängig.</td></tr>}
              {rows.map((r) => (
                <tr key={r.id} className="clickable" onDoubleClick={() => openAkteFenster("rechtsbehelfe", r.id)}>
                  <td className="num"><strong>{r.rbNr}</strong><div className="muted" style={{ fontSize: 11 }}>{fmtDate(r.eingereichtAm)}</div></td>
                  <td><Pill label={r.art || "Widerspruch"} tone="info" /></td>
                  <td><strong>{r.titel}</strong><div className="muted" style={{ fontSize: 11.5 }}>Az. {r.aktenzeichen || "–"}</div></td>
                  <td>{r.versandart || "–"}</td>
                  <td className="num">
                    {fmtDate(r.untaetigkeit?.stichtag || r.fristEnde)}{" "}
                    {r.untaetigkeit?.faellig && <Pill label="§ 88 SGG fällig!" tone="err" />}
                  </td>
                  <td><Pill label={r.status || "Anhängig"} /></td>
                  <td><OpenAkteBtn modul="rechtsbehelfe" recordId={r.id} label="📁 Verfahrensakte & Bearbeiten ↗" /></td>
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
   4. FRISTENKONTROLLE & GESETZLICHER FRISTENRECHNER (§ 26 SGB X / BGB)
   ========================================================================== */
export function FristenView({ meta, personId, toast }: { meta: Meta; personId: number; toast: ToastFn }) {
  const [rows, setRows] = useState<FristItem[]>([]);
  const [datum, setDatum] = useState(meta.today);
  const [postlauf, setPostlauf] = useState(true);

  const load = () => api.fristen(personId).then(setRows).catch((e) => toast(e.message, "err"));
  useLiveReload(load, [personId]);

  const calcFrist = () => {
    if (!datum) return "–";
    const d = new Date(`${datum}T12:00:00`);
    if (postlauf) d.setDate(d.getDate() + 3);
    d.setMonth(d.getMonth() + 1);
    if (d.getDay() === 6) d.setDate(d.getDate() + 2);
    if (d.getDay() === 0) d.setDate(d.getDate() + 1);
    return fmtDate(d.toISOString().slice(0, 10));
  };

  return (
    <div>
      <div className="page-head">
        <div>
          <h1 className="page-title">Fristenbuch &amp; Gesetzlicher Fristenrechner</h1>
          <p className="page-sub">Zentrale Fristenüberwachung über Verträge, Rechnungen, SGB-Rechtsbehelfe &amp; Steuerbescheide inkl. Wochenend-Verschiebung (§ 193 BGB)</p>
        </div>
        <button className="btn btn-primary" onClick={() => openAkteFenster("fristen", "neu")}>+ Frist eintragen ↗</button>
      </div>

      <div className="card">
        <div className="card-body toolbar">
          <strong>Fristenrechner (§ 37 SGB X / § 122 AO):</strong>
          <span className="muted">Bescheiddatum:</span>
          <input type="date" className="input" style={{ width: 165 }} value={datum} onChange={(e) => setDatum(e.target.value)} />
          <label style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 12.5 }}>
            <input type="checkbox" checked={postlauf} onChange={(e) => setPostlauf(e.target.checked)} />
            +3 Tage Bekanntgabefiktion (Postlauf)
          </label>
          <span>→ Reguläres Fristende (1 Monat): <strong className="mono">{calcFrist()}</strong></span>
        </div>
      </div>

      <div className="card">
        <div className="table-wrap">
          <table className="tbl">
            <thead>
              <tr>
                <th>Fällig am</th>
                <th>Restlaufzeit</th>
                <th>Bereich</th>
                <th>Frist / Maßnahme</th>
                <th>Priorität</th>
                <th>Status</th>
                <th>Frist &amp; eAkte</th>
              </tr>
            </thead>
            <tbody>
              {rows.length === 0 && <tr><td colSpan={7} className="muted">Keine offenen Fristen eingetragen.</td></tr>}
              {rows.map((f) => (
                <tr key={f.id} className="clickable" onDoubleClick={() => typeof f.id === "number" && f.id > 0 ? openAkteFenster("fristen", f.id) : undefined}>
                  <td className="num"><strong>{fmtDate(f.faelligAm)}</strong></td>
                  <td className="num">{f.tageBis !== null && f.tageBis !== undefined ? <Pill label={`${f.tageBis} Tage`} tone={f.tageBis <= 7 ? "err" : f.tageBis <= 21 ? "warn" : "ok"} /> : "–"}</td>
                  <td><Pill label={f.modul || "Allgemein"} /></td>
                  <td><strong>{f.titel}</strong>{f.notizen && <div className="muted" style={{ fontSize: 11.5 }}>{f.notizen}</div>}</td>
                  <td><Pill label={f.prioritaet || "Normal"} /></td>
                  <td><Pill label={f.status || "Offen"} /></td>
                  <td>
                    {typeof f.id === "number" && f.id > 0 ? <OpenAkteBtn modul="fristen" recordId={f.id} label="📁 Fristakte & Bearbeiten ↗" /> : <span className="muted" style={{ fontSize: 11.5 }}>Auto-Frist ({f.modul})</span>}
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

/* ==========================================================================
   5. ERSTATTUNGSFORDERUNGEN, DARLEHEN & AUFRECHNUNG (§§ 42a, 43 SGB II)
   ========================================================================== */
export function ForderungenView({ personId, toast }: { personId: number; meta: Meta; personen: Person[]; toast: ToastFn }) {
  const [rows, setRows] = useState<ZahlungItem[]>([]);
  const load = () => api.forderungen(personId).then(setRows).catch((e) => toast(e.message, "err"));
  useLiveReload(load, [personId]);

  return (
    <div>
      <div className="page-head">
        <div>
          <h1 className="page-title">Zahlungen, Erstattungsforderungen &amp; Aufrechnungen</h1>
          <p className="page-sub">Prüfung von § 50 SGB X Erstattungsbescheiden, Aufrechnungshöhe (10 % / 30 % Regelbedarf gem. § 43 SGB II) &amp; 1-Klick-Übergabe an InvoiceDesk</p>
        </div>
        <button className="btn btn-primary" onClick={() => openAkteFenster("forderungen", "neu")}>+ Zahlung / Forderung erfassen ↗</button>
      </div>

      <div className="card">
        <div className="table-wrap">
          <table className="tbl">
            <thead>
              <tr>
                <th>Fällig / Wertstellung</th>
                <th>Art</th>
                <th>Bezeichnung &amp; Empfänger / Behörde</th>
                <th className="num">Betrag</th>
                <th>Status</th>
                <th>Forderungsakte &amp; Aktion</th>
              </tr>
            </thead>
            <tbody>
              {rows.length === 0 && <tr><td colSpan={6} className="muted">Keine Zahlungen oder Erstattungsforderungen erfasst.</td></tr>}
              {rows.map((f) => (
                <tr key={f.id} className="clickable" onDoubleClick={() => openAkteFenster("forderungen", f.id)}>
                  <td className="num">{fmtDate(f.faelligAm || f.bezahltAm)}</td>
                  <td><Pill label={f.art || "Auszahlung"} /></td>
                  <td><strong>{f.titel}</strong><div className="muted" style={{ fontSize: 11.5 }}>{f.empfaenger || "–"} {f.aktenzeichen ? `· Az. ${f.aktenzeichen}` : ""}</div></td>
                  <td className="num"><strong>{fmtEur(f.betrag)}</strong></td>
                  <td><Pill label={f.status || "Offen"} /></td>
                  <td style={{ whiteSpace: "nowrap" }}>
                    <OpenAkteBtn modul="forderungen" recordId={f.id} label="📁 Forderungsakte ↗" />{" "}
                    {!f.uebergebenRechnungId && /forderung|rückforderung|erstattung/i.test(f.art || "") && (
                      <button className="btn btn-sm" onClick={async (e) => {
                        e.stopPropagation();
                        try {
                          await api.uebergebenForderung(f.id);
                          toast("An InvoiceDesk-Rechnungsbuch übergeben", "ok");
                          load();
                        } catch (err: any) { toast(err.message, "err"); }
                      }}>→ Rechnungsbuch</button>
                    )}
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

/* ==========================================================================
   6. BETEILIGTE, BEHÖRDEN, ARBEITGEBER, VERMIETER & VERSICHERER
   ========================================================================== */
export function BeteiligteView({ onChanged, toast }: { onChanged?: () => void; toast: ToastFn }) {
  const [rows, setRows] = useState<Beteiligter[]>([]);
  const [q, setQ] = useState("");

  const load = () => api.beteiligte().then((r) => { setRows(r); if (onChanged) onChanged(); }).catch((e) => toast(e.message, "err"));
  useLiveReload(load, []);

  const filtered = rows.filter((b) => !q || `${b.name} ${b.art} ${b.kundennummer} ${b.aktenzeichen} ${b.email}`.toLowerCase().includes(q.toLowerCase()));

  return (
    <div>
      <div className="page-head">
        <div>
          <h1 className="page-title">Beteiligten-, Behörden- &amp; Gläubigerverzeichnis</h1>
          <p className="page-sub">Zentrale Stammdaten (Anschrift, Fax für Sendebericht, Kunden-/Versicherungsnummer, Aktenzeichen &amp; IBAN) mit Kontakt-eAkte</p>
        </div>
        <button className="btn btn-primary" onClick={() => openAkteFenster("beteiligte", "neu")}>+ Kontakt / Behörde anlegen ↗</button>
      </div>

      <div className="card">
        <div className="card-head">
          <input className="input" style={{ maxWidth: 300 }} placeholder="Name, Kundennummer, Az., E-Mail suchen …" value={q} onChange={(e) => setQ(e.target.value)} />
          <span className="muted" style={{ fontSize: 12 }}>Doppelklick öffnet Kontaktstamm &amp; Korrespondenz-eAkte im neuen Fenster</span>
        </div>
        <div className="table-wrap">
          <table className="tbl">
            <thead>
              <tr>
                <th>Name / Institution</th>
                <th>Rolle / Typ</th>
                <th>Kunden- / Vers.-Nr.</th>
                <th>Aktenzeichen</th>
                <th>E-Mail / Fax</th>
                <th>IBAN</th>
                <th>Stammakte</th>
              </tr>
            </thead>
            <tbody>
              {filtered.length === 0 && <tr><td colSpan={7} className="muted">Keine Beteiligten gefunden.</td></tr>}
              {filtered.map((b) => (
                <tr key={b.id} className="clickable" onDoubleClick={() => openAkteFenster("beteiligte", b.id)}>
                  <td><strong>{b.name}</strong><div className="muted" style={{ fontSize: 11.5 }}>{b.anschrift || "–"}</div></td>
                  <td><Pill label={b.art || b.kategorie || "Kontakt"} /></td>
                  <td className="mono">{b.kundennummer || "–"}</td>
                  <td className="mono">{b.aktenzeichen || "–"}</td>
                  <td style={{ fontSize: 12 }}>{b.email || "–"}{b.fax ? <div className="muted">Fax: {b.fax}</div> : null}</td>
                  <td className="mono">{b.ibanMaskiert || "–"}</td>
                  <td><OpenAkteBtn modul="beteiligte" recordId={b.id} label="📁 Stammakte & Bearbeiten ↗" /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

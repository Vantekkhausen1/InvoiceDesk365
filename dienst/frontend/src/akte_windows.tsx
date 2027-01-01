import React, { useEffect, useState } from "react";
import {
  AktenTyp, api, Beteiligter, fmtDate, fmtEur, Leistungsakte,
  Meta, notifyDataChanged, openAkteFenster, openInSchreiben,
  Person, Rechnung, Steuerakte, Vertrag,
} from "./api";
import { EAkteSplitPanel } from "./eakte";
import { AkteWindowShell, FCell, FormSection, KeyValGrid, Kpi, Pill, SubTabs, UnitInput } from "./ui";

type ToastFn = (text: string, kind?: "ok" | "err" | "info") => void;

export interface AkteWindowProps {
  standalone: boolean;
  modul: string;
  recordId: number | "neu";
  presetTypId?: string;
  meta: Meta;
  personen: Person[];
  beteiligte: Beteiligter[];
  vertraege: Vertrag[];
  rechnungen: Rechnung[];
  leistungen: Leistungsakte[];
  steuerakten: Steuerakte[];
  defaultPersonId: number;
  onClose: () => void;
  onSaved: () => void;
  onNavMain?: (route: string) => void;
  toast: ToastFn;
}

async function flushStagedEAkte(modul: string, newId: number, files: File[]) {
  if (files.length > 0 && newId > 0) {
    await api.eakteUpload(modul, newId, files, { dokumentart: "Originalbeleg", datum: new Date().toISOString().slice(0, 10) });
  }
}

/* ==========================================================================
   1. VERTRAGSAKTE & VERSICHERUNGSPOLICE – 360°-FENSTER + eAKTE
   ========================================================================== */
function VertragAkteWindow(props: AkteWindowProps) {
  const { standalone, modul, recordId, meta, personen, beteiligte, defaultPersonId, onClose, onSaved, onNavMain, toast } = props;
  const isIns = modul === "versicherungen";
  const [tab, setTab] = useState<"stamm" | "fach" | "analyse">("stamm");
  const [saving, setSaving] = useState(false);
  const [staged, setStaged] = useState<File[]>([]);
  const [fa, setFa] = useState<any>(null);
  const [ntArt, setNtArt] = useState("Beitrags- / Mietanpassung");
  const [ntBetrag, setNtBetrag] = useState("");
  const [ntText, setNtText] = useState("");

  const [form, setForm] = useState<any>({
    titel: "", typId: isIns ? "Versicherung" : (props.presetTypId || "Mietvertrag"),
    kategorie: isIns ? "Versicherungen" : "Wohnen", vertragsart: "", partner: "",
    beteiligterId: 0, vertragsnummer: "", kundennummer: "", status: "Aktiv",
    beginn: "", ende: "", kuendigungsfristMonate: 3, autoVerlaengerung: false,
    betrag: 0, intervall: "monatlich", zahlungsart: "SEPA-Lastschrift", naechsteRechnungAm: "",
    personId: defaultPersonId || personen[0]?.id || 0, notizen: "", zusatzdaten: {},
  });

  useEffect(() => {
    if (recordId === "neu") return;
    const hit = props.vertraege.find((v) => v.id === Number(recordId));
    const apply = (v: any) => {
      if (!v) return;
      setForm({
        ...v,
        zusatzdaten: { ...(v.zusatzdaten || {}) },
      });
    };
    if (hit) apply(hit);
    else api.vertraege(0).then((all) => apply(all.find((x) => x.id === Number(recordId))));
    api.vertragFachanalyse(Number(recordId)).then(setFa).catch(() => {});
  }, [recordId]);

  const aktTyp: AktenTyp | undefined = meta.aktentypen.find((t) => t.id === form.typId) || meta.aktentypen[0];
  const setZ = (k: string, val: any) => setForm((f: any) => ({ ...f, zusatzdaten: { ...(f.zusatzdaten || {}), [k]: val } }));

  const save = async (closeAfter: boolean) => {
    if (!form.titel?.trim()) { toast("Bitte eine Vertragsbezeichnung eingeben.", "err"); return; }
    setSaving(true);
    try {
      let id = recordId === "neu" ? 0 : Number(recordId);
      if (recordId === "neu") {
        const res = await api.createVertrag(form);
        id = res.id;
        await flushStagedEAkte("vertraege", id, staged);
      } else {
        await api.updateVertrag(id, form);
      }
      notifyDataChanged("vertraege");
      onSaved();
      toast("Vertragsakte gespeichert", "ok");
      if (closeAfter) onClose();
      else if (id) api.vertragFachanalyse(id).then(setFa).catch(() => {});
    } catch (e: any) {
      toast(e.message, "err");
    } finally {
      setSaving(false);
    }
  };

  const analyse = fa?.analyse;
  const verkn = fa?.verknuepft || {};

  return (
    <AkteWindowShell
      standalone={standalone}
      modul={modul}
      recordId={recordId}
      badge={recordId === "neu" ? "NEUE VERTRAGSAKTE" : (form.aktenNr || `V-${recordId}`)}
      title={form.titel || "Neue Vertrags- / Policenakte anlegen"}
      statusPill={<Pill label={form.status} />}
      facts={[
        { label: "Vertragstyp", value: aktTyp?.label || form.typId },
        { label: "Vertragspartner", value: form.partner || "–" },
        { label: "Zahlbetrag", value: `${fmtEur(form.betrag)} (${form.intervall})` },
        { label: "Jahresbelastung", value: fmtEur(analyse?.kostenJahr ?? (Number(form.betrag || 0) * 12)) },
        { label: "Nächste Kündigung", value: analyse?.kuendigung?.spaetestensKuendigenAm ? fmtDate(analyse.kuendigung.spaetestensKuendigenAm) : (analyse?.kuendigung?.hinweis || "Jederzeit prüfbar") },
      ]}
      eaktePane={<EAkteSplitPanel modul={isIns ? "versicherungen" : "vertraege"} recordId={recordId} stagedFiles={staged} onStageFiles={setStaged} toast={toast} />}
      saving={saving}
      onSave={() => save(false)}
      onSaveAndClose={() => save(true)}
      onDelete={recordId === "neu" ? undefined : async () => {
        await api.deleteVertrag(Number(recordId));
        notifyDataChanged("vertraege"); onSaved(); onClose();
      }}
      onClose={onClose}
      extraFooter={recordId !== "neu" && (
        <>
          <button type="button" className="btn btn-sm" onClick={async () => {
            const r = await api.createVertragsRechnung(Number(recordId));
            notifyDataChanged("rechnungen");
            toast(`Periodenrechnung ${r.rechnungsNr || ""} erzeugt`, "ok");
          }}>+ Periodenrechnung erzeugen</button>
          <button type="button" className="btn btn-sm" onClick={() => {
            openInSchreiben({
              empfaengerName: form.partner,
              aktenzeichen: form.vertragsnummer || form.kundennummer,
              betreff: `Ordentliche Kündigung des Vertrages ${form.vertragsnummer || form.aktenNr || form.titel}`,
              text: `Sehr geehrte Damen und Herren,\n\nhiermit kündige ich den oben genannten Vertrag (${form.titel}, Vertragsnummer: ${form.vertragsnummer || "siehe Betreff"}) ordentlich und fristgerecht zum nächstmöglichen Zeitpunkt, hilfsweise zum Ablauf der regulären Vertragslaufzeit.\n\nEin erteiltes SEPA-Lastschriftmandat widerrufe ich mit Wirkung zum Vertragsende. Bitte bestätigen Sie mir den Eingang dieser Kündigung sowie das genaue Beendigungsdatum schriftlich.\n\nMit freundlichen Grüßen`,
              vertragId: Number(recordId),
            }, onNavMain);
            if (standalone) toast("Kündigungsentwurf für Schriftverkehr bereitgestellt", "ok");
            else onClose();
          }}>Kündigungsschreiben erstellen</button>
        </>
      )}
    >
      <SubTabs
        active={tab}
        onChange={(id) => setTab(id as any)}
        tabs={[
          { id: "stamm", label: "1. Stammdaten & Konditionen" },
          { id: "fach", label: `2. Fachfelder: ${aktTyp?.label || form.typId}`, badge: aktTyp?.fields?.length || 0 },
          ...(recordId !== "neu" ? [{ id: "analyse", label: "3. Fachrechner, Historie & Verknüpfungen" }] : []),
        ]}
      />

      {tab === "stamm" && (
        <>
          <FormSection title="Vertragsklassifikation & Zuordnung" subtitle="Der gewählte Vertragstyp schaltet automatisch die passenden Spezialfelder & Prüfregeln frei">
            <FCell label="Vertragstyp / Aktenart" span={5}>
              <select className="select" value={form.typId} onChange={(e) => {
                const nt = meta.aktentypen.find((t) => t.id === e.target.value);
                setForm({ ...form, typId: e.target.value, kategorie: nt?.kategorie || form.kategorie, vertragsart: nt?.label || form.vertragsart });
              }}>
                {meta.aktentypen.map((t) => <option key={t.id} value={t.id}>{t.label} ({t.kategorie})</option>)}
              </select>
            </FCell>
            <FCell label="Kategorie" span={3}>
              <input className="input" value={form.kategorie || ""} onChange={(e) => setForm({ ...form, kategorie: e.target.value })} />
            </FCell>
            <FCell label="Status" span={4}>
              <select className="select" value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value })}>
                {(aktTyp?.basisStatus?.length ? aktTyp.basisStatus : ["Aktiv", "Gekündigt", "Beendet", "Ruhend", "In Prüfung"]).map((s) => <option key={s} value={s}>{s}</option>)}
              </select>
            </FCell>

            <FCell label="Akten- / Vertragsbezeichnung *" span={8}>
              <input className="input" value={form.titel} onChange={(e) => setForm({ ...form, titel: e.target.value })} placeholder="z. B. Wohnraummietvertrag Hauptstr. 12 / Privathaftpflicht Komfort" />
            </FCell>
            <FCell label="Zugeordnete Person / Haushalt" span={4}>
              <select className="select" value={form.personId || 0} onChange={(e) => setForm({ ...form, personId: Number(e.target.value) })}>
                <option value={0}>Gesamter Haushalt</option>
                {personen.map((p) => <option key={p.id} value={p.id}>{p.name} ({p.rolle})</option>)}
              </select>
            </FCell>

            <FCell label="Vertragspartner / Gesellschaft / Behörde" span={6}>
              <input className="input" list="beteiligte-dl" value={form.partner || ""} onChange={(e) => {
                const match = beteiligte.find((b) => b.name.toLowerCase() === e.target.value.toLowerCase());
                setForm({ ...form, partner: e.target.value, beteiligterId: match?.id || form.beteiligterId, kundennummer: form.kundennummer || match?.kundennummer || "" });
              }} placeholder="Name des Anbieters, Vermieters, Arbeitgebers oder Versicherers" />
              <datalist id="beteiligte-dl">{beteiligte.map((b) => <option key={b.id} value={b.name} />)}</datalist>
            </FCell>
            <FCell label="Vertrags- / Policennummer" span={3}>
              <input className="input mono" value={form.vertragsnummer || ""} onChange={(e) => setForm({ ...form, vertragsnummer: e.target.value })} />
            </FCell>
            <FCell label="Kunden- / Mitgliedsnummer" span={3}>
              <input className="input mono" value={form.kundennummer || ""} onChange={(e) => setForm({ ...form, kundennummer: e.target.value })} />
            </FCell>
          </FormSection>

          <FormSection title="Zahlungskonditionen & Vertragslaufzeit" subtitle="Grundlage für Liquiditätsplanung, Kündigungswecker und § 309 Nr. 9 BGB-Prüfung">
            <FCell label="Regelbetrag / Beitrag / Miete / Gehalt" span={4}>
              <UnitInput unit="€" value={form.betrag} onChange={(v) => setForm({ ...form, betrag: Number(v) })} />
            </FCell>
            <FCell label="Zahlungsintervall" span={4}>
              <select className="select" value={form.intervall || "monatlich"} onChange={(e) => setForm({ ...form, intervall: e.target.value })}>
                {["monatlich", "vierteljährlich", "halbjährlich", "jährlich", "einmalig"].map((i) => <option key={i} value={i}>{i}</option>)}
              </select>
            </FCell>
            <FCell label="Zahlungsart" span={4}>
              <select className="select" value={form.zahlungsart || "SEPA-Lastschrift"} onChange={(e) => setForm({ ...form, zahlungsart: e.target.value })}>
                {["SEPA-Lastschrift", "Dauerauftrag", "Überweisung", "Gehaltsüberweisung", "Kreditkarte / PayPal"].map((z) => <option key={z} value={z}>{z}</option>)}
              </select>
            </FCell>

            <FCell label="Vertragsbeginn" span={3}>
              <input className="input" type="date" value={form.beginn || ""} onChange={(e) => setForm({ ...form, beginn: e.target.value })} />
            </FCell>
            <FCell label="Mindestlaufzeit / Vertragsende" span={3}>
              <input className="input" type="date" value={form.ende || ""} onChange={(e) => setForm({ ...form, ende: e.target.value })} />
            </FCell>
            <FCell label="Kündigungsfrist" span={3}>
              <UnitInput unit="Monate" step="1" value={form.kuendigungsfristMonate ?? 0} onChange={(v) => setForm({ ...form, kuendigungsfristMonate: Number(v) })} />
            </FCell>
            <FCell label="Nächste Abrechnung / Fälligkeit" span={3}>
              <input className="input" type="date" value={form.naechsteRechnungAm || ""} onChange={(e) => setForm({ ...form, naechsteRechnungAm: e.target.value })} />
            </FCell>

            <div className="c-12">
              <label className="field-check">
                <input type="checkbox" checked={!!form.autoVerlaengerung} onChange={(e) => setForm({ ...form, autoVerlaengerung: e.target.checked })} />
                <span>Automatische Vertragsverlängerung vereinbart (seit 01.03.2022 bei Verbraucherverträgen nach Mindestlaufzeit gesetzlich max. 1 Monat Kündigungsfrist gem. § 309 Nr. 9 BGB)</span>
              </label>
            </div>
            <FCell label="Allgemeine Vertragsnotizen & Besonderheiten" span={12}>
              <textarea className="textarea" value={form.notizen || ""} onChange={(e) => setForm({ ...form, notizen: e.target.value })} placeholder="Sondervereinbarungen, Ansprechpartner, Tarifmerkmale …" />
            </FCell>
          </FormSection>
        </>
      )}

      {tab === "fach" && (
        <FormSection
          title={`Typspezifische Fachmaske: ${aktTyp?.label || form.typId}`}
          subtitle="Alle Felder werden revisionssicher in der Vertragsakte gespeichert und speisen die automatischen Fachrechner"
        >
          {(!aktTyp?.fields || aktTyp.fields.length === 0) ? (
            <div className="c-12 muted">Für den allgemeinen Vertragstyp sind keine Spezialfelder definiert. Wähle im Reiter 1 einen spezifischen Vertragstyp (z. B. Mietvertrag, Arbeitsvertrag, Versicherung, Strom/Gas), um die Fachfelder einzublenden.</div>
          ) : aktTyp.fields.map((fld) => {
            const val = form.zusatzdaten?.[fld.key] ?? "";
            const isTextarea = fld.kind === "textarea";
            const isSelect = fld.kind === "select" && fld.options?.length > 0;
            const isDate = fld.kind === "date";
            const isEuro = fld.kind === "euro" || /miete|kaution|betrag|kosten|gehalt|brutto|preis|summe|budget|selbstbeteiligung|beitrag/i.test(fld.key);
            const isNum = fld.kind === "number" || isEuro;
            const unit = isEuro ? (fld.key.toLowerCase().includes("cent") ? "ct/kWh" : "€")
              : (/flaeche/i.test(fld.key) ? "m²" : (/prozent/i.test(fld.key) ? "%" : (/stunden/i.test(fld.key) ? "Std." : (/tage/i.test(fld.key) ? "Tage" : (/km/i.test(fld.key) ? "km" : (/verbrauch/i.test(fld.key) ? "kWh" : ""))))));

            return (
              <FCell key={fld.key} label={fld.label} span={isTextarea ? 12 : (isSelect ? 6 : 4)}>
                {isTextarea ? (
                  <textarea className="textarea" placeholder={fld.placeholder} value={val} onChange={(e) => setZ(fld.key, e.target.value)} />
                ) : isSelect ? (
                  <select className="select" value={val} onChange={(e) => setZ(fld.key, e.target.value)}>
                    <option value="">– Bitte wählen –</option>
                    {fld.options.map((o) => <option key={o} value={o}>{o}</option>)}
                  </select>
                ) : isDate ? (
                  <input className="input" type="date" value={String(val).slice(0, 10)} onChange={(e) => setZ(fld.key, e.target.value)} />
                ) : unit ? (
                  <UnitInput unit={unit} type={isNum ? "number" : "text"} step={unit === "Tage" || unit === "km" ? "1" : "0.01"} placeholder={fld.placeholder} value={val} onChange={(v) => setZ(fld.key, isNum && v !== "" ? Number(v) : v)} />
                ) : (
                  <input className="input" type={isNum ? "number" : "text"} placeholder={fld.placeholder} value={val} onChange={(e) => setZ(fld.key, e.target.value)} />
                )}
              </FCell>
            );
          })}
        </FormSection>
      )}

      {tab === "analyse" && recordId !== "neu" && (
        <>
          {!!analyse?.hinweise?.length && (
            <div className="banner banner-info">
              <strong>Rechtliche &amp; Rechnerische Vertragsprüfung:</strong>
              <ul style={{ margin: "6px 0 0", paddingLeft: 18 }}>
                {analyse.hinweise.map((h: string, idx: number) => <li key={idx}>{h}</li>)}
              </ul>
            </div>
          )}

          {analyse?.spezifisch && Object.keys(analyse.spezifisch).length > 0 && (
            <FormSection title={`Fachauswertung (${aktTyp?.label || form.typId})`} subtitle="Automatisch berechnete Kennzahlen aus Vertragsdaten & verknüpften Modulen">
              <div className="c-12">
                <KeyValGrid items={Object.entries(analyse.spezifisch).map(([k, v]) => ({
                  label: k.replace(/([A-Z])/g, " $1"),
                  value: typeof v === "boolean" ? (v ? "Ja (Prüfung erforderlich!)" : "Nein / Unauffällig") : (typeof v === "number" ? String(v) : String(v ?? "–")),
                }))} />
              </div>
            </FormSection>
          )}

          <FormSection title="Vertragsnachtrag / Beitrags- oder Mietanpassung dokumentieren" subtitle="Schreibt den bisherigen Betrag revisionssicher in die Vertragshistorie fort">
            <FCell label="Änderungsart" span={4}>
              <select className="select" value={ntArt} onChange={(e) => setNtArt(e.target.value)}>
                {["Beitrags- / Preisanpassung", "Mieterhöhung (§ 558 BGB)", "Tarifwechsel", "Gehaltserhöhung", "Abschlagsänderung", "Vertragsverlängerung"].map((a) => <option key={a} value={a}>{a}</option>)}
              </select>
            </FCell>
            <FCell label="Neuer Zahlbetrag" span={3}>
              <UnitInput unit="€" value={ntBetrag} onChange={setNtBetrag} placeholder={String(form.betrag)} />
            </FCell>
            <FCell label="Begründung / Aktennotiz" span={5}>
              <div style={{ display: "flex", gap: 8 }}>
                <input className="input" value={ntText} onChange={(e) => setNtText(e.target.value)} placeholder="z. B. Schreiben vom …" />
                <button type="button" className="btn btn-primary" onClick={async () => {
                  await api.vertragNachtrag(Number(recordId), { art: ntArt, neuerBetrag: ntBetrag || form.betrag, beschreibung: ntText });
                  if (ntBetrag) setForm((f: any) => ({ ...f, betrag: Number(ntBetrag) }));
                  setNtBetrag(""); setNtText("");
                  api.vertragFachanalyse(Number(recordId)).then(setFa);
                  notifyDataChanged("vertraege");
                  toast("Vertragsnachtrag dokumentiert", "ok");
                }}>Buchen</button>
              </div>
            </FCell>
            {!!analyse?.historie?.length && (
              <div className="c-12">
                <table className="tbl">
                  <thead><tr><th>Datum</th><th>Art</th><th>Beschreibung</th><th className="num">Alt</th><th className="num">Neu</th></tr></thead>
                  <tbody>
                    {analyse.historie.map((h: any, i: number) => (
                      <tr key={i}><td>{fmtDate(h.datum)}</td><td>{h.art}</td><td>{h.beschreibung || "–"}</td><td className="num">{fmtEur(h.alterBetrag)}</td><td className="num"><strong>{fmtEur(h.neuerBetrag)}</strong></td></tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </FormSection>

          <FormSection title="Verknüpfte Vorgänge aus allen Fachmodulen" subtitle="Klick öffnet den jeweiligen Vorgang direkt in einem neuen Aktenfenster">
            <div className="c-12" style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              {[
                ["rechnungen", "Rechnungen", verkn.rechnungen],
                ["lohn", "Lohnabrechnungen", verkn.lohn],
                ["abwesenheiten", "Abwesenheiten", verkn.abwesenheiten],
                ["schaeden", "Schadensfälle", verkn.schaeden],
                ["gesundheit", "Gesundheitsbelege", verkn.gesundheit],
                ["zaehler", "Zähler", verkn.zaehler],
                ["nebenkosten", "Nebenkostenabrechnungen", verkn.nebenkosten],
              ].filter(([, , arr]) => Array.isArray(arr) && arr.length > 0).map(([modKey, lbl, arr]: any) => (
                <div key={modKey} style={{ padding: "8px 12px", background: "#f8fafc", border: "1px solid #e2e8f0", borderRadius: 4 }}>
                  <div style={{ fontWeight: 700, fontSize: 12, marginBottom: 6 }}>{lbl} ({arr.length})</div>
                  <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                    {arr.map((it: any) => (
                      <button key={it.id} type="button" className="btn btn-sm" onClick={() => openAkteFenster(modKey, it.id)}>
                        {it.titel || it.monat || `#${it.id}`} ↗
                      </button>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </FormSection>
        </>
      )}
    </AkteWindowShell>
  );
}

/* ==========================================================================
   2. RECHNUNGSAKTE – FENSTER + BELEG-SPLIT-SCREEN eAKTE
   ========================================================================== */
function RechnungAkteWindow(props: AkteWindowProps) {
  const { standalone, recordId, personen, beteiligte, vertraege, defaultPersonId, onClose, onSaved, toast } = props;
  const [saving, setSaving] = useState(false);
  const [staged, setStaged] = useState<File[]>([]);
  const [ibanInfo, setIbanInfo] = useState<string>("");
  const [form, setForm] = useState<any>({
    titel: "", belegart: "Rechnung", glaeubiger: "", rechnungsnummer: "",
    rechnungsdatum: new Date().toISOString().slice(0, 10), faelligAm: "",
    betrag: 0, status: "Offen", sepaFreigegeben: false, iban: "", bic: "",
    verwendungszweck: "", kategorie: "Wohnen", vertragId: 0,
    personId: defaultPersonId || personen[0]?.id || 0, notizen: "",
  });

  useEffect(() => {
    if (recordId === "neu") return;
    const hit = props.rechnungen.find((r) => r.id === Number(recordId));
    if (hit) setForm({ ...hit });
    else api.rechnungen(0).then((all) => { const f = all.find((x) => x.id === Number(recordId)); if (f) setForm({ ...f }); });
  }, [recordId]);

  const save = async (closeAfter: boolean) => {
    if (!form.titel?.trim() && !form.glaeubiger?.trim()) { toast("Bitte Bezeichnung oder Gläubiger angeben.", "err"); return; }
    setSaving(true);
    try {
      let id = recordId === "neu" ? 0 : Number(recordId);
      const payload = { ...form, titel: form.titel || `${form.glaeubiger} ${form.rechnungsnummer}`.trim() };
      if (recordId === "neu") {
        const res = await api.createRechnung(payload);
        id = res.id;
        await flushStagedEAkte("rechnungen", id, staged);
      } else {
        await api.updateRechnung(id, payload);
      }
      notifyDataChanged("rechnungen"); onSaved();
      toast("Rechnung gespeichert", "ok");
      if (closeAfter) onClose();
    } catch (e: any) { toast(e.message, "err"); } finally { setSaving(false); }
  };

  return (
    <AkteWindowShell
      standalone={standalone} modul="rechnungen" recordId={recordId}
      badge={recordId === "neu" ? "NEUE RECHNUNG" : (form.rechnungsNr || `RE-${recordId}`)}
      title={form.titel || "Eingangsrechnung / Forderung erfassen"}
      statusPill={<Pill label={form.status} />}
      facts={[
        { label: "Gläubiger", value: form.glaeubiger || "–" },
        { label: "Bruttobetrag", value: fmtEur(form.betrag) },
        { label: "Fällig am", value: fmtDate(form.faelligAm) },
        { label: "SEPA-Freigabe", value: form.sepaFreigegeben ? "Ja (explizit)" : "Nein (Gesperrt)" },
      ]}
      eaktePane={<EAkteSplitPanel modul="rechnungen" recordId={recordId} stagedFiles={staged} onStageFiles={setStaged} toast={toast} />}
      saving={saving} onSave={() => save(false)} onSaveAndClose={() => save(true)}
      onDelete={recordId === "neu" ? undefined : async () => { await api.deleteRechnung(Number(recordId)); notifyDataChanged("rechnungen"); onSaved(); onClose(); }}
      onClose={onClose}
    >
      <FormSection title="Rechnungskopf & Gläubiger" subtitle="Belegdaten bequem parallel zum rechts geöffneten Original-PDF erfassen">
        <FCell label="Belegart" span={3}>
          <select className="select" value={form.belegart} onChange={(e) => setForm({ ...form, belegart: e.target.value })}>
            {["Rechnung", "Abschlagsrechnung", "Jahresabrechnung", "Mahnung", "Beitragsrechnung", "Gutschrift", "Gebührenbescheid"].map((b) => <option key={b} value={b}>{b}</option>)}
          </select>
        </FCell>
        <FCell label="Bezeichnung / Betreff *" span={6}>
          <input className="input" value={form.titel} onChange={(e) => setForm({ ...form, titel: e.target.value })} placeholder="z. B. Jahresabrechnung Strom 2026" />
        </FCell>
        <FCell label="Bearbeitungsstatus" span={3}>
          <select className="select" value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value })}>
            {["Offen", "In Prüfung", "Freigegeben", "Im Zahlungslauf", "Bezahlt", "Mahnung", "Ratenzahlung", "Storniert"].map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        </FCell>

        <FCell label="Gläubiger / Aussteller" span={5}>
          <input className="input" list="re-bet-dl" value={form.glaeubiger} onChange={(e) => {
            const m = beteiligte.find((b) => b.name.toLowerCase() === e.target.value.toLowerCase());
            setForm({ ...form, glaeubiger: e.target.value, iban: form.iban || m?.iban || "", bic: form.bic || m?.bic || "" });
          }} />
          <datalist id="re-bet-dl">{beteiligte.map((b) => <option key={b.id} value={b.name} />)}</datalist>
        </FCell>
        <FCell label="Externe Rechnungsnummer" span={4}>
          <input className="input mono" value={form.rechnungsnummer} onChange={(e) => setForm({ ...form, rechnungsnummer: e.target.value, verwendungszweck: form.verwendungszweck || e.target.value })} />
        </FCell>
        <FCell label="Kategorie" span={3}>
          <input className="input" value={form.kategorie || ""} onChange={(e) => setForm({ ...form, kategorie: e.target.value })} />
        </FCell>
      </FormSection>

      <FormSection title="Betrag, Termine & Vertragszuordnung">
        <FCell label="Bruttobetrag" span={4}><UnitInput unit="€" value={form.betrag} onChange={(v) => setForm({ ...form, betrag: Number(v) })} /></FCell>
        <FCell label="Rechnungsdatum" span={4}><input className="input" type="date" value={form.rechnungsdatum || ""} onChange={(e) => setForm({ ...form, rechnungsdatum: e.target.value })} /></FCell>
        <FCell label="Fällig am" span={4}><input className="input" type="date" value={form.faelligAm || ""} onChange={(e) => setForm({ ...form, faelligAm: e.target.value })} /></FCell>

        <FCell label="Zugeordneter Vertrag / Police" span={8}>
          <select className="select" value={form.vertragId || 0} onChange={(e) => setForm({ ...form, vertragId: Number(e.target.value) })}>
            <option value={0}>– Kein Vertrag verknüpft –</option>
            {vertraege.map((v) => <option key={v.id} value={v.id}>{v.aktenNr} · {v.titel} ({v.partner})</option>)}
          </select>
        </FCell>
        <FCell label="Person / Haushalt" span={4}>
          <select className="select" value={form.personId || 0} onChange={(e) => setForm({ ...form, personId: Number(e.target.value) })}>
            <option value={0}>Haushalt</option>
            {personen.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </FCell>
      </FormSection>

      <FormSection title="SEPA-Überweisungsdaten & Prüfvermerk" subtitle="SEPA-Freigabe erfolgt ausschließlich durch deine bewusste Bestätigung">
        <FCell label="Empfänger-IBAN" span={6} hint={ibanInfo}>
          <div style={{ display: "flex", gap: 6 }}>
            <input className="input mono" value={form.iban || ""} onChange={(e) => setForm({ ...form, iban: e.target.value })} placeholder="DE00 0000 0000 0000 0000 00" />
            <button type="button" className="btn btn-sm" onClick={async () => {
              const r = await fetch("/api/iban/validate", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ iban: form.iban }) }).then((x) => x.json());
              setIbanInfo(r.valid ? `✓ IBAN gültig (${r.normalized})` : `✗ ${r.message || "Ungültige IBAN"}`);
            }}>Prüfen</button>
          </div>
        </FCell>
        <FCell label="BIC" span={2}><input className="input mono" value={form.bic || ""} onChange={(e) => setForm({ ...form, bic: e.target.value })} /></FCell>
        <FCell label="Verwendungszweck" span={4}><input className="input" value={form.verwendungszweck || ""} onChange={(e) => setForm({ ...form, verwendungszweck: e.target.value })} /></FCell>
        <div className="c-12">
          <label className="field-check">
            <input type="checkbox" checked={!!form.sepaFreigegeben} onChange={(e) => setForm({ ...form, sepaFreigegeben: e.target.checked })} />
            <span><strong>Für nächsten SEPA-Zahlungslauf freigeben</strong> (erst nach sachlicher und rechnerischer Belegprüfung aktivieren)</span>
          </label>
        </div>
        <FCell label="Sachliche Prüfnotizen" span={12}><textarea className="textarea" value={form.notizen || ""} onChange={(e) => setForm({ ...form, notizen: e.target.value })} /></FCell>
      </FormSection>
    </AkteWindowShell>
  );
}

/* ==========================================================================
   3. PERSONAL- & LOHNAKTE (29 DATEV-FELDER + ARBEITSVERTRAG + eAKTE)
   ========================================================================== */
function LohnAkteWindow(props: AkteWindowProps) {
  const { standalone, recordId, personen, vertraege, defaultPersonId, onClose, onSaved, toast } = props;
  const [saving, setSaving] = useState(false);
  const [staged, setStaged] = useState<File[]>([]);
  const arbVertraege = vertraege.filter((v) => v.typId === "Arbeitsvertrag" || v.typId === "Nebenjob / Minijob" || v.kategorie === "Einkommen");

  const [form, setForm] = useState<any>({
    titel: "", monat: new Date().toISOString().slice(0, 7), art: "Erst-Abrechnung", korrekturModus: "normal",
    arbeitgeber: arbVertraege[0]?.partner || "", vertragId: arbVertraege[0]?.id || 0, ausgezahltAm: "",
    personId: defaultPersonId || personen[0]?.id || 0,
    steuerklasse: "I", kinderfreibetraege: 0, kirchensteuerMerkmal: "", personalnummer: "",
    grundgehalt: 0, ueberstundenVerguetung: 0, zuschlaegeSteuerfrei: 0, sonderzahlung: 0,
    sachbezug: 0, vermoegenswirksameLeistungen: 0, bavEntgeltumwandlung: 0,
    gesamtbrutto: 0, steuerbrutto: 0, svBrutto: 0,
    lohnsteuer: 0, soli: 0, kirchensteuer: 0, kvAn: 0, pvAn: 0, rvAn: 0, avAn: 0,
    nettoverdienst: 0, sonstigeAbzuege: 0, auszahlungsbetrag: 0,
    arbeitsstundenMonat: 0, gleitzeitSaldo: 0, urlaubstageGenommen: 0, urlaubstageRest: 0, krankheitstageMonat: 0,
    notizen: "",
  });

  useEffect(() => {
    if (recordId === "neu") return;
    api.lohn(0).then((rows) => {
      const hit = rows.find((x) => x.id === Number(recordId));
      if (hit) setForm({ ...hit });
    });
  }, [recordId]);

  const calcNetto = () => {
    const b = Number(form.steuerbrutto || form.gesamtbrutto || 0);
    const abz = Number(form.lohnsteuer || 0) + Number(form.soli || 0) + Number(form.kirchensteuer || 0)
      + Number(form.kvAn || 0) + Number(form.pvAn || 0) + Number(form.rvAn || 0) + Number(form.avAn || 0);
    const netto = +(Number(form.gesamtbrutto || b) - abz).toFixed(2);
    const ausz = +(netto - Number(form.sonstigeAbzuege || 0)).toFixed(2);
    setForm((f: any) => ({ ...f, nettoverdienst: netto, auszahlungsbetrag: ausz }));
  };

  const save = async (closeAfter: boolean) => {
    setSaving(true);
    try {
      let id = recordId === "neu" ? 0 : Number(recordId);
      const payload = { ...form, titel: form.titel || `Lohnabrechnung ${form.monat} (${form.arbeitgeber})` };
      if (recordId === "neu") {
        const r = await api.createLohn(payload);
        id = r.id;
        await flushStagedEAkte("lohn", id, staged);
      } else {
        await api.updateLohn(id, payload);
      }
      notifyDataChanged("lohn"); onSaved();
      toast("Lohnabrechnung gespeichert", "ok");
      if (closeAfter) onClose();
    } catch (e: any) { toast(e.message, "err"); } finally { setSaving(false); }
  };

  const FNum = (key: string, label: string, span: 3 | 4 = 3, unit = "€") => (
    <FCell label={label} span={span}>
      <UnitInput unit={unit} value={form[key] ?? 0} onChange={(v) => setForm({ ...form, [key]: Number(v) })} />
    </FCell>
  );

  return (
    <AkteWindowShell
      standalone={standalone} modul="lohn" recordId={recordId}
      badge={form.monat || "LOHN"}
      title={form.titel || `Entgeltabrechnung ${form.monat}`}
      statusPill={<Pill label={form.art} />}
      facts={[
        { label: "Arbeitgeber", value: form.arbeitgeber || "–" },
        { label: "Gesamtbrutto", value: fmtEur(form.gesamtbrutto) },
        { label: "Nettoverdienst", value: fmtEur(form.nettoverdienst) },
        { label: "Auszahlungsbetrag", value: fmtEur(form.auszahlungsbetrag) },
        { label: "Steuerklasse", value: form.steuerklasse || "–" },
      ]}
      eaktePane={<EAkteSplitPanel modul="lohn" recordId={recordId} stagedFiles={staged} onStageFiles={setStaged} toast={toast} />}
      saving={saving} onSave={() => save(false)} onSaveAndClose={() => save(true)}
      onDelete={recordId === "neu" ? undefined : async () => { await api.deleteLohn(Number(recordId)); notifyDataChanged("lohn"); onSaved(); onClose(); }}
      onClose={onClose}
      extraFooter={<button type="button" className="btn btn-sm" onClick={calcNetto}>Netto &amp; Auszahlung aus Einzelposten berechnen</button>}
    >
      {!!form.plausibilitaet?.warnungen?.length && (
        <div className="banner banner-warn">
          <strong>Prüfhinweis zum Arbeitsvertrag / Lohnschein:</strong> {form.plausibilitaet.warnungen.join(" · ")}
        </div>
      )}

      <FormSection title="1. Abrechnungskopf, Arbeitsvertrag & ELStAM-Merkmale" subtitle="Verknüpft die Entgeltabrechnung direkt mit dem Arbeitsvertrag und der Einkommensteuerakte">
        <FCell label="Abrechnungsmonat (JJJJ-MM)" span={3}><input className="input mono" type="month" value={form.monat || ""} onChange={(e) => setForm({ ...form, monat: e.target.value })} /></FCell>
        <FCell label="Abrechnungsart" span={3}>
          <select className="select" value={form.art} onChange={(e) => setForm({ ...form, art: e.target.value })}>
            {["Erst-Abrechnung", "Nachberechnung", "Einmalzahlung / Sonderzahlung", "Korrekturabrechnung"].map((a) => <option key={a} value={a}>{a}</option>)}
          </select>
        </FCell>
        <FCell label="Verknüpfter Arbeitsvertrag *" span={6}>
          <select className="select" value={form.vertragId || 0} onChange={(e) => {
            const vid = Number(e.target.value);
            const v = vertraege.find((x) => x.id === vid);
            setForm({ ...form, vertragId: vid, arbeitgeber: v?.partner || form.arbeitgeber });
          }}>
            <option value={0}>– Arbeitsvertrag auswählen –</option>
            {(arbVertraege.length ? arbVertraege : vertraege).map((v) => <option key={v.id} value={v.id}>{v.aktenNr} · {v.titel} ({v.partner})</option>)}
          </select>
        </FCell>

        <FCell label="Arbeitgeber" span={4}><input className="input" value={form.arbeitgeber || ""} onChange={(e) => setForm({ ...form, arbeitgeber: e.target.value })} /></FCell>
        <FCell label="Personalnummer" span={2}><input className="input mono" value={form.personalnummer || ""} onChange={(e) => setForm({ ...form, personalnummer: e.target.value })} /></FCell>
        <FCell label="Steuerklasse" span={2}>
          <select className="select" value={form.steuerklasse || "I"} onChange={(e) => setForm({ ...form, steuerklasse: e.target.value })}>
            {["I", "II", "III", "IV", "IV-Faktor", "V", "VI", "Pauschal (Minijob)"].map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        </FCell>
        <FCell label="Kinderfreibetr." span={2}><input className="input" type="number" step="0.5" value={form.kinderfreibetraege ?? 0} onChange={(e) => setForm({ ...form, kinderfreibetraege: Number(e.target.value) })} /></FCell>
        <FCell label="Auszahlungstag" span={2}><input className="input" type="date" value={form.ausgezahltAm || ""} onChange={(e) => setForm({ ...form, ausgezahltAm: e.target.value })} /></FCell>
      </FormSection>

      <FormSection title="2. Brutto-Bezüge & Entgeltbestandteile (DATEV / Lohnarten)">
        {FNum("grundgehalt", "Grundgehalt / Tariflohn")}
        {FNum("ueberstundenVerguetung", "Überstundenvergütung")}
        {FNum("zuschlaegeSteuerfrei", "Steuerfreie Zuschläge (§ 3b)")}
        {FNum("sonderzahlung", "Urlaubs-/Weihnachtsgeld")}
        {FNum("sachbezug", "Geldwerter Vorteil / Sachbezug")}
        {FNum("vermoegenswirksameLeistungen", "AG-Zuschuss VL")}
        {FNum("bavEntgeltumwandlung", "bAV-Entgeltumwandlung")}
        {FNum("gesamtbrutto", "Gesamtbrutto")}
      </FormSection>

      <FormSection title="3. Steuer- & Sozialversicherungs-Bemessung und Abzüge (AN-Anteile)">
        {FNum("steuerbrutto", "Steuer-Brutto", 4)}
        {FNum("svBrutto", "SV-Brutto", 4)}
        <FCell label="Kirchensteuer-Merkmal" span={4}><input className="input" value={form.kirchensteuerMerkmal || ""} onChange={(e) => setForm({ ...form, kirchensteuerMerkmal: e.target.value })} placeholder="z. B. ev 9% / rk 9% / –" /></FCell>
        {FNum("lohnsteuer", "Lohnsteuer")}
        {FNum("soli", "Solidaritätszuschlag")}
        {FNum("kirchensteuer", "Kirchensteuer")}
        {FNum("kvAn", "Krankenvers. (KV-AN)")}
        {FNum("pvAn", "Pflegevers. (PV-AN)")}
        {FNum("rvAn", "Rentenvers. (RV-AN)")}
        {FNum("avAn", "Arbeitslosenvers. (AV-AN)")}
        {FNum("sonstigeAbzuege", "Netto-Abzüge (VL/Vorschuss)")}
      </FormSection>

      <FormSection title="4. Auszahlung, Arbeitszeit-, Gleitzeit- & Urlaubskonto">
        {FNum("nettoverdienst", "Gesetzliches Netto", 4)}
        {FNum("auszahlungsbetrag", "Überweisungsbetrag", 4)}
        <FCell label="Person" span={4}>
          <select className="select" value={form.personId || 0} onChange={(e) => setForm({ ...form, personId: Number(e.target.value) })}>
            {personen.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </FCell>
        {FNum("arbeitsstundenMonat", "Gearbeitete Stunden", 3, "Std.")}
        {FNum("gleitzeitSaldo", "Gleitzeit-Saldo", 3, "Std.")}
        {FNum("urlaubstageGenommen", "Urlaub genommen", 3, "Tage")}
        {FNum("urlaubstageRest", "Resturlaub laut Schein", 3, "Tage")}
        <FCell label="Prüfnotizen zur Abrechnung" span={12}><textarea className="textarea" value={form.notizen || ""} onChange={(e) => setForm({ ...form, notizen: e.target.value })} /></FCell>
      </FormSection>
    </AkteWindowShell>
  );
}

/* ==========================================================================
   4. ABWESENHEITEN, SCHÄDEN, GESUNDHEIT, ZÄHLER & NEBENKOSTEN – AKTENFENSTER
   ========================================================================== */
function countWeekdays(von: string, bis: string): number {
  if (!von || !bis) return 1;
  const d1 = new Date(von), d2 = new Date(bis);
  if (Number.isNaN(d1.getTime()) || Number.isNaN(d2.getTime()) || d2 < d1) return 1;
  let cnt = 0;
  const cur = new Date(d1);
  while (cur <= d2 && cnt < 366) {
    const w = cur.getDay();
    if (w !== 0 && w !== 6) cnt++;
    cur.setDate(cur.getDate() + 1);
  }
  return Math.max(1, cnt);
}

function AbwesenheitAkteWindow(props: AkteWindowProps) {
  const { standalone, recordId, personen, vertraege, defaultPersonId, onClose, onSaved, toast } = props;
  const [saving, setSaving] = useState(false);
  const [staged, setStaged] = useState<File[]>([]);
  const arbV = vertraege.filter((v) => v.typId === "Arbeitsvertrag" || v.typId === "Nebenjob / Minijob" || v.kategorie === "Einkommen");
  const [form, setForm] = useState<any>({
    titel: "", art: "Urlaub", status: "Genehmigt", von: "", bis: "", tage: 1,
    attest: "Nicht erforderlich", vertragId: arbV[0]?.id || 0, personId: defaultPersonId || personen[0]?.id || 0, notizen: "",
  });

  useEffect(() => {
    if (recordId === "neu") return;
    api.extList("abwesenheiten", 0).then((rows) => { const f = rows.find((x) => x.id === Number(recordId)); if (f) setForm({ ...f }); });
  }, [recordId]);

  const save = async (closeAfter: boolean) => {
    setSaving(true);
    try {
      let id = recordId === "neu" ? 0 : Number(recordId);
      const payload = { ...form, titel: form.titel || `${form.art} ${fmtDate(form.von)}` };
      if (recordId === "neu") { const r = await api.extCreate("abwesenheiten", payload); id = r.id; await flushStagedEAkte("abwesenheiten", id, staged); }
      else await api.extUpdate("abwesenheiten", id, payload);
      notifyDataChanged("abwesenheiten"); onSaved(); toast("Abwesenheit gespeichert", "ok");
      if (closeAfter) onClose();
    } catch (e: any) { toast(e.message, "err"); } finally { setSaving(false); }
  };

  return (
    <AkteWindowShell
      standalone={standalone} modul="abwesenheiten" recordId={recordId}
      badge={form.art || "ABWESENHEIT"} title={form.titel || "Abwesenheit / Urlaub / Krankheit / Homeoffice"}
      statusPill={<Pill label={form.status} />}
      facts={[
        { label: "Art", value: form.art },
        { label: "Zeitraum", value: `${fmtDate(form.von)} – ${fmtDate(form.bis)}` },
        { label: "Umfang", value: `${form.tage} Tag(e)` },
        { label: "eAU / Nachweis", value: form.attest || "–" },
      ]}
      eaktePane={<EAkteSplitPanel modul="abwesenheiten" recordId={recordId} stagedFiles={staged} onStageFiles={setStaged} toast={toast} />}
      saving={saving} onSave={() => save(false)} onSaveAndClose={() => save(true)}
      onDelete={recordId === "neu" ? undefined : async () => { await api.extDelete("abwesenheiten", Number(recordId)); notifyDataChanged("abwesenheiten"); onSaved(); onClose(); }}
      onClose={onClose}
    >
      <FormSection title="Zeitraum, Arbeitsvertrag & Nachweisstatus" subtitle="Homeoffice-Tage fließen automatisch mit 6 €/Tag in die Werbungskosten deiner Steuerakte ein">
        <FCell label="Abwesenheitsart" span={4}>
          <select className="select" value={form.art} onChange={(e) => setForm({ ...form, art: e.target.value })}>
            {["Urlaub", "Krankheit", "Kind krank (§ 45 SGB V)", "Homeoffice", "Gleitzeit", "Sonderurlaub / Bildungsurlaub", "Elternzeit / Mutterschutz"].map((a) => <option key={a} value={a}>{a}</option>)}
          </select>
        </FCell>
        <FCell label="Bezeichnung / Anlass" span={5}><input className="input" value={form.titel} onChange={(e) => setForm({ ...form, titel: e.target.value })} placeholder="z. B. Jahresurlaub Sommer / Homeoffice KW 14" /></FCell>
        <FCell label="Status" span={3}>
          <select className="select" value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value })}>
            {["Beantragt", "Genehmigt", "Genommen", "Abgelehnt", "Storniert"].map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        </FCell>

        <FCell label="Beginn (erster Tag)" span={4}>
          <input className="input" type="date" value={form.von || ""} onChange={(e) => {
            const v = e.target.value;
            setForm((f: any) => ({ ...f, von: v, bis: f.bis || v, tage: countWeekdays(v, f.bis || v) }));
          }} />
        </FCell>
        <FCell label="Ende (letzter Tag)" span={4}>
          <input className="input" type="date" value={form.bis || ""} onChange={(e) => {
            const b = e.target.value;
            setForm((f: any) => ({ ...f, bis: b, tage: countWeekdays(f.von, b) }));
          }} />
        </FCell>
        <FCell label="Arbeitstage (Mo–Fr automatisch)" span={4}><UnitInput unit="Tage" step="0.5" value={form.tage} onChange={(v) => setForm({ ...form, tage: Number(v) })} /></FCell>

        <FCell label="Zugeordneter Arbeitsvertrag *" span={6}>
          <select className="select" value={form.vertragId || 0} onChange={(e) => setForm({ ...form, vertragId: Number(e.target.value) })}>
            <option value={0}>– Arbeitsvertrag wählen –</option>
            {(arbV.length ? arbV : vertraege).map((v) => <option key={v.id} value={v.id}>{v.aktenNr} · {v.titel} ({v.partner})</option>)}
          </select>
        </FCell>
        <FCell label="eAU / Ärztliches Attest" span={3}>
          <select className="select" value={form.attest || ""} onChange={(e) => setForm({ ...form, attest: e.target.value })}>
            {["Nicht erforderlich", "eAU elektronisch abgerufen", "Papier-AU eingereicht", "Attest noch offen!", "Homeoffice-Vereinbarung"].map((a) => <option key={a} value={a}>{a}</option>)}
          </select>
        </FCell>
        <FCell label="Person" span={3}>
          <select className="select" value={form.personId || 0} onChange={(e) => setForm({ ...form, personId: Number(e.target.value) })}>
            {personen.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </FCell>
        <FCell label="Notizen / Vertretungsregelung" span={12}><textarea className="textarea" value={form.notizen || ""} onChange={(e) => setForm({ ...form, notizen: e.target.value })} /></FCell>
      </FormSection>
    </AkteWindowShell>
  );
}

function SchadenAkteWindow(props: AkteWindowProps) {
  const { standalone, recordId, personen, vertraege, rechnungen, defaultPersonId, onClose, onSaved, toast } = props;
  const [saving, setSaving] = useState(false);
  const [staged, setStaged] = useState<File[]>([]);
  const pols = vertraege.filter((v) => v.typId === "Versicherung" || v.kategorie === "Versicherungen");
  const [form, setForm] = useState<any>({
    titel: "", schadensNr: "", art: "Sachschaden / Haftpflicht", status: "Gemeldet",
    versicherer: pols[0]?.partner || "", aktenzeichen: "", schadensdatum: "", eingereichtAm: "",
    gefordert: 0, selbstbeteiligung: 0, bewilligt: 0, ausgezahlt: 0,
    vertragId: pols[0]?.id || 0, rechnungId: 0, personId: defaultPersonId || personen[0]?.id || 0, notizen: "",
  });

  useEffect(() => {
    if (recordId === "neu") return;
    api.extList("schaeden", 0).then((rows) => { const f = rows.find((x) => x.id === Number(recordId)); if (f) setForm({ ...f }); });
  }, [recordId]);

  const save = async (closeAfter: boolean) => {
    setSaving(true);
    try {
      let id = recordId === "neu" ? 0 : Number(recordId);
      if (recordId === "neu") { const r = await api.extCreate("schaeden", form); id = r.id; await flushStagedEAkte("schaeden", id, staged); }
      else await api.extUpdate("schaeden", id, form);
      notifyDataChanged("schaeden"); onSaved(); toast("Schadensakte gespeichert", "ok");
      if (closeAfter) onClose();
    } catch (e: any) { toast(e.message, "err"); } finally { setSaving(false); }
  };

  const offenDiff = Math.max(0, Number(form.gefordert || 0) - Number(form.selbstbeteiligung || 0) - Number(form.ausgezahlt || 0));

  return (
    <AkteWindowShell
      standalone={standalone} modul="schaeden" recordId={recordId}
      badge={form.schadensNr || "SCHADEN"} title={form.titel || "Versicherungs-Schadensfall / Leistungsantrag"}
      statusPill={<Pill label={form.status} />}
      facts={[
        { label: "Versicherer", value: form.versicherer || "–" },
        { label: "Geltend gemacht", value: fmtEur(form.gefordert) },
        { label: "Ausgezahlt", value: fmtEur(form.ausgezahlt) },
        { label: "Noch offen (nach SB)", value: fmtEur(offenDiff) },
      ]}
      eaktePane={<EAkteSplitPanel modul="schaeden" recordId={recordId} stagedFiles={staged} onStageFiles={setStaged} toast={toast} />}
      saving={saving} onSave={() => save(false)} onSaveAndClose={() => save(true)}
      onDelete={recordId === "neu" ? undefined : async () => { await api.extDelete("schaeden", Number(recordId)); notifyDataChanged("schaeden"); onSaved(); onClose(); }}
      onClose={onClose}
    >
      <FormSection title="Schadensmeldung & Verknüpfte Versicherungspolice" subtitle="Übernimmt Selbstbeteiligung und Versicherer auf Wunsch direkt aus der Police">
        <FCell label="Schadensbezeichnung *" span={6}><input className="input" value={form.titel} onChange={(e) => setForm({ ...form, titel: e.target.value })} placeholder="z. B. Wasserschaden Küche / HKP Krone Zahn 16" /></FCell>
        <FCell label="Schadensart / Sparte" span={3}><input className="input" value={form.art || ""} onChange={(e) => setForm({ ...form, art: e.target.value })} /></FCell>
        <FCell label="Regulierungsstatus" span={3}>
          <select className="select" value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value })}>
            {["Offen", "Gemeldet", "In Prüfung beim Versicherer", "Rückfrage / Gutachter", "Teilreguliert", "Reguliert", "Abgelehnt"].map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        </FCell>

        <FCell label="Verknüpfte Versicherungspolice *" span={6}>
          <select className="select" value={form.vertragId || 0} onChange={(e) => {
            const vid = Number(e.target.value);
            const p = vertraege.find((x) => x.id === vid);
            setForm({
              ...form, vertragId: vid, versicherer: p?.partner || form.versicherer,
              selbstbeteiligung: Number(p?.zusatzdaten?.selbstbeteiligung ?? form.selbstbeteiligung ?? 0),
            });
          }}>
            <option value={0}>– Police auswählen –</option>
            {(pols.length ? pols : vertraege).map((v) => <option key={v.id} value={v.id}>{v.aktenNr} · {v.titel} ({v.partner})</option>)}
          </select>
        </FCell>
        <FCell label="Zugehörige Handwerker-/Arztrechnung" span={6}>
          <select className="select" value={form.rechnungId || 0} onChange={(e) => {
            const rid = Number(e.target.value);
            const r = rechnungen.find((x) => x.id === rid);
            setForm({ ...form, rechnungId: rid, gefordert: form.gefordert || r?.betrag || 0 });
          }}>
            <option value={0}>– Optional Rechnung verknüpfen –</option>
            {rechnungen.map((r) => <option key={r.id} value={r.id}>{r.rechnungsNr} · {r.titel} ({fmtEur(r.betrag)})</option>)}
          </select>
        </FCell>

        <FCell label="Schaden-Aktenzeichen Versicherer" span={4}><input className="input mono" value={form.aktenzeichen || ""} onChange={(e) => setForm({ ...form, aktenzeichen: e.target.value })} /></FCell>
        <FCell label="Schadensdatum" span={4}><input className="input" type="date" value={form.schadensdatum || ""} onChange={(e) => setForm({ ...form, schadensdatum: e.target.value })} /></FCell>
        <FCell label="Gemeldet / Eingereicht am" span={4}><input className="input" type="date" value={form.eingereichtAm || ""} onChange={(e) => setForm({ ...form, eingereichtAm: e.target.value })} /></FCell>
      </FormSection>

      <FormSection title="Regulierungs- & Auszahlungsrechnung">
        <FCell label="Geforderter Betrag" span={3}><UnitInput unit="€" value={form.gefordert} onChange={(v) => setForm({ ...form, gefordert: Number(v) })} /></FCell>
        <FCell label="Vertragliche Selbstbeteiligung" span={3}><UnitInput unit="€" value={form.selbstbeteiligung} onChange={(v) => setForm({ ...form, selbstbeteiligung: Number(v) })} /></FCell>
        <FCell label="Vom Versicherer bewilligt" span={3}><UnitInput unit="€" value={form.bewilligt} onChange={(v) => setForm({ ...form, bewilligt: Number(v) })} /></FCell>
        <FCell label="Bereits ausgezahlt" span={3}><UnitInput unit="€" value={form.ausgezahlt} onChange={(v) => setForm({ ...form, ausgezahlt: Number(v) })} /></FCell>
        <FCell label="Schadenshergang & Korrespondenznotizen" span={12}><textarea className="textarea" value={form.notizen || ""} onChange={(e) => setForm({ ...form, notizen: e.target.value })} /></FCell>
      </FormSection>
    </AkteWindowShell>
  );
}

function GesundheitAkteWindow(props: AkteWindowProps) {
  const { standalone, recordId, personen, vertraege, rechnungen, defaultPersonId, onClose, onSaved, toast } = props;
  const [saving, setSaving] = useState(false);
  const [staged, setStaged] = useState<File[]>([]);
  const [bgRes, setBgRes] = useState<any>(null);
  const [chronisch, setChronisch] = useState(false);
  const [form, setForm] = useState<any>({
    titel: "", art: "Arztrechnung", arzt: "", fachrichtung: "", datum: new Date().toISOString().slice(0, 10),
    diagnose: "", icd: "", kosten: 0, zuzahlung: 0, vertragId: 0, rechnungId: 0,
    personId: defaultPersonId || personen[0]?.id || 0, notizen: "",
    fachdaten: { erstattetKasse: 0, erstattetZusatz: 0, einreichungsStatus: "Eingereicht", steuerRelevant: true },
  });

  useEffect(() => {
    if (recordId === "neu") return;
    api.extList("gesundheit", 0).then((rows) => {
      const f = rows.find((x) => x.id === Number(recordId));
      if (f) setForm({ ...f, fachdaten: { erstattetKasse: 0, erstattetZusatz: 0, einreichungsStatus: "Offen", steuerRelevant: true, ...(f.fachdaten || {}) } });
    });
  }, [recordId]);

  const fd = form.fachdaten || {};
  const eigenanteil = Math.max(0, Number(form.kosten || 0) - Number(fd.erstattetKasse || 0) - Number(fd.erstattetZusatz || 0)) + Number(form.zuzahlung || 0);

  const save = async (closeAfter: boolean) => {
    setSaving(true);
    try {
      let id = recordId === "neu" ? 0 : Number(recordId);
      if (recordId === "neu") { const r = await api.extCreate("gesundheit", form); id = r.id; await flushStagedEAkte("gesundheit", id, staged); }
      else await api.extUpdate("gesundheit", id, form);
      notifyDataChanged("gesundheit"); onSaved(); toast("Gesundheitsakte gespeichert", "ok");
      if (closeAfter) onClose();
    } catch (e: any) { toast(e.message, "err"); } finally { setSaving(false); }
  };

  return (
    <AkteWindowShell
      standalone={standalone} modul="gesundheit" recordId={recordId}
      badge={form.icd || "GESUNDHEIT"} title={form.titel || "Behandlung / Arztrechnung / Zuzahlung"}
      statusPill={<Pill label={fd.einreichungsStatus || "Offen"} />}
      facts={[
        { label: "Arzt / Leistungserbringer", value: form.arzt || "–" },
        { label: "Rechnungsbetrag", value: fmtEur(form.kosten) },
        { label: "Erstattungen gesamt", value: fmtEur(Number(fd.erstattetKasse || 0) + Number(fd.erstattetZusatz || 0)) },
        { label: "Verbleibender Eigenanteil (§ 33 EStG)", value: fmtEur(eigenanteil) },
      ]}
      eaktePane={<EAkteSplitPanel modul="gesundheit" recordId={recordId} stagedFiles={staged} onStageFiles={setStaged} toast={toast} />}
      saving={saving} onSave={() => save(false)} onSaveAndClose={() => save(true)}
      onDelete={recordId === "neu" ? undefined : async () => { await api.extDelete("gesundheit", Number(recordId)); notifyDataChanged("gesundheit"); onSaved(); onClose(); }}
      onClose={onClose}
    >
      <FormSection title="Behandlungsdaten, Kranken-/Zusatzpolice & Arztrechnung">
        <FCell label="Bezeichnung *" span={5}><input className="input" value={form.titel} onChange={(e) => setForm({ ...form, titel: e.target.value })} placeholder="z. B. Zahnreinigung / Krone / Rezeptzuzahlung" /></FCell>
        <FCell label="Belegart" span={4}>
          <select className="select" value={form.art} onChange={(e) => setForm({ ...form, art: e.target.value })}>
            {["Arztrechnung", "Zahnarztrechnung", "Heilmittel / Zuzahlung", "Hilfsmittel / Brille", "Krankenhaus / OP", "Vorsorge / Impfung"].map((a) => <option key={a} value={a}>{a}</option>)}
          </select>
        </FCell>
        <FCell label="Behandlungsdatum" span={3}><input className="input" type="date" value={form.datum || ""} onChange={(e) => setForm({ ...form, datum: e.target.value })} /></FCell>

        <FCell label="Arzt / Praxis / Apotheke" span={4}><input className="input" value={form.arzt || ""} onChange={(e) => setForm({ ...form, arzt: e.target.value })} /></FCell>
        <FCell label="Fachrichtung" span={3}><input className="input" value={form.fachrichtung || ""} onChange={(e) => setForm({ ...form, fachrichtung: e.target.value })} /></FCell>
        <FCell label="Diagnose" span={3}><input className="input" value={form.diagnose || ""} onChange={(e) => setForm({ ...form, diagnose: e.target.value })} /></FCell>
        <FCell label="ICD-10 Code" span={2}><input className="input mono" value={form.icd || ""} onChange={(e) => setForm({ ...form, icd: e.target.value })} placeholder="K02.1" /></FCell>

        <FCell label="Kranken- / Zahnzusatzversicherung" span={6}>
          <select className="select" value={form.vertragId || 0} onChange={(e) => setForm({ ...form, vertragId: Number(e.target.value) })}>
            <option value={0}>– Police auswählen –</option>
            {vertraege.filter((v) => v.typId === "Versicherung" || v.kategorie === "Versicherungen" || v.kategorie === "Gesundheit").map((v) => <option key={v.id} value={v.id}>{v.aktenNr} · {v.titel} ({v.partner})</option>)}
          </select>
        </FCell>
        <FCell label="Verknüpfte Rechnung (InvoiceDesk)" span={6}>
          <select className="select" value={form.rechnungId || 0} onChange={(e) => setForm({ ...form, rechnungId: Number(e.target.value) })}>
            <option value={0}>– Optional Rechnung verknüpfen –</option>
            {rechnungen.map((r) => <option key={r.id} value={r.id}>{r.rechnungsNr} · {r.titel} ({fmtEur(r.betrag)})</option>)}
          </select>
        </FCell>
      </FormSection>

      <FormSection title="Erstattungs-Tracking (Kasse & Zusatz) sowie § 33 EStG / § 62 SGB V">
        <FCell label="Gesamtrechnungsbetrag" span={3}><UnitInput unit="€" value={form.kosten} onChange={(v) => setForm({ ...form, kosten: Number(v) })} /></FCell>
        <FCell label="Erstattung GKV / Beihilfe" span={3}><UnitInput unit="€" value={fd.erstattetKasse ?? 0} onChange={(v) => setForm({ ...form, fachdaten: { ...fd, erstattetKasse: Number(v) } })} /></FCell>
        <FCell label="Erstattung Zusatzvers./PKV" span={3}><UnitInput unit="€" value={fd.erstattetZusatz ?? 0} onChange={(v) => setForm({ ...form, fachdaten: { ...fd, erstattetZusatz: Number(v) } })} /></FCell>
        <FCell label="Gesetzl. Rezept-/Zuzahlung" span={3}><UnitInput unit="€" value={form.zuzahlung} onChange={(v) => setForm({ ...form, zuzahlung: Number(v) })} /></FCell>

        <FCell label="Einreichungsstatus" span={4}>
          <select className="select" value={fd.einreichungsStatus || "Offen"} onChange={(e) => setForm({ ...form, fachdaten: { ...fd, einreichungsStatus: e.target.value } })}>
            {["Offen", "Bei Kasse eingereicht", "Bei Zusatzversicherung eingereicht", "Teilweise erstattet", "Erstattet", "Eigenanteil"].map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        </FCell>
        <div className="c-8">
          <label className="field-check" style={{ marginTop: 22 }}>
            <input type="checkbox" checked={fd.steuerRelevant !== false} onChange={(e) => setForm({ ...form, fachdaten: { ...fd, steuerRelevant: e.target.checked } })} />
            <span>Verbleibenden Eigenanteil (<strong>{fmtEur(eigenanteil)}</strong>) automatisch für § 33 EStG (außergewöhnliche Belastungen) in Steuerakte vormerken</span>
          </label>
        </div>

        <div className="c-12" style={{ padding: 12, background: "#f8fafc", border: "1px solid #cbd5e1", borderRadius: 4 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
            <strong>§ 62 SGB V Zuzahlungs-Belastungsgrenze prüfen (2 % Regelgrenze / 1 % Chroniker-Richtlinie)</strong>
            <div className="toolbar">
              <label style={{ fontSize: 12.5, display: "flex", alignItems: "center", gap: 5 }}>
                <input type="checkbox" checked={chronisch} onChange={(e) => setChronisch(e.target.checked)} /> Chronisch krank (1 %)
              </label>
              <button type="button" className="btn btn-sm btn-primary" onClick={() => api.gesundheitBelastungsgrenze({ personId: form.personId, chronisch, verheiratet: true, kinderAnzahl: 1 }).then(setBgRes)}>
                Belastungsgrenze berechnen
              </button>
            </div>
          </div>
          {bgRes && (
            <div style={{ marginTop: 8, fontSize: 12.5 }}>
              Belastungsgrenze ({bgRes.prozentsatz} %): <strong>{fmtEur(bgRes.belastungsgrenze)}</strong> · Geleistete Zuzahlungen: <strong>{fmtEur(bgRes.geleisteteZuzahlungen)}</strong> ·{" "}
              {bgRes.befreiungMoeglich ? <span style={{ color: "#065f46", fontWeight: 700 }}>Befreiung &amp; Erstattung von {fmtEur(bgRes.erstattungsanspruchKasse)} möglich!</span> : <span>Noch {fmtEur(bgRes.belastungsgrenze - bgRes.geleisteteZuzahlungen)} bis zur Befreiungsgrenze.</span>}
            </div>
          )}
        </div>
      </FormSection>
    </AkteWindowShell>
  );
}

function ZaehlerAkteWindow(props: AkteWindowProps) {
  const { standalone, recordId, personen, vertraege, defaultPersonId, onClose, onSaved, toast } = props;
  const [saving, setSaving] = useState(false);
  const [staged, setStaged] = useState<File[]>([]);
  const [neuDatum, setNeuDatum] = useState(new Date().toISOString().slice(0, 10));
  const [neuStand, setNeuStand] = useState("");
  const [neuNotiz, setNeuNotiz] = useState("");
  const enV = vertraege.filter((v) => v.typId === "Strom / Gas / Energie" || v.typId === "Mietvertrag");
  const [form, setForm] = useState<any>({
    titel: "", zaehlernummer: "", medium: "Strom", einheit: "kWh", raum: "Keller",
    arbeitspreis: 0.32, grundpreisMonat: 12.50, abschlag: 90, vertragId: enV[0]?.id || 0,
    personId: defaultPersonId || personen[0]?.id || 0, ablesungen: [], notizen: "",
  });

  useEffect(() => {
    if (recordId === "neu") return;
    api.extList("zaehler", 0).then((rows) => { const f = rows.find((x) => x.id === Number(recordId)); if (f) setForm({ ...f, ablesungen: [...(f.ablesungen || [])] }); });
  }, [recordId]);

  const save = async (closeAfter: boolean) => {
    setSaving(true);
    try {
      let id = recordId === "neu" ? 0 : Number(recordId);
      if (recordId === "neu") { const r = await api.extCreate("zaehler", form); id = r.id; await flushStagedEAkte("zaehler", id, staged); }
      else await api.extUpdate("zaehler", id, form);
      notifyDataChanged("zaehler"); onSaved(); toast("Zählerakte gespeichert", "ok");
      if (closeAfter) onClose();
    } catch (e: any) { toast(e.message, "err"); } finally { setSaving(false); }
  };

  return (
    <AkteWindowShell
      standalone={standalone} modul="zaehler" recordId={recordId}
      badge={form.zaehlernummer || "ZÄHLER"} title={form.titel || `Zählerakte (${form.medium})`}
      statusPill={<Pill label={`${form.medium} (${form.einheit})`} tone="info" />}
      facts={[
        { label: "Zählernummer", value: form.zaehlernummer || "–" },
        { label: "Aktueller Abschlag", value: `${fmtEur(form.abschlag)} / Monat` },
        { label: "Jahresprognose", value: form.auswertung?.jahresverbrauchPrognose ? `${form.auswertung.jahresverbrauchPrognose} ${form.einheit}` : "–" },
        { label: "Empfohlener Abschlag", value: form.auswertung?.empfohlenerAbschlag ? fmtEur(form.auswertung.empfohlenerAbschlag) : "–" },
      ]}
      eaktePane={<EAkteSplitPanel modul="zaehler" recordId={recordId} stagedFiles={staged} onStageFiles={setStaged} toast={toast} />}
      saving={saving} onSave={() => save(false)} onSaveAndClose={() => save(true)}
      onDelete={recordId === "neu" ? undefined : async () => { await api.extDelete("zaehler", Number(recordId)); notifyDataChanged("zaehler"); onSaved(); onClose(); }}
      onClose={onClose}
    >
      <FormSection title="Zähler-Stammdaten, Energie-/Mietvertrag & Tarifkonditionen">
        <FCell label="Bezeichnung *" span={5}><input className="input" value={form.titel} onChange={(e) => setForm({ ...form, titel: e.target.value })} placeholder="z. B. Hauptstromzähler Wohnung" /></FCell>
        <FCell label="Zählernummer" span={4}><input className="input mono" value={form.zaehlernummer} onChange={(e) => setForm({ ...form, zaehlernummer: e.target.value })} /></FCell>
        <FCell label="Medium" span={3}>
          <select className="select" value={form.medium} onChange={(e) => setForm({ ...form, medium: e.target.value, einheit: e.target.value === "Wasser" || e.target.value === "Gas" ? "m³" : "kWh" })}>
            {["Strom", "Gas", "Wasser", "Warmwasser", "Fernwärme", "Heizkostenverteiler"].map((m) => <option key={m} value={m}>{m}</option>)}
          </select>
        </FCell>

        <FCell label="Verknüpfter Energie- oder Mietvertrag *" span={6}>
          <select className="select" value={form.vertragId || 0} onChange={(e) => setForm({ ...form, vertragId: Number(e.target.value) })}>
            <option value={0}>– Vertrag auswählen –</option>
            {(enV.length ? enV : vertraege).map((v) => <option key={v.id} value={v.id}>{v.aktenNr} · {v.titel} ({v.partner})</option>)}
          </select>
        </FCell>
        <FCell label="Einbauort / Raum" span={6}><input className="input" value={form.raum || ""} onChange={(e) => setForm({ ...form, raum: e.target.value })} /></FCell>

        <FCell label={`Arbeitspreis (€ je ${form.einheit})`} span={4}><UnitInput unit={`€/${form.einheit}`} step="0.001" value={form.arbeitspreis} onChange={(v) => setForm({ ...form, arbeitspreis: Number(v) })} /></FCell>
        <FCell label="Grundpreis / Monat" span={4}><UnitInput unit="€" value={form.grundpreisMonat} onChange={(v) => setForm({ ...form, grundpreisMonat: Number(v) })} /></FCell>
        <FCell label="Aktueller Abschlag / Monat" span={4}><UnitInput unit="€" value={form.abschlag} onChange={(v) => setForm({ ...form, abschlag: Number(v) })} /></FCell>
      </FormSection>

      <FormSection title="Zählerstände & Ablesungs-Historie" subtitle="Zählerfoto rechts in die eAkte ziehen und Stand hier eintragen">
        <FCell label="Ablesedatum" span={3}><input className="input" type="date" value={neuDatum} onChange={(e) => setNeuDatum(e.target.value)} /></FCell>
        <FCell label={`Zählerstand (${form.einheit})`} span={4}><UnitInput unit={form.einheit} value={neuStand} onChange={setNeuStand} /></FCell>
        <FCell label="Ablesegrund / Notiz" span={5}>
          <div style={{ display: "flex", gap: 6 }}>
            <input className="input" value={neuNotiz} onChange={(e) => setNeuNotiz(e.target.value)} placeholder="Jahresablesung / Tarifwechsel" />
            <button type="button" className="btn btn-primary" onClick={() => {
              if (!neuStand) return;
              const next = [...(form.ablesungen || []), { datum: neuDatum, stand: Number(neuStand), ableseart: "Selbstablesung", notiz: neuNotiz }].sort((a, b) => String(a.datum).localeCompare(String(b.datum)));
              setForm({ ...form, ablesungen: next }); setNeuStand(""); setNeuNotiz("");
            }}>+ Stand</button>
          </div>
        </FCell>
        <div className="c-12">
          <table className="tbl">
            <thead><tr><th>Datum</th><th className="num">Stand ({form.einheit})</th><th className="num">Differenz</th><th>Notiz</th><th /></tr></thead>
            <tbody>
              {(form.ablesungen || []).map((a: any, idx: number) => {
                const prev = idx > 0 ? form.ablesungen[idx - 1] : null;
                const diff = prev ? +(Number(a.stand) - Number(prev.stand)).toFixed(2) : null;
                return (
                  <tr key={idx}>
                    <td>{fmtDate(a.datum)}</td>
                    <td className="num mono"><strong>{a.stand}</strong></td>
                    <td className="num">{diff !== null ? `+${diff} ${form.einheit}` : "Startwert"}</td>
                    <td>{a.notiz || "–"}</td>
                    <td className="num"><button type="button" className="btn-link" style={{ color: "#991b1b" }} onClick={() => setForm({ ...form, ablesungen: form.ablesungen.filter((_: any, i: number) => i !== idx) })}>Entfernen</button></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </FormSection>
    </AkteWindowShell>
  );
}

function NebenkostenAkteWindow(props: AkteWindowProps) {
  const { standalone, recordId, personen, vertraege, leistungen, defaultPersonId, onClose, onSaved, onNavMain, toast } = props;
  const [saving, setSaving] = useState(false);
  const [staged, setStaged] = useState<File[]>([]);
  const mietV = vertraege.filter((v) => v.typId === "Mietvertrag");
  const [form, setForm] = useState<any>({
    titel: "", zeitraumVon: "2025-01-01", zeitraumBis: "2025-12-31", wohnflaeche: mietV[0]?.zusatzdaten?.wohnflaeche || 70,
    gesamtkosten: 0, vorauszahlungen: 0, ergebnis: 0, neuerAbschlag: 0, status: "In Prüfung",
    vertragId: mietV[0]?.id || 0, personId: defaultPersonId || personen[0]?.id || 0,
    fachdaten: { zugangAm: "" }, positionen: [], notizen: "",
  });

  useEffect(() => {
    if (recordId === "neu") return;
    api.extList("nebenkosten", 0).then((rows) => {
      const f = rows.find((x) => x.id === Number(recordId));
      if (f) setForm({ ...f, fachdaten: { ...(f.fachdaten || {}) }, positionen: [...(f.positionen || [])] });
    });
  }, [recordId]);

  const save = async (closeAfter: boolean) => {
    setSaving(true);
    try {
      let id = recordId === "neu" ? 0 : Number(recordId);
      if (recordId === "neu") { const r = await api.extCreate("nebenkosten", form); id = r.id; await flushStagedEAkte("nebenkosten", id, staged); }
      else await api.extUpdate("nebenkosten", id, form);
      notifyDataChanged("nebenkosten"); onSaved(); toast("Nebenkostenakte gespeichert", "ok");
      if (closeAfter) onClose();
    } catch (e: any) { toast(e.message, "err"); } finally { setSaving(false); }
  };

  const pr = form.pruefung;
  const sum35a = (form.positionen || []).reduce((a: number, p: any) => a + Number(p.anteil35a || 0), 0);

  return (
    <AkteWindowShell
      standalone={standalone} modul="nebenkosten" recordId={recordId}
      badge="BETRKV" title={form.titel || "Betriebs- & Heizkostenabrechnung prüfen"}
      statusPill={<Pill label={form.status} />}
      facts={[
        { label: "Abrechnungszeitraum", value: `${fmtDate(form.zeitraumVon)} – ${fmtDate(form.zeitraumBis)}` },
        { label: "Gesamtkosten", value: fmtEur(form.gesamtkosten) },
        { label: "Saldo (+ Nachzahlung / − Guthaben)", value: fmtEur(form.ergebnis) },
        { label: "§ 35a EStG Steueranteil", value: `${fmtEur(sum35a)} (20 % = ${fmtEur(sum35a * 0.2)})` },
      ]}
      eaktePane={<EAkteSplitPanel modul="nebenkosten" recordId={recordId} stagedFiles={staged} onStageFiles={setStaged} toast={toast} />}
      saving={saving} onSave={() => save(false)} onSaveAndClose={() => save(true)}
      onDelete={recordId === "neu" ? undefined : async () => { await api.extDelete("nebenkosten", Number(recordId)); notifyDataChanged("nebenkosten"); onSaved(); onClose(); }}
      onClose={onClose}
      extraFooter={recordId !== "neu" && (
        <>
          <button type="button" className="btn btn-sm" onClick={() => {
            openInSchreiben({
              betreff: `Widerspruch & Antrag auf Belegeinsicht (§ 259 BGB) – ${form.titel}`,
              text: `Sehr geehrte Damen und Herren,\n\ngegen die Betriebskostenabrechnung für den Zeitraum ${fmtDate(form.zeitraumVon)} bis ${fmtDate(form.zeitraumBis)} erhebe ich fristgerecht Einwendungen gem. § 556 Abs. 3 BGB und bitte um Übersendung bzw. Einsichtnahme in sämtliche Einzelbelege und Verträge (§ 259 BGB).\n\nBis zur vollständigen Belegprüfung mache ich von meinem Zurückbehaltungsrecht gem. § 273 BGB Gebrauch.\n\nMit freundlichen Grüßen`,
              vertragId: form.vertragId || 0,
            }, onNavMain);
            if (!standalone) onClose();
          }}>Widerspruch &amp; Belegeinsicht (§ 259 BGB)</button>
          {leistungen.length > 0 && Number(form.ergebnis) > 0 && (
            <button type="button" className="btn btn-sm btn-win" onClick={async () => {
              const r = await api.nebenkostenAnLeistungsakte(Number(recordId), leistungen[0].id);
              notifyDataChanged("leistungen");
              toast(`Nachzahlung als § 22 SGB II-Antrag (${r.svNr}) an Fallakte übergeben`, "ok");
            }}>Nachzahlung an Fallakte (§ 22 SGB II) übergeben</button>
          )}
        </>
      )}
    >
      {!!pr?.warnungen?.length && (
        <div className="banner banner-err">
          <strong>Mietrechtliche Prüfwarnung (§ 556 BGB / § 2 BetrKV):</strong>
          <ul style={{ margin: "4px 0 0", paddingLeft: 18 }}>{pr.warnungen.map((w: string, i: number) => <li key={i}>{w}</li>)}</ul>
        </div>
      )}

      <FormSection title="Abrechnungskopf, Mietvertrag & § 556 Abs. 3 BGB Ausschlussfrist">
        <FCell label="Bezeichnung *" span={5}><input className="input" value={form.titel} onChange={(e) => setForm({ ...form, titel: e.target.value })} placeholder="z. B. Betriebskostenabrechnung 2025" /></FCell>
        <FCell label="Verknüpfter Mietvertrag *" span={4}>
          <select className="select" value={form.vertragId || 0} onChange={(e) => setForm({ ...form, vertragId: Number(e.target.value) })}>
            <option value={0}>– Mietvertrag wählen –</option>
            {(mietV.length ? mietV : vertraege).map((v) => <option key={v.id} value={v.id}>{v.aktenNr} · {v.titel}</option>)}
          </select>
        </FCell>
        <FCell label="Prüfstatus" span={3}>
          <select className="select" value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value })}>
            {["In Prüfung", "Geprüft & Freigegeben", "Widerspruch / Belegeinsicht", "Verfristet (§ 556 Abs. 3 BGB)", "Ausgeglichen"].map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        </FCell>

        <FCell label="Zeitraum von" span={3}><input className="input" type="date" value={form.zeitraumVon || ""} onChange={(e) => setForm({ ...form, zeitraumVon: e.target.value })} /></FCell>
        <FCell label="Zeitraum bis" span={3}><input className="input" type="date" value={form.zeitraumBis || ""} onChange={(e) => setForm({ ...form, zeitraumBis: e.target.value })} /></FCell>
        <FCell label="Zugang beim Mieter am (§ 556 III)" span={3}><input className="input" type="date" value={form.fachdaten?.zugangAm || ""} onChange={(e) => setForm({ ...form, fachdaten: { ...(form.fachdaten || {}), zugangAm: e.target.value } })} /></FCell>
        <FCell label="Abgerechnete Wohnfläche" span={3}><UnitInput unit="m²" value={form.wohnflaeche} onChange={(v) => setForm({ ...form, wohnflaeche: Number(v) })} /></FCell>

        <FCell label="Gesamtkosten Mieteranteil" span={3}><UnitInput unit="€" value={form.gesamtkosten} onChange={(v) => setForm({ ...form, gesamtkosten: Number(v), ergebnis: +(Number(v) - Number(form.vorauszahlungen || 0)).toFixed(2) })} /></FCell>
        <FCell label="Geleistete Vorauszahlungen" span={3}><UnitInput unit="€" value={form.vorauszahlungen} onChange={(v) => setForm({ ...form, vorauszahlungen: Number(v), ergebnis: +(Number(form.gesamtkosten || 0) - Number(v)).toFixed(2) })} /></FCell>
        <FCell label="Saldo (+ Nachz. / − Guthaben)" span={3}><UnitInput unit="€" value={form.ergebnis} onChange={(v) => setForm({ ...form, ergebnis: Number(v) })} /></FCell>
        <FCell label="Neuer Vorauszahlungs-Abschlag" span={3}><UnitInput unit="€" value={form.neuerAbschlag} onChange={(v) => setForm({ ...form, neuerAbschlag: Number(v) })} /></FCell>
      </FormSection>

      <FormSection
        title="Einzelpositionen nach § 2 BetrKV & § 35a EStG-Ausweis"
        subtitle="Nicht umlagefähige Posten (Verwaltung, Instandhaltung, Bankgebühren) werden automatisch erkannt"
        right={<button type="button" className="btn btn-sm btn-primary" onClick={() => setForm({ ...form, positionen: [...(form.positionen || []), { bezeichnung: "Heizung (§ 2 Nr. 4 BetrKV)", verteilerschluessel: "70/30", anteil: 0, anteil35a: 0, umlagefaehig: true }] })}>+ Position hinzufügen</button>}
      >
        <div className="c-12">
          <table className="tbl">
            <thead><tr><th>Kostenart (§ 2 BetrKV)</th><th>Umlageschlüssel</th><th className="num">Mieteranteil (€)</th><th className="num">davon § 35a EStG (€)</th><th>Umlagefähig?</th><th /></tr></thead>
            <tbody>
              {(form.positionen || []).map((pos: any, idx: number) => (
                <tr key={idx}>
                  <td><input className="input" value={pos.bezeichnung || ""} onChange={(e) => { const n = [...form.positionen]; n[idx] = { ...pos, bezeichnung: e.target.value }; setForm({ ...form, positionen: n }); }} /></td>
                  <td><input className="input" value={pos.verteilerschluessel || ""} onChange={(e) => { const n = [...form.positionen]; n[idx] = { ...pos, verteilerschluessel: e.target.value }; setForm({ ...form, positionen: n }); }} /></td>
                  <td style={{ width: 140 }}><input className="input num" type="number" step="0.01" value={pos.anteil ?? 0} onChange={(e) => { const n = [...form.positionen]; n[idx] = { ...pos, anteil: Number(e.target.value) }; setForm({ ...form, positionen: n }); }} /></td>
                  <td style={{ width: 140 }}><input className="input num" type="number" step="0.01" value={pos.anteil35a ?? 0} onChange={(e) => { const n = [...form.positionen]; n[idx] = { ...pos, anteil35a: Number(e.target.value) }; setForm({ ...form, positionen: n }); }} /></td>
                  <td><input type="checkbox" checked={pos.umlagefaehig !== false} onChange={(e) => { const n = [...form.positionen]; n[idx] = { ...pos, umlagefaehig: e.target.checked }; setForm({ ...form, positionen: n }); }} /></td>
                  <td><button type="button" className="btn-link" style={{ color: "#991b1b" }} onClick={() => setForm({ ...form, positionen: form.positionen.filter((_: any, i: number) => i !== idx) })}>✕</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </FormSection>
    </AkteWindowShell>
  );
}

/* ==========================================================================
   5. PROSOZ / COLIBRI / A2LL FALLAKTEN-ARBEITSFENSTER + SOZIAL-eAKTE
   ========================================================================== */
function FallakteProsozWindow(props: AkteWindowProps) {
  const { standalone, recordId, meta, personen, beteiligte, vertraege, defaultPersonId, onClose, onSaved, toast } = props;
  const [tab, setTab] = useState<"kopf" | "bogen" | "bg" | "kdu" | "mitwirkung" | "schreiben">("kopf");
  const [saving, setSaving] = useState(false);
  const [staged, setStaged] = useState<File[]>([]);
  const [wp, setWp] = useState<any>(null);
  const [fbBrutto, setFbBrutto] = useState("1450");
  const [fbNetto, setFbNetto] = useState("1140");
  const [fbKind, setFbKind] = useState(true);
  const [fbRes, setFbRes] = useState<any>(null);
  const [msArt, setMsArt] = useState("widerspruch");
  const [msOut, setMsOut] = useState<any>(null);

  const [form, setForm] = useState<any>({
    titel: "", leistungsart: "Bürgergeld (§ 19 SGB II)", rechtsgebiet: "SGB II",
    behoerde: "Jobcenter", aktenzeichen: "", status: "Antrag gestellt",
    antragAm: new Date().toISOString().slice(0, 10), bwzVon: "", bwzBis: "",
    betragMonat: 0, prioritaet: "Normal", personId: defaultPersonId || personen[0]?.id || 0,
    mietvertragId: 0, notizen: "",
    fachdaten: {
      bgNummer: "", kundennummer: "", team: "", sachbearbeiter: "", durchwahl: "",
      zahltagZyklus: "Monatsletzter im Voraus",
      kdu: { wohnflaeche: 0, personenAnzahl: 1, mietstufe: "Mietstufe IV", kaltmiete: 0, nebenkosten: 0, heizkosten: 0, anerkanntGesamt: 0, mietobergrenze: 0, karenzzeitBis: "", warmwasserDezentral: false },
      antraege: [], aufrechnungen: [],
    },
  });

  const loadWp = (id: number) => {
    api.leistungArbeitsplatz(id).then((res) => {
      setWp(res);
      const a = res.akte;
      setForm({
        ...a,
        fachdaten: {
          bgNummer: "", kundennummer: "", team: "", sachbearbeiter: "", durchwahl: "", zahltagZyklus: "Monatsletzter im Voraus",
          ...(a.fachdaten || {}),
          kdu: { wohnflaeche: 0, personenAnzahl: 1, mietstufe: "Mietstufe IV", kaltmiete: 0, nebenkosten: 0, heizkosten: 0, anerkanntGesamt: 0, mietobergrenze: 0, karenzzeitBis: "", warmwasserDezentral: false, ...((a.fachdaten || {}).kdu || {}) },
          antraege: [...((a.fachdaten || {}).antraege || [])],
          aufrechnungen: [...((a.fachdaten || {}).aufrechnungen || [])],
        },
      });
    }).catch((e) => toast(e.message, "err"));
  };

  useEffect(() => {
    if (recordId !== "neu") loadWp(Number(recordId));
  }, [recordId]);

  const save = async (closeAfter: boolean) => {
    if (!form.titel?.trim()) { toast("Bitte Bezeichnung der Fallakte eingeben.", "err"); return; }
    setSaving(true);
    try {
      let id = recordId === "neu" ? 0 : Number(recordId);
      if (recordId === "neu") {
        const r = await api.createLeistung(form);
        id = r.id;
        await api.updateLeistungFachdaten(id, { fachdaten: form.fachdaten, mietvertragId: form.mietvertragId, notizen: form.notizen });
        await flushStagedEAkte("leistungen", id, staged);
      } else {
        await api.updateLeistung(id, form);
        await api.updateLeistungFachdaten(id, { fachdaten: form.fachdaten, mietvertragId: form.mietvertragId, notizen: form.notizen });
      }
      notifyDataChanged("leistungen"); onSaved(); toast("Fallakte gespeichert", "ok");
      if (closeAfter) onClose(); else if (id) loadWp(id);
    } catch (e: any) { toast(e.message, "err"); } finally { setSaving(false); }
  };

  const bogen = wp?.berechnungsbogen;
  const kdu = form.fachdaten?.kdu || {};
  const setKdu = (k: string, v: any) => setForm((f: any) => ({ ...f, fachdaten: { ...f.fachdaten, kdu: { ...(f.fachdaten?.kdu || {}), [k]: v } } }));

  return (
    <AkteWindowShell
      standalone={standalone} modul="leistungen" recordId={recordId}
      badge={recordId === "neu" ? "NEUE FALLAKTE" : (form.aktenNr || `F-${recordId}`)}
      title={`${form.rechtsgebiet} · ${form.titel || "Neue Sozialleistungs-Fallakte"}`}
      statusPill={<Pill label={form.status} />}
      facts={[
        { label: "Leistungsträger", value: form.behoerde || "–" },
        { label: "BG-Nr. / Aktenzeichen", value: form.fachdaten?.bgNummer || form.aktenzeichen || "–" },
        { label: "Bewilligungszeitraum (BWZ)", value: `${fmtDate(form.bwzVon)} – ${fmtDate(form.bwzBis)}` },
        { label: "Bescheid-Zahlbetrag", value: fmtEur(form.betragMonat) },
        { label: "Errechneter Soll-Anspruch", value: bogen ? fmtEur(bogen.errechneterAnspruchMonat) : "–" },
      ]}
      eaktePane={<EAkteSplitPanel modul="leistungen" recordId={recordId} stagedFiles={staged} onStageFiles={setStaged} toast={toast} />}
      saving={saving} onSave={() => save(false)} onSaveAndClose={() => save(true)}
      onDelete={recordId === "neu" ? undefined : async () => { await api.deleteLeistung(Number(recordId)); notifyDataChanged("leistungen"); onSaved(); onClose(); }}
      onClose={onClose}
    >
      {!!bogen?.pruefhinweise?.length && (
        <div className="banner banner-warn">
          <strong>Fachprüfung (PROSOZ/A2LL-Gegenrechnung):</strong>
          <ul style={{ margin: "4px 0 0", paddingLeft: 18 }}>{bogen.pruefhinweise.map((h: string, i: number) => <li key={i}>{h}</li>)}</ul>
        </div>
      )}

      <SubTabs
        active={tab}
        onChange={(id) => setTab(id as any)}
        tabs={[
          { id: "kopf", label: "1. Aktenkopf & Behörde" },
          ...(recordId !== "neu" ? [
            { id: "bogen", label: "2. Berechnungsbogen & Bescheide", badge: wp?.bescheide?.length || 0 },
            { id: "bg", label: "3. BG & § 11b Freibetrag", badge: wp?.bgMitglieder?.length || 0 },
          ] : []),
          { id: "kdu", label: "4. KdU & Heizung (§ 22)" },
          ...(recordId !== "neu" ? [
            { id: "mitwirkung", label: "5. Anträge, § 60 SGB I & § 43 Aufrechnung" },
            { id: "schreiben", label: "6. Rechtsbehelfe & Musterschreiben", badge: wp?.rechtsbehelfe?.length || 0 },
          ] : []),
        ]}
      />

      {tab === "kopf" && (
        <>
          <FormSection title="Aktenkopf, Rechtskreis & Zuständiges Team (PROSOZ / ALLEGRO-Struktur)">
            <FCell label="Rechtskreis (SGB)" span={3}>
              <select className="select" value={form.rechtsgebiet} onChange={(e) => setForm({ ...form, rechtsgebiet: e.target.value })}>
                {["SGB II", "SGB XII", "WoGG (Wohngeld)", "BKGG (Kinderzuschlag)", "BEEG (Elterngeld)", "SGB III (ALG I)", "SGB V (Krankengeld)", "SGB VI (Rente)", "SGB IX (Schwerbehinderung)", "BAföG"].map((r) => <option key={r} value={r}>{r}</option>)}
              </select>
            </FCell>
            <FCell label="Leistungsart" span={4}>
              <input className="input" list="la-arten" value={form.leistungsart} onChange={(e) => setForm({ ...form, leistungsart: e.target.value })} />
              <datalist id="la-arten">{(meta.rules?.leistungsarten || []).map((l) => <option key={l} value={l} />)}</datalist>
            </FCell>
            <FCell label="Verfahrensstatus" span={3}>
              <select className="select" value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value })}>
                {["Antrag gestellt", "In Prüfung", "Nachforderung offen", "Bewilligt", "Teilbewilligt", "Abgelehnt", "Widerspruch", "Klage", "Abgeschlossen"].map((s) => <option key={s} value={s}>{s}</option>)}
              </select>
            </FCell>
            <FCell label="Dringlichkeit" span={2}>
              <select className="select" value={form.prioritaet || "Normal"} onChange={(e) => setForm({ ...form, prioritaet: e.target.value })}>
                {["Niedrig", "Normal", "Hoch", "Kritisch"].map((p) => <option key={p} value={p}>{p}</option>)}
              </select>
            </FCell>

            <FCell label="Aktenbezeichnung *" span={8}><input className="input" value={form.titel} onChange={(e) => setForm({ ...form, titel: e.target.value })} placeholder="z. B. Bürgergeld Hauptbewilligung / Wohngeldantrag" /></FCell>
            <FCell label="Antragsteller/in (Hauptperson)" span={4}>
              <select className="select" value={form.personId || 0} onChange={(e) => setForm({ ...form, personId: Number(e.target.value) })}>
                {personen.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            </FCell>

            <FCell label="Leistungsträger / Behörde" span={5}>
              <input className="input" list="jc-dl" value={form.behoerde || ""} onChange={(e) => setForm({ ...form, behoerde: e.target.value })} />
              <datalist id="jc-dl">{beteiligte.map((b) => <option key={b.id} value={b.name} />)}</datalist>
            </FCell>
            <FCell label="BG-Nummer / Aktenzeichen" span={4}><input className="input mono" value={form.aktenzeichen || ""} onChange={(e) => setForm({ ...form, aktenzeichen: e.target.value })} /></FCell>
            <FCell label="Kundennummer (BA)" span={3}><input className="input mono" value={form.fachdaten?.kundennummer || ""} onChange={(e) => setForm({ ...form, fachdaten: { ...form.fachdaten, kundennummer: e.target.value } })} /></FCell>

            <FCell label="Fachteam / Dienststelle" span={5}><input className="input" value={form.fachdaten?.team || ""} onChange={(e) => setForm({ ...form, fachdaten: { ...form.fachdaten, team: e.target.value } })} placeholder="z. B. Team 412 – Leistungsgewährung" /></FCell>
            <FCell label="Sachbearbeiter/in" span={4}><input className="input" value={form.fachdaten?.sachbearbeiter || ""} onChange={(e) => setForm({ ...form, fachdaten: { ...form.fachdaten, sachbearbeiter: e.target.value } })} /></FCell>
            <FCell label="Durchwahl / Fax" span={3}><input className="input" value={form.fachdaten?.durchwahl || ""} onChange={(e) => setForm({ ...form, fachdaten: { ...form.fachdaten, durchwahl: e.target.value } })} /></FCell>
          </FormSection>

          <FormSection title="Antragsdatum, Bewilligungszeitraum (BWZ) & Laufender Zahlbetrag">
            <FCell label="Antrag gestellt am (§ 88 SGG Start)" span={3}><input className="input" type="date" value={form.antragAm || ""} onChange={(e) => setForm({ ...form, antragAm: e.target.value })} /></FCell>
            <FCell label="BWZ Beginn" span={3}><input className="input" type="date" value={form.bwzVon || ""} onChange={(e) => setForm({ ...form, bwzVon: e.target.value })} /></FCell>
            <FCell label="BWZ Ende (WBA-Überwachung)" span={3}><input className="input" type="date" value={form.bwzBis || ""} onChange={(e) => setForm({ ...form, bwzBis: e.target.value })} /></FCell>
            <FCell label="Bewilligter Zahlbetrag / Monat" span={3}><UnitInput unit="€" value={form.betragMonat} onChange={(v) => setForm({ ...form, betragMonat: Number(v) })} /></FCell>
            <FCell label="Sachverhalts- & Strategie-Notizen" span={12}><textarea className="textarea" value={form.notizen || ""} onChange={(e) => setForm({ ...form, notizen: e.target.value })} /></FCell>
          </FormSection>
        </>
      )}

      {tab === "bogen" && bogen && (
        <>
          <div className="kpi-grid">
            <Kpi label="Regel- & Mehrbedarfe BG" value={fmtEur((bogen.regelbedarfSumme || 0) + (bogen.mehrbedarfSumme || 0))} hint="§§ 20, 21 SGB II" />
            <Kpi label="Anerkannte KdU & Heizung" value={fmtEur(bogen.kdu?.anerkanntGesamt || 0)} hint={`Tatsächlich: ${fmtEur(bogen.kdu?.warmmieteTatsaechlich || 0)}`} tone={bogen.kdu?.kduLueckeMonat > 0 ? "err" : "ok"} />
            <Kpi label="Anrechenbares Einkommen" value={fmtEur(bogen.anrechenbaresEinkommenSumme)} hint="Nach § 11b SGB II Freibeträgen" />
            <Kpi label="Errechneter Soll-Anspruch" value={fmtEur(bogen.errechneterAnspruchMonat)} hint={`Bescheid: ${fmtEur(form.betragMonat)}`} tone="ok" />
          </div>

          <FormSection
            title="Ergangene Bescheide zu dieser Fallakte"
            right={<button type="button" className="btn btn-sm btn-primary" onClick={() => openAkteFenster("bescheide", "neu")}>+ Neuen Bescheid erfassen ↗</button>}
          >
            <div className="c-12">
              <table className="tbl">
                <thead><tr><th>Bescheiddatum</th><th>Bescheidart</th><th>BWZ</th><th>§ 41a vorl.?</th><th className="num">Monatsbetrag</th><th>Fristende</th><th /></tr></thead>
                <tbody>
                  {(wp?.bescheide || []).map((b: any) => (
                    <tr key={b.id} className="clickable" onDoubleClick={() => openAkteFenster("bescheide", b.id)}>
                      <td>{fmtDate(b.bescheiddatum)}</td>
                      <td><strong>{b.titel}</strong></td>
                      <td>{fmtDate(b.bwzVon)} – {fmtDate(b.bwzBis)}</td>
                      <td>{b.vorlaeufig ? <Pill label="§ 41a Vorläufig" tone="warn" /> : "Endgültig"}</td>
                      <td className="num">{fmtEur(b.betragMonat)}</td>
                      <td>{fmtDate(b.rechtsbehelfsfristAm)}</td>
                      <td className="num"><button type="button" className="btn btn-sm" onClick={() => openAkteFenster("bescheide", b.id)}>Öffnen ↗</button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </FormSection>
        </>
      )}

      {tab === "bg" && (
        <>
          <FormSection
            title="Mitglieder der Bedarfsgemeinschaft (§ 7 Abs. 3 SGB II)"
            right={<button type="button" className="btn btn-sm btn-primary" onClick={() => openAkteFenster("bg-mitglieder", "neu")}>+ BG-Mitglied anlegen ↗</button>}
          >
            <div className="c-12">
              <table className="tbl">
                <thead><tr><th>Name</th><th>Rolle / RBS</th><th className="num">Brutto</th><th className="num">Netto</th><th className="num">Sonst. Eink.</th><th className="num">Mehrbedarf (§ 21)</th><th /></tr></thead>
                <tbody>
                  {(wp?.bgMitglieder || []).map((m: any) => (
                    <tr key={m.id}>
                      <td><strong>{m.titel}</strong></td>
                      <td><Pill label={m.rolle} /></td>
                      <td className="num">{fmtEur(m.brutto)}</td>
                      <td className="num">{fmtEur(m.netto)}</td>
                      <td className="num">{fmtEur(m.sonstEinkommen)}</td>
                      <td className="num">{fmtEur(m.mehrbedarf)}</td>
                      <td className="num"><button type="button" className="btn btn-sm" onClick={() => openAkteFenster("bg-mitglieder", m.id)}>Bearbeiten ↗</button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </FormSection>

          <FormSection title="Interaktiver § 11b SGB II Erwerbstätigen-Freibetragsrechner">
            <FCell label="Bruttoerwerbseinkommen" span={3}><UnitInput unit="€" value={fbBrutto} onChange={setFbBrutto} /></FCell>
            <FCell label="Nettoerwerbseinkommen" span={3}><UnitInput unit="€" value={fbNetto} onChange={setFbNetto} /></FCell>
            <div className="c-3"><label className="field-check" style={{ marginTop: 22 }}><input type="checkbox" checked={fbKind} onChange={(e) => setFbKind(e.target.checked)} /><span>Minderj. Kind in BG (Cap 1.500 €)</span></label></div>
            <div className="c-3" style={{ paddingTop: 22 }}>
              <button type="button" className="btn btn-primary" onClick={() => api.freibetragRechner({ brutto: fbBrutto, netto: fbNetto, hatKind: fbKind }).then(setFbRes)}>§ 11b Freibetrag berechnen</button>
            </div>
            {fbRes && (
              <div className="c-12 banner banner-ok" style={{ marginBottom: 0 }}>
                Grundfreibetrag: <strong>{fmtEur(fbRes.grundfreibetrag)}</strong> + Stufe 20%: <strong>{fmtEur(fbRes.stufe1_20p)}</strong> + Stufe 30%: <strong>{fmtEur(fbRes.stufe2_30p)}</strong> + Stufe 10%: <strong>{fmtEur(fbRes.stufe3_10p)}</strong> ={" "}
                Gesamtfreibetrag: <strong>{fmtEur(fbRes.freibetragGesamt)}</strong> → Anrechenbares Einkommen: <strong>{fmtEur(fbRes.anrechenbaresEinkommen)}</strong>
              </div>
            )}
          </FormSection>
        </>
      )}

      {tab === "kdu" && (
        <FormSection
          title="Kosten der Unterkunft & Heizung (§ 22 SGB II / WoGG)"
          subtitle="Deckungslücken zwischen tatsächlicher Warmmiete und anerkannten KdU sofort sichtbar"
          right={vertraege.some((v) => v.typId === "Mietvertrag") && (
            <button type="button" className="btn btn-sm btn-win" onClick={() => {
              const mv = vertraege.find((v) => v.typId === "Mietvertrag")!;
              const zd = mv.zusatzdaten || {};
              setForm((f: any) => ({
                ...f, mietvertragId: mv.id,
                fachdaten: {
                  ...f.fachdaten,
                  kdu: {
                    ...kdu,
                    wohnflaeche: Number(zd.wohnflaeche || kdu.wohnflaeche || 0),
                    kaltmiete: Number(zd.kaltmiete || mv.betrag || 0),
                    nebenkosten: Number(zd.nebenkosten || 0),
                    heizkosten: Number(zd.heizkosten || 0),
                  },
                },
              }));
              toast("Mietwerte aus Mietvertrag übernommen", "ok");
            }}>1-Klick Werte aus Mietvertrag übernehmen</button>
          )}
        >
          <FCell label="Grundmiete (Kaltmiete)" span={3}><UnitInput unit="€" value={kdu.kaltmiete ?? 0} onChange={(v) => setKdu("kaltmiete", Number(v))} /></FCell>
          <FCell label="Kalte Betriebskosten" span={3}><UnitInput unit="€" value={kdu.nebenkosten ?? 0} onChange={(v) => setKdu("nebenkosten", Number(v))} /></FCell>
          <FCell label="Heizkosten" span={3}><UnitInput unit="€" value={kdu.heizkosten ?? 0} onChange={(v) => setKdu("heizkosten", Number(v))} /></FCell>
          <FCell label="Vom Träger anerkannte KdU gesamt" span={3}><UnitInput unit="€" value={kdu.anerkanntGesamt ?? 0} onChange={(v) => setKdu("anerkanntGesamt", Number(v))} /></FCell>

          <FCell label="Wohnfläche" span={3}><UnitInput unit="m²" value={kdu.wohnflaeche ?? 0} onChange={(v) => setKdu("wohnflaeche", Number(v))} /></FCell>
          <FCell label="Kommunale Mietobergrenze (Bruttokalt)" span={3}><UnitInput unit="€" value={kdu.mietobergrenze ?? 0} onChange={(v) => setKdu("mietobergrenze", Number(v))} /></FCell>
          <FCell label="Mietstufe (WoGG)" span={3}><input className="input" value={kdu.mietstufe || ""} onChange={(e) => setKdu("mietstufe", e.target.value)} /></FCell>
          <FCell label="Karenzzeit Ende (§ 22 I S. 2)" span={3}><input className="input" type="date" value={kdu.karenzzeitBis || ""} onChange={(e) => setKdu("karenzzeitBis", e.target.value)} /></FCell>

          <div className="c-12">
            <label className="field-check">
              <input type="checkbox" checked={!!kdu.warmwasserDezentral} onChange={(e) => setKdu("warmwasserDezentral", e.target.checked)} />
              <span>Dezentrale Warmwassererzeugung (Durchlauferhitzer / Gastherme → Anspruch auf Mehrbedarf nach § 21 Abs. 7 SGB II!)</span>
            </label>
          </div>
        </FormSection>
      )}

      {tab === "mitwirkung" && (
        <>
          <FormSection
            title="Mitwirkungspflichten & Nachweis-Checkliste (§§ 60–66 SGB I)"
            right={<button type="button" className="btn btn-sm btn-primary" onClick={() => openAkteFenster("checkliste", "neu")}>+ Nachweispunkt ↗</button>}
          >
            <div className="c-12">
              <table className="tbl">
                <thead><tr><th>Angeforderter Nachweis</th><th>Gruppe</th><th>Pflicht</th><th>Status</th><th>Eingereicht am</th><th /></tr></thead>
                <tbody>
                  {(wp?.checkliste || []).map((c: any) => (
                    <tr key={c.id}>
                      <td><strong>{c.titel}</strong></td><td>{c.gruppe}</td><td>{c.pflicht}</td>
                      <td><Pill label={c.status} /></td><td>{fmtDate(c.eingereichtAm)}</td>
                      <td className="num"><button type="button" className="btn btn-sm" onClick={() => openAkteFenster("checkliste", c.id)}>Bearbeiten ↗</button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </FormSection>

          <FormSection
            title="Anhörungen (§ 24 SGB X), Leistungsminderungen (§ 31) & Aufrechnungen (§§ 42a, 43 SGB II)"
            right={<button type="button" className="btn btn-sm btn-primary" onClick={() => openAkteFenster("anhoerungen-sanktionen", "neu")}>+ Anhörung / Minderung ↗</button>}
          >
            <div className="c-12">
              <table className="tbl">
                <thead><tr><th>Vorgang</th><th>Typ</th><th>Frist bis</th><th className="num">Betrag</th><th>Status</th><th /></tr></thead>
                <tbody>
                  {(wp?.anhoerungen || []).map((a: any) => (
                    <tr key={a.id}>
                      <td><strong>{a.titel}</strong></td><td><Pill label={a.typ} /></td><td>{fmtDate(a.fristBis)}</td>
                      <td className="num">{fmtEur(a.betrag)}</td><td><Pill label={a.status} /></td>
                      <td className="num"><button type="button" className="btn btn-sm" onClick={() => openAkteFenster("anhoerungen-sanktionen", a.id)}>Bearbeiten ↗</button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </FormSection>
        </>
      )}

      {tab === "schreiben" && (
        <FormSection title="Sozialrechtlicher Musterschreiben-Generator (SGG / SGB X / SGB II)">
          <FCell label="Rechtsbehelf / Antragsvorlage" span={8}>
            <select className="select" value={msArt} onChange={(e) => setMsArt(e.target.value)}>
              <option value="widerspruch">Widerspruch gegen Bescheid (§ 84 SGG – fristwahrend mit Akteneinsicht)</option>
              <option value="ueberpruefung_44">Überprüfungsantrag nach § 44 SGB X (bestandskräftige Bescheide rückwirkend prüfen)</option>
              <option value="untaetigkeit_88">Untätigkeitsklage / Mahnung nach § 88 SGG (nach 6 Mon. Antrag / 3 Mon. Widerspruch)</option>
              <option value="eilantrag_86b">Antrag auf einstweiligen Rechtsschutz beim Sozialgericht (§ 86b Abs. 2 SGG)</option>
              <option value="endgueltige_festsetzung_41a">Antrag auf endgültige Festsetzung & Nachzahlung (§ 41a Abs. 3/4 SGB II)</option>
              <option value="akteneinsicht_25">Antrag auf vollständige elektronische Akteneinsicht (§ 25 SGB X)</option>
              <option value="kdu_nebenkosten">Antrag auf Übernahme einer Betriebskostennachzahlung (§ 22 Abs. 1 SGB II)</option>
            </select>
          </FCell>
          <div className="c-4" style={{ paddingTop: 22 }}>
            <button type="button" className="btn btn-primary" onClick={async () => {
              const r = await api.leistungMusterschreiben(Number(recordId), { art: msArt, imJournalSpeichern: true });
              setMsOut(r);
              toast(`Entwurf erzeugt & in eAkte/Journal (${r.svNr}) abgelegt`, "ok");
            }}>Schreiben generieren &amp; zur eAkte nehmen</button>
          </div>
          {msOut && (
            <div className="c-12">
              <div style={{ fontWeight: 700, marginBottom: 4 }}>{msOut.betreff}</div>
              <textarea className="textarea mono" style={{ minHeight: 220 }} value={msOut.text} onChange={(e) => setMsOut({ ...msOut, text: e.target.value })} />
            </div>
          )}
        </FormSection>
      )}
    </AkteWindowShell>
  );
}

/* ==========================================================================
   6. AO / EStG STEUERAKTEN-ARBEITSFENSTER + STEUER-eAKTE
   ========================================================================== */
function SteuerAkteWindow(props: AkteWindowProps) {
  const { standalone, recordId, personen, defaultPersonId, onClose, onSaved, toast } = props;
  const [tab, setTab] = useState<"anlagen" | "kopf" | "elster" | "bescheid" | "ao">("anlagen");
  const [saving, setSaving] = useState(false);
  const [staged, setStaged] = useState<File[]>([]);
  const [wp, setWp] = useState<any>(null);
  const [pTage, setPTage] = useState("136");
  const [pKm, setPKm] = useState("24");
  const [pHo, setPHo] = useState("84");
  const [pRes, setPRes] = useState<any>(null);
  const [aoArt, setAoArt] = useState("einspruch_355");
  const [aoOut, setAoOut] = useState<any>(null);

  const [form, setForm] = useState<any>({
    titel: "Einkommensteuererklärung VZ 2026", vz: "2026", steuerart: "Einkommensteuer",
    finanzamt: "", steuernummer: "", status: "In Vorbereitung",
    abgabefristAm: "2027-07-31", eingereichtAm: "", bescheidAm: "", ergebnisBetrag: 0,
    personId: defaultPersonId || personen[0]?.id || 0, notizen: "",
    fachdaten: {
      veranlagungsart: "Einzelveranlagung", kirchensteuerPflichtig: false, kinderAnzahl: 0,
      vorbehalt164: false, vorlaeufig165: true, elsterTransferticket: "", bescheidZugangAm: "", bescheidVergleich: [],
    },
  });

  const loadWp = (id: number) => {
    api.steuerArbeitsplatz(id).then((res) => {
      setWp(res);
      setForm({
        ...res.akte,
        fachdaten: {
          veranlagungsart: "Einzelveranlagung", kinderAnzahl: 0, vorbehalt164: false, vorlaeufig165: true,
          bescheidVergleich: [], ...(res.akte.fachdaten || {}),
        },
      });
    }).catch((e) => toast(e.message, "err"));
  };

  useEffect(() => { if (recordId !== "neu") loadWp(Number(recordId)); }, [recordId]);

  const save = async (closeAfter: boolean) => {
    setSaving(true);
    try {
      let id = recordId === "neu" ? 0 : Number(recordId);
      if (recordId === "neu") {
        const r = await api.createSteuer(form);
        id = r.id;
        await api.updateSteuer(id, form);
        await flushStagedEAkte("steuer", id, staged);
      } else {
        await api.updateSteuer(id, form);
      }
      notifyDataChanged("steuer"); onSaved(); toast("Steuerakte gespeichert", "ok");
      if (closeAfter) onClose(); else if (id) loadWp(id);
    } catch (e: any) { toast(e.message, "err"); } finally { setSaving(false); }
  };

  const ausw = wp?.auswertung;

  return (
    <AkteWindowShell
      standalone={standalone} modul="steuer" recordId={recordId}
      badge={recordId === "neu" ? `VZ ${form.vz}` : (form.aktenNr || `VZ ${form.vz}`)}
      title={form.titel || `Steuerakte VZ ${form.vz}`}
      statusPill={<Pill label={form.status} />}
      facts={[
        { label: "Veranlagungszeitraum", value: `VZ ${form.vz}` },
        { label: "Finanzamt / StNr.", value: `${form.finanzamt || "–"} (${form.steuernummer || "–"})` },
        { label: "Bruttoarbeitslohn (Anlage N)", value: fmtEur(ausw?.bruttoArbeitslohn ?? 0) },
        { label: "Werbungskosten (Ansatz)", value: fmtEur(ausw?.werbungskostenAnsatz ?? 1230) },
        { label: "§ 35a Direktabzug (20 %)", value: fmtEur(ausw?.paragraph35aSteuerermaessigung ?? 0) },
      ]}
      eaktePane={<EAkteSplitPanel modul="steuer" recordId={recordId} stagedFiles={staged} onStageFiles={setStaged} toast={toast} />}
      saving={saving} onSave={() => save(false)} onSaveAndClose={() => save(true)}
      onDelete={recordId === "neu" ? undefined : async () => { await api.deleteSteuer(Number(recordId)); notifyDataChanged("steuer"); onSaved(); onClose(); }}
      onClose={onClose}
      extraFooter={recordId !== "neu" && (
        <button type="button" className="btn btn-sm btn-win" onClick={async () => {
          const r = await api.steuerAutoImport(Number(recordId));
          loadWp(Number(recordId));
          notifyDataChanged("steuer");
          toast(`1-Klick-Übernahme abgeschlossen (${r.created} neu, ${r.updated} aktualisiert)`, "ok");
        }}>⚡ 1-Klick Datenübernahme aus Lohn, Abwesenheiten, Gesundheit, Versicherungen &amp; NK</button>
      )}
    >
      <SubTabs
        active={tab}
        onChange={(id) => setTab(id as any)}
        tabs={[
          ...(recordId !== "neu" ? [{ id: "anlagen", label: "1. ESt-Anlagen & Rechner", badge: wp?.vorgaenge?.length || 0 }] : []),
          { id: "kopf", label: "2. Veranlagungskopf (§§ 164/165 AO)" },
          ...(recordId !== "neu" ? [
            { id: "elster", label: "3. ELSTER-Belege (VaSt) & Checkliste" },
            { id: "bescheid", label: "4. Bescheid-Abweichungsprüfung" },
            { id: "ao", label: "5. AO-Schreibengenerator (§ 355 AO)" },
          ] : []),
        ]}
      />

      {tab === "anlagen" && recordId !== "neu" && (
        <>
          <div className="kpi-grid">
            <Kpi label="Zu versteuerndes Eink. (Schätzung)" value={fmtEur(ausw?.geschaetztesZvE ?? 0)} hint={`Vorsorge: ${fmtEur(ausw?.vorsorgeSumme ?? 0)}`} />
            <Kpi label="Werbungskosten Anlage N" value={fmtEur(ausw?.werbungskostenErfasst ?? 0)} hint="Pauschbetrag: 1.230 €" tone={(ausw?.werbungskostenErfasst || 0) > 1230 ? "ok" : undefined} />
            <Kpi label="§ 33 EStG Zumutbare Belastung" value={fmtEur(ausw?.zumutbareBelastung33 ?? 0)} hint={`Abzugsfähig: ${fmtEur(ausw?.agbAbzugsfaehig ?? 0)}`} />
            <Kpi label="§ 35a Haushaltsnahe Aufw." value={fmtEur(ausw?.paragraph35aAufwand ?? 0)} hint={`Steuerabzug: ${fmtEur(ausw?.paragraph35aSteuerermaessigung ?? 0)}`} tone="ok" />
          </div>

          <FormSection
            title="Erfasste & Automatisch übernommene Steuerposten nach ESt-Anlagen"
            right={<button type="button" className="btn btn-sm btn-primary" onClick={() => openAkteFenster("steuer-vorgaenge", "neu")}>+ Einzelbeleg erfassen ↗</button>}
          >
            <div className="c-12">
              <table className="tbl">
                <thead><tr><th>ESt-Anlage / Bereich</th><th>Bezeichnung</th><th>Quelle</th><th className="num">Betrag</th><th>Status</th><th /></tr></thead>
                <tbody>
                  {(wp?.vorgaenge || []).filter((v: any) => !String(v.typ).includes("TaxStep")).map((v: any) => (
                    <tr key={v.id}>
                      <td><Pill label={v.bereich || v.typ} tone="info" /></td>
                      <td><strong>{v.titel}</strong></td>
                      <td>{v.quelle}</td>
                      <td className="num">{fmtEur(v.betrag)}</td>
                      <td><Pill label={v.status} /></td>
                      <td className="num"><button type="button" className="btn btn-sm" onClick={() => openAkteFenster("steuer-vorgaenge", v.id)}>Öffnen ↗</button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </FormSection>

          <FormSection title="Pendler- & Homeoffice-Optimierer (§ 9 Abs. 1 S. 3 Nr. 4 EStG / § 4 Abs. 5 Nr. 6c EStG)">
            <FCell label="Präsenz-Arbeitstage" span={3}><UnitInput unit="Tage" step="1" value={pTage} onChange={setPTage} /></FCell>
            <FCell label="Einfache Entfernung" span={3}><UnitInput unit="km" step="1" value={pKm} onChange={setPKm} /></FCell>
            <FCell label="Homeoffice-Tage (6 €/Tag)" span={3}><UnitInput unit="Tage" step="1" value={pHo} onChange={setPHo} /></FCell>
            <div className="c-3" style={{ paddingTop: 22 }}>
              <button type="button" className="btn btn-primary" onClick={() => api.pendlerRechner({ arbeitstage: pTage, entfernungKm: pKm, homeofficeTage: pHo }).then(setPRes)}>Berechnen</button>
            </div>
            {pRes && (
              <div className="c-12 banner banner-ok" style={{ marginBottom: 0 }}>
                Entfernungspauschale (0,30 €/0,38 € ab km 21): <strong>{fmtEur(pRes.entfernungspauschale)}</strong> + Homeoffice-Pauschale: <strong>{fmtEur(pRes.homeofficePauschale)}</strong> ={" "}
                Summe: <strong>{fmtEur(pRes.summeWerbungskosten)}</strong> ({fmtEur(pRes.ueberPauschbetrag1230)} über Arbeitnehmer-Pauschbetrag)
              </div>
            )}
          </FormSection>
        </>
      )}

      {(tab === "kopf" || recordId === "neu") && (
        <FormSection title="Veranlagungs-Stammdaten, Finanzamt & Bescheid-Nebenbestimmungen (§§ 164, 165 AO)">
          <FCell label="Veranlagungszeitraum (VZ)" span={3}><input className="input mono" value={form.vz} onChange={(e) => setForm({ ...form, vz: e.target.value })} /></FCell>
          <FCell label="Steuerart" span={3}>
            <select className="select" value={form.steuerart} onChange={(e) => setForm({ ...form, steuerart: e.target.value })}>
              {["Einkommensteuer", "Umsatzsteuer", "Gewerbesteuer", "Feststellungserklärung", "Grundsteuer"].map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
          </FCell>
          <FCell label="Veranlagungsart" span={3}>
            <select className="select" value={form.fachdaten?.veranlagungsart || "Einzelveranlagung"} onChange={(e) => setForm({ ...form, fachdaten: { ...form.fachdaten, veranlagungsart: e.target.value } })}>
              {["Einzelveranlagung (§ 26a EStG)", "Zusammenveranlagung (§§ 26, 26b EStG)"].map((v) => <option key={v} value={v}>{v}</option>)}
            </select>
          </FCell>
          <FCell label="Status" span={3}>
            <select className="select" value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value })}>
              {["In Vorbereitung", "Eingereicht", "Rückfrage Finanzamt", "Bescheid ergangen", "Einspruch", "Bescheid bestandskräftig", "Abgeschlossen"].map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
          </FCell>

          <FCell label="Aktenbezeichnung *" span={6}><input className="input" value={form.titel} onChange={(e) => setForm({ ...form, titel: e.target.value })} /></FCell>
          <FCell label="Finanzamt" span={3}><input className="input" value={form.finanzamt || ""} onChange={(e) => setForm({ ...form, finanzamt: e.target.value })} /></FCell>
          <FCell label="Steuernummer" span={3}><input className="input mono" value={form.steuernummer || ""} onChange={(e) => setForm({ ...form, steuernummer: e.target.value })} /></FCell>

          <FCell label="Abgabefrist (§ 149 AO)" span={3}><input className="input" type="date" value={form.abgabefristAm || ""} onChange={(e) => setForm({ ...form, abgabefristAm: e.target.value })} /></FCell>
          <FCell label="ELSTER-Übermittlung am" span={3}><input className="input" type="date" value={form.eingereichtAm || ""} onChange={(e) => setForm({ ...form, eingereichtAm: e.target.value })} /></FCell>
          <FCell label="Bescheiddatum" span={3}><input className="input" type="date" value={form.bescheidAm || ""} onChange={(e) => setForm({ ...form, bescheidAm: e.target.value })} /></FCell>
          <FCell label="Erstattung (+) / Nachzahlung (−)" span={3}><UnitInput unit="€" value={form.ergebnisBetrag ?? 0} onChange={(v) => setForm({ ...form, ergebnisBetrag: Number(v) })} /></FCell>

          <FCell label="ELSTER-Transferticket" span={6}><input className="input mono" value={form.fachdaten?.elsterTransferticket || ""} onChange={(e) => setForm({ ...form, fachdaten: { ...form.fachdaten, elsterTransferticket: e.target.value } })} /></FCell>
          <div className="c-3"><label className="field-check" style={{ marginTop: 22 }}><input type="checkbox" checked={!!form.fachdaten?.vorbehalt164} onChange={(e) => setForm({ ...form, fachdaten: { ...form.fachdaten, vorbehalt164: e.target.checked } })} /><span>§ 164 AO Vorbehalt</span></label></div>
          <div className="c-3"><label className="field-check" style={{ marginTop: 22 }}><input type="checkbox" checked={!!form.fachdaten?.vorlaeufig165} onChange={(e) => setForm({ ...form, fachdaten: { ...form.fachdaten, vorlaeufig165: e.target.checked } })} /><span>§ 165 AO Vorläufig</span></label></div>
        </FormSection>
      )}

      {tab === "elster" && (
        <FormSection
          title="ELSTER-VaSt Bescheinigungen & Veranlagungs-Prüfschritte"
          right={<button type="button" className="btn btn-sm btn-primary" onClick={() => openAkteFenster("steuer-vorgaenge", "neu")}>+ Prüfschritt / VaSt-Beleg ↗</button>}
        >
          <div className="c-12">
            <table className="tbl">
              <thead><tr><th>Typ</th><th>Bezeichnung</th><th>Bereich</th><th className="num">Betrag</th><th>Status</th><th /></tr></thead>
              <tbody>
                {(wp?.vorgaenge || []).map((v: any) => (
                  <tr key={v.id}>
                    <td><Pill label={v.typ} /></td><td><strong>{v.titel}</strong></td><td>{v.bereich}</td>
                    <td className="num">{v.betrag ? fmtEur(v.betrag) : "–"}</td><td><Pill label={v.status} /></td>
                    <td className="num"><button type="button" className="btn btn-sm" onClick={() => openAkteFenster("steuer-vorgaenge", v.id)}>Bearbeiten ↗</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </FormSection>
      )}

      {tab === "bescheid" && (
        <FormSection
          title="Erklärungs- vs. Steuerbescheid-Abweichungsprüfung"
          right={<button type="button" className="btn btn-sm btn-primary" onClick={() => setForm({ ...form, fachdaten: { ...form.fachdaten, bescheidVergleich: [...(form.fachdaten?.bescheidVergleich || []), { position: "", erklaert: 0, festgesetzt: 0, hinweis: "" }] } })}>+ Vergleichszeile</button>}
        >
          <div className="c-12">
            <table className="tbl">
              <thead><tr><th>Steuerposition / Anlage</th><th className="num">Erklärt (€)</th><th className="num">Laut Bescheid (€)</th><th className="num">Abweichung</th><th>Erläuterung des Finanzamts</th></tr></thead>
              <tbody>
                {(form.fachdaten?.bescheidVergleich || []).map((row: any, i: number) => {
                  const diff = +(Number(row.festgesetzt || 0) - Number(row.erklaert || 0)).toFixed(2);
                  return (
                    <tr key={i}>
                      <td><input className="input" value={row.position || ""} onChange={(e) => { const n = [...form.fachdaten.bescheidVergleich]; n[i] = { ...row, position: e.target.value }; setForm({ ...form, fachdaten: { ...form.fachdaten, bescheidVergleich: n } }); }} /></td>
                      <td style={{ width: 135 }}><input className="input num" type="number" value={row.erklaert ?? 0} onChange={(e) => { const n = [...form.fachdaten.bescheidVergleich]; n[i] = { ...row, erklaert: Number(e.target.value) }; setForm({ ...form, fachdaten: { ...form.fachdaten, bescheidVergleich: n } }); }} /></td>
                      <td style={{ width: 135 }}><input className="input num" type="number" value={row.festgesetzt ?? 0} onChange={(e) => { const n = [...form.fachdaten.bescheidVergleich]; n[i] = { ...row, festgesetzt: Number(e.target.value) }; setForm({ ...form, fachdaten: { ...form.fachdaten, bescheidVergleich: n } }); }} /></td>
                      <td className="num" style={{ fontWeight: 700, color: diff < 0 ? "#991b1b" : "#065f46" }}>{fmtEur(diff)}</td>
                      <td><input className="input" value={row.hinweis || ""} onChange={(e) => { const n = [...form.fachdaten.bescheidVergleich]; n[i] = { ...row, hinweis: e.target.value }; setForm({ ...form, fachdaten: { ...form.fachdaten, bescheidVergleich: n } }); }} /></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </FormSection>
      )}

      {tab === "ao" && (
        <FormSection title="AO-Schreibengenerator (Einspruch, AdV, Fristverlängerung, Schlichte Änderung)">
          <FCell label="Schreiben nach Abgabenordnung (AO) / EStG" span={8}>
            <select className="select" value={aoArt} onChange={(e) => setAoArt(e.target.value)}>
              <option value="einspruch_355">Einspruch gegen Steuerbescheid (§ 355 AO – inkl. Abweichungsbegründung)</option>
              <option value="adv_361">Antrag auf Aussetzung der Vollziehung (§ 361 AO)</option>
              <option value="schlichte_aenderung_172">Antrag auf schlichte Änderung (§ 172 Abs. 1 S. 1 Nr. 2a AO)</option>
              <option value="fristverlaengerung_109">Antrag auf Fristverlängerung zur Abgabe (§ 109 AO)</option>
              <option value="vorauszahlung_37">Antrag auf Herabsetzung von Einkommensteuer-Vorauszahlungen (§ 37 Abs. 3 EStG)</option>
            </select>
          </FCell>
          <div className="c-4" style={{ paddingTop: 22 }}>
            <button type="button" className="btn btn-primary" onClick={async () => {
              const abwTxt = (form.fachdaten?.bescheidVergleich || []).map((z: any) => `- ${z.position}: erklärt ${fmtEur(z.erklaert)} vs. Bescheid ${fmtEur(z.festgesetzt)} (${z.hinweis || ""})`).join("\n");
              const r = await api.steuerMusterschreiben(Number(recordId), { art: aoArt, abweichungenText: abwTxt, imJournalSpeichern: true });
              setAoOut(r);
              toast(`AO-Schreiben erzeugt & in Steuer-eAkte (${r.svNr}) abgelegt`, "ok");
            }}>Schreiben generieren &amp; zur eAkte heften</button>
          </div>
          {aoOut && (
            <div className="c-12">
              <textarea className="textarea mono" style={{ minHeight: 220 }} value={aoOut.text} onChange={(e) => setAoOut({ ...aoOut, text: e.target.value })} />
            </div>
          )}
        </FormSection>
      )}
    </AkteWindowShell>
  );
}

/* ==========================================================================
   7. STRUKTURIERTES AKTENFENSTER FÜR ALLE WEITEREN REGISTER + eAKTE
   ========================================================================== */
const GENERIC_SPECS: Record<string, {
  label: string;
  endpoint: string;
  link?: "vertrag" | "leistung" | "steuer";
  fields: { key: string; label: string; span?: 3 | 4 | 6 | 12; type?: "date" | "eur" | "num" | "select"; options?: string[] }[];
}> = {
  kredite: {
    label: "Kredit- & Darlehensakte", endpoint: "kredite", link: "vertrag",
    fields: [
      { key: "titel", label: "Darlehensbezeichnung *", span: 6 },
      { key: "art", label: "Kreditart", span: 3, type: "select", options: ["Ratenkredit", "Immobilienfinanzierung", "KfW-Darlehen", "Kautionsdarlehen", "Arbeitgeberdarlehen"] },
      { key: "status", label: "Status", span: 3, type: "select", options: ["Aktiv", "Pausiert", "Getilgt"] },
      { key: "glaeubiger", label: "Kreditinstitut / Bank", span: 6 },
      { key: "vertragsnummer", label: "Darlehens-Kontonummer", span: 6 },
      { key: "urspruenglich", label: "Ursprungsdarlehen", span: 3, type: "eur" },
      { key: "restschuld", label: "Aktuelle Restschuld", span: 3, type: "eur" },
      { key: "zinssatz", label: "Sollzinssatz p.a. (%)", span: 3, type: "num" },
      { key: "monatsrate", label: "Monatliche Annuität / Rate", span: 3, type: "eur" },
      { key: "beginn", label: "Auszahlung / Beginn", span: 4, type: "date" },
      { key: "zinsbindungBis", label: "Zinsbindung Ende (§ 489 BGB)", span: 4, type: "date" },
    ],
  },
  inventar: {
    label: "Inventar- & Garantieakte", endpoint: "inventar", link: "vertrag",
    fields: [
      { key: "titel", label: "Gegenstand / Gerät *", span: 6 },
      { key: "inventarNr", label: "Inventar-Nr.", span: 3 },
      { key: "status", label: "Status", span: 3, type: "select", options: ["Aktiv", "In Reparatur", "Verkauft / Entsorgt"] },
      { key: "kategorie", label: "Kategorie", span: 4 }, { key: "standort", label: "Raum / Standort", span: 4 }, { key: "hersteller", label: "Hersteller", span: 4 },
      { key: "modell", label: "Modell", span: 6 }, { key: "seriennummer", label: "Seriennummer", span: 6 },
      { key: "kaufdatum", label: "Kaufdatum", span: 3, type: "date" },
      { key: "garantieBis", label: "Garantie / Gewährleistung bis", span: 3, type: "date" },
      { key: "kaufpreis", label: "Kaufpreis", span: 3, type: "eur" },
      { key: "wiederbeschaffung", label: "Wiederbeschaffungswert", span: 3, type: "eur" },
    ],
  },
  budgets: {
    label: "Budget- & Kostenstellenakte", endpoint: "budgets",
    fields: [
      { key: "titel", label: "Budgetbezeichnung *", span: 6 },
      { key: "typ", label: "Typ", span: 3, type: "select", options: ["Budget", "Kostenstelle", "Sparziel"] },
      { key: "intervall", label: "Rhythmus", span: 3, type: "select", options: ["monatlich", "jährlich"] },
      { key: "kategorie", label: "Kategorie", span: 4 }, { key: "kostenstelle", label: "Kostenstelle", span: 4 }, { key: "jahr", label: "Jahr", span: 4, type: "num" },
      { key: "sollBetrag", label: "Plan-/Soll-Budget", span: 6, type: "eur" },
      { key: "istBetrag", label: "Aktueller Ist-Stand", span: 6, type: "eur" },
    ],
  },
  bescheide: {
    label: "Behörden-Bescheidakte", endpoint: "bescheide", link: "leistung",
    fields: [
      { key: "titel", label: "Bescheidbezeichnung *", span: 6 },
      { key: "bescheidart", label: "Bescheidart", span: 3, type: "select", options: ["Bewilligungsbescheid", "Vorläufige Bewilligung (§ 41a SGB II)", "Änderungsbescheid (§ 48 SGB X)", "Aufhebungs- & Erstattungsbescheid", "Ablehnungsbescheid", "Widerspruchsbescheid"] },
      { key: "status", label: "Status", span: 3, type: "select", options: ["Aktiv", "In Prüfung", "Im Widerspruch", "Bestandskräftig", "Aufgehoben"] },
      { key: "bescheiddatum", label: "Bescheiddatum", span: 3, type: "date" },
      { key: "zugangAm", label: "Zugang am (Posteingang)", span: 3, type: "date" },
      { key: "rechtsbehelfsfristAm", label: "Widerspruchsfrist Ende", span: 3, type: "date" },
      { key: "betragMonat", label: "Bewilligter Monatsbetrag", span: 3, type: "eur" },
      { key: "bwzVon", label: "BWZ von", span: 6, type: "date" },
      { key: "bwzBis", label: "BWZ bis", span: 6, type: "date" },
    ],
  },
  rechtsbehelfe: {
    label: "Widerspruchs- & Klageakte", endpoint: "rechtsbehelfe", link: "leistung",
    fields: [
      { key: "titel", label: "Gegenstand des Rechtsbehelfs *", span: 8 },
      { key: "art", label: "Verfahrensart", span: 4, type: "select", options: ["Widerspruch (§ 84 SGG)", "Überprüfungsantrag (§ 44 SGB X)", "Eilantrag (§ 86b SGG)", "Klage (§ 87 SGG)", "Untätigkeitsklage (§ 88 SGG)"] },
      { key: "aktenzeichen", label: "Aktenzeichen Widerspruchsstelle / Gericht", span: 4 },
      { key: "eingereichtAm", label: "Eingereicht am", span: 4, type: "date" },
      { key: "fristEnde", label: "Fristende / § 88 SGG Termin", span: 4, type: "date" },
      { key: "versandart", label: "Zustellkanal", span: 6, type: "select", options: ["Fax mit Qualifiziertem Sendebericht", "Einschreiben", "EGVP / Mein Justizpostfach", "Online-Portal", "Niederschrift"] },
      { key: "status", label: "Status", span: 6, type: "select", options: ["Entwurf", "Eingereicht", "Anhängig", "Abhilfe / Stattgegeben", "Teilabhilfe", "Zurückgewiesen"] },
    ],
  },
  fristen: {
    label: "Fristen- & Wiedervorlageakte", endpoint: "fristen", link: "leistung",
    fields: [
      { key: "titel", label: "Frist / Aufgabe *", span: 6 },
      { key: "art", label: "Fristart", span: 3, type: "select", options: ["Rechtsbehelfsfrist", "Behördenfrist / Mitwirkung", "Kündigungsfrist", "Antragsfrist (WBA)", "Wiedervorlage"] },
      { key: "status", label: "Status", span: 3, type: "select", options: ["Offen", "In Arbeit", "Erledigt"] },
      { key: "faelligAm", label: "Fristablauf am", span: 6, type: "date" },
      { key: "prioritaet", label: "Priorität", span: 6, type: "select", options: ["Niedrig", "Normal", "Hoch", "Kritisch"] },
    ],
  },
  forderungen: {
    label: "Zahlungs- & Erstattungsakte", endpoint: "zahlungen", link: "leistung",
    fields: [
      { key: "titel", label: "Bezeichnung *", span: 6 },
      { key: "art", label: "Art", span: 3, type: "select", options: ["Auszahlung", "Nachzahlung", "Forderung", "Rückforderung"] },
      { key: "status", label: "Status", span: 3, type: "select", options: ["Offen", "Beantragt (§ 22 SGB II)", "Eingegangen", "Bezahlt", "In Aufrechnung (§ 43)"] },
      { key: "betrag", label: "Betrag", span: 4, type: "eur" },
      { key: "faelligAm", label: "Fällig / Erwartet am", span: 4, type: "date" },
      { key: "bezahltAm", label: "Gebucht am", span: 4, type: "date" },
      { key: "empfaenger", label: "Empfänger / Kasse", span: 6 },
      { key: "aktenzeichen", label: "Kassenzeichen / Referenz", span: 6 },
    ],
  },
  "bg-mitglieder": {
    label: "BG-Mitgliedsakte (§ 7 SGB II)", endpoint: "bg-mitglieder", link: "leistung",
    fields: [
      { key: "titel", label: "Vor- und Nachname *", span: 6 },
      { key: "rolle", label: "Rolle & Regelbedarfsstufe", span: 6, type: "select", options: ["Antragsteller/in (RBS 1 Alleinstehend)", "Antragsteller/in (RBS 2 Partner)", "Partner/in (RBS 2 Partner)", "Erwachsene U25 im Haushalt (RBS 3)", "Jugendliche 14–17 Jahre (RBS 4)", "Kind 6–13 Jahre (RBS 5)", "Kind 0–5 Jahre (RBS 6)"] },
      { key: "geburtsdatum", label: "Geburtsdatum", span: 4, type: "date" },
      { key: "brutto", label: "Bruttoerwerbseinkommen", span: 4, type: "eur" },
      { key: "netto", label: "Nettoerwerbseinkommen", span: 4, type: "eur" },
      { key: "sonstEinkommen", label: "Sonst. Einkommen (z. B. Kindergeld/Unterhalt)", span: 6, type: "eur" },
      { key: "mehrbedarf", label: "Summe Mehrbedarfe (§ 21 SGB II)", span: 6, type: "eur" },
    ],
  },
  checkliste: {
    label: "Mitwirkungs-Nachweisakte (§ 60 SGB I)", endpoint: "checkliste", link: "leistung",
    fields: [
      { key: "titel", label: "Angeforderter Nachweis *", span: 8 },
      { key: "pflicht", label: "Mitwirkungspflicht", span: 4, type: "select", options: ["Ja", "Optional"] },
      { key: "gruppe", label: "Nachweisgruppe", span: 4, type: "select", options: ["Antragsvordrucke", "Einkommen (§ 60 SGB I)", "Unterkunft (§ 22 SGB II)", "Vermögen / Kontoauszüge", "Veränderungsmitteilung"] },
      { key: "status", label: "Status", span: 4, type: "select", options: ["Offen", "In Beschaffung", "Eingereicht", "Bestätigt"] },
      { key: "eingereichtAm", label: "Eingereicht am", span: 4, type: "date" },
    ],
  },
  "anhoerungen-sanktionen": {
    label: "Anhörungs- & Minderungsakte (§ 24 SGB X)", endpoint: "anhoerungen-sanktionen", link: "leistung",
    fields: [
      { key: "titel", label: "Sachverhalt / Vorwurf *", span: 8 },
      { key: "typ", label: "Art", span: 4, type: "select", options: ["Anhörung (§ 24 SGB X)", "Leistungsminderung 10% (§ 31a)", "Leistungsminderung 20%/30%", "Akteneinsicht (§ 25 SGB X)"] },
      { key: "datum", label: "Schreiben vom", span: 3, type: "date" },
      { key: "fristBis", label: "Stellungnahmefrist bis", span: 3, type: "date" },
      { key: "betrag", label: "Streit-/Minderungsbetrag", span: 3, type: "eur" },
      { key: "status", label: "Status", span: 3, type: "select", options: ["Offen", "Stellungnahme in Arbeit", "Beantwortet", "Abgewendet / Aufgehoben"] },
    ],
  },
  "steuer-vorgaenge": {
    label: "Steuerbeleg- & ELSTER-Position", endpoint: "steuer-vorgaenge", link: "steuer",
    fields: [
      { key: "titel", label: "Bezeichnung des Steuerpostens *", span: 8 },
      { key: "vz", label: "VZ", span: 4 },
      { key: "typ", label: "Eintragstyp", span: 4, type: "select", options: ["Steuerbeleg (TaxItem)", "ELSTER-Beleg (TaxSlip)", "Prüfschritt (TaxStep)"] },
      { key: "bereich", label: "ESt-Anlage", span: 8, type: "select", options: ["Anlage N – Einnahmen (Brutto / LSt)", "Anlage N – Werbungskosten", "Anlage Vorsorgeaufwand", "Anlage Sonderausgaben", "Anlage Außergewöhnliche Belastungen (§ 33 EStG)", "Anlage Haushaltsnahe Aufwendungen (§ 35a EStG)", "Anlage Kind", "Anlage V (Vermietung & Verpachtung)", "Anlage KAP (Kapitalerträge)", "Progressionsvorbehalt (§ 32b EStG)"] },
      { key: "betrag", label: "Betrag", span: 4, type: "eur" },
      { key: "datum", label: "Belegdatum", span: 4, type: "date" },
      { key: "status", label: "Status", span: 4, type: "select", options: ["Erfasst", "Übernommen", "Geprüft", "Offen", "Erledigt"] },
    ],
  },
  ratenplaene: {
    label: "Ratenzahlungs-Vereinbarungsakte", endpoint: "ratenplaene",
    fields: [
      { key: "titel", label: "Vereinbarung *", span: 8 },
      { key: "status", label: "Status", span: 4, type: "select", options: ["Aktiv", "Abgeschlossen", "Pausiert"] },
      { key: "glaeubiger", label: "Gläubiger", span: 6 }, { key: "aktenzeichen", label: "Aktenzeichen", span: 6 },
      { key: "gesamtbetrag", label: "Gesamtforderung", span: 4, type: "eur" },
      { key: "rateBetrag", label: "Monatsrate", span: 4, type: "eur" },
      { key: "ersteRateAm", label: "Erste Rate am", span: 4, type: "date" },
    ],
  },
  beteiligte: {
    label: "Beteiligten- & Kontaktstammakte", endpoint: "beteiligte",
    fields: [
      { key: "name", label: "Name / Behörde / Unternehmen *", span: 6 },
      { key: "art", label: "Rolle", span: 3, type: "select", options: ["Gläubiger / Anbieter", "Vermieter", "Arbeitgeber", "Versicherung", "Behörde", "Gericht / Anwalt"] },
      { key: "kategorie", label: "Branche / Bereich", span: 3 },
      { key: "kundennummer", label: "Kundennummer", span: 4 }, { key: "aktenzeichen", label: "Standard-Aktenzeichen", span: 4 }, { key: "telefon", label: "Telefon", span: 4 },
      { key: "email", label: "E-Mail", span: 6 }, { key: "fax", label: "Gerichts-/Behörden-Fax", span: 6 },
      { key: "iban", label: "IBAN", span: 8 }, { key: "bic", label: "BIC", span: 4 },
      { key: "anschrift", label: "Postanschrift", span: 12 },
    ],
  },
};

function GenericAkteWindow(props: AkteWindowProps) {
  const { standalone, modul, recordId, personen, vertraege, leistungen, steuerakten, defaultPersonId, onClose, onSaved, toast } = props;
  const spec = GENERIC_SPECS[modul] || GENERIC_SPECS.inventar;
  const [saving, setSaving] = useState(false);
  const [staged, setStaged] = useState<File[]>([]);
  const [form, setForm] = useState<any>({
    titel: "", status: "Aktiv", personId: defaultPersonId || personen[0]?.id || 0,
    vertragId: 0, leistungsakteId: leistungen[0]?.id || 0, steuerakteId: steuerakten[0]?.id || 0, notizen: "",
  });

  useEffect(() => {
    if (recordId === "neu") return;
    api.extList(spec.endpoint, 0).then((rows) => {
      const f = rows.find((x) => x.id === Number(recordId));
      if (f) setForm({ ...f });
    });
  }, [modul, recordId]);

  const save = async (closeAfter: boolean) => {
    setSaving(true);
    try {
      let id = recordId === "neu" ? 0 : Number(recordId);
      if (recordId === "neu") {
        const r = await api.extCreate(spec.endpoint, form);
        id = r.id;
        if (modul !== "beteiligte") await flushStagedEAkte(modul, id, staged);
      } else {
        await api.extUpdate(spec.endpoint, id, form);
      }
      notifyDataChanged(modul); onSaved(); toast(`${spec.label} gespeichert`, "ok");
      if (closeAfter) onClose();
    } catch (e: any) { toast(e.message, "err"); } finally { setSaving(false); }
  };

  return (
    <AkteWindowShell
      standalone={standalone} modul={modul} recordId={recordId}
      badge={modul.toUpperCase().slice(0, 8)} title={form.titel || form.name || spec.label}
      statusPill={<Pill label={form.status || form.art || "Aktiv"} />}
      eaktePane={modul !== "beteiligte" ? <EAkteSplitPanel modul={modul} recordId={recordId} stagedFiles={staged} onStageFiles={setStaged} toast={toast} /> : undefined}
      saving={saving} onSave={() => save(false)} onSaveAndClose={() => save(true)}
      onDelete={recordId === "neu" ? undefined : async () => { await api.extDelete(spec.endpoint, Number(recordId)); notifyDataChanged(modul); onSaved(); onClose(); }}
      onClose={onClose}
    >
      <FormSection title={spec.label} subtitle="Direktbearbeitung im eigenen Arbeitsfenster">
        {spec.fields.map((f) => (
          <FCell key={f.key} label={f.label} span={f.span || 4}>
            {f.type === "select" ? (
              <select className="select" value={form[f.key] || ""} onChange={(e) => setForm({ ...form, [f.key]: e.target.value })}>
                <option value="">– Wählen –</option>
                {(f.options || []).map((o) => <option key={o} value={o}>{o}</option>)}
              </select>
            ) : f.type === "date" ? (
              <input className="input" type="date" value={String(form[f.key] || "").slice(0, 10)} onChange={(e) => setForm({ ...form, [f.key]: e.target.value })} />
            ) : f.type === "eur" ? (
              <UnitInput unit="€" value={form[f.key] ?? 0} onChange={(v) => setForm({ ...form, [f.key]: Number(v) })} />
            ) : f.type === "num" ? (
              <input className="input" type="number" step="0.01" value={form[f.key] ?? 0} onChange={(e) => setForm({ ...form, [f.key]: Number(e.target.value) })} />
            ) : (
              <input className="input" value={form[f.key] || ""} onChange={(e) => setForm({ ...form, [f.key]: e.target.value })} />
            )}
          </FCell>
        ))}

        {spec.link === "vertrag" && (
          <FCell label="Verknüpfte Vertragsakte" span={8}>
            <select className="select" value={form.vertragId || 0} onChange={(e) => setForm({ ...form, vertragId: Number(e.target.value) })}>
              <option value={0}>– Kein Vertrag –</option>
              {vertraege.map((v) => <option key={v.id} value={v.id}>{v.aktenNr} · {v.titel}</option>)}
            </select>
          </FCell>
        )}
        {spec.link === "leistung" && (
          <FCell label="Zugeordnete Sozial-/Fallakte" span={8}>
            <select className="select" value={form.leistungsakteId || 0} onChange={(e) => setForm({ ...form, leistungsakteId: Number(e.target.value) })}>
              <option value={0}>– Fallakte wählen –</option>
              {leistungen.map((l) => <option key={l.id} value={l.id}>{l.aktenNr} · {l.titel}</option>)}
            </select>
          </FCell>
        )}
        {spec.link === "steuer" && (
          <FCell label="Zugeordnete Steuerakte" span={8}>
            <select className="select" value={form.steuerakteId || 0} onChange={(e) => setForm({ ...form, steuerakteId: Number(e.target.value) })}>
              <option value={0}>– Steuerakte wählen –</option>
              {steuerakten.map((s) => <option key={s.id} value={s.id}>{s.aktenNr} · {s.titel}</option>)}
            </select>
          </FCell>
        )}
        {modul !== "beteiligte" && (
          <FCell label="Person / Haushalt" span={4}>
            <select className="select" value={form.personId || 0} onChange={(e) => setForm({ ...form, personId: Number(e.target.value) })}>
              <option value={0}>Haushalt</option>
              {personen.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          </FCell>
        )}
        <FCell label="Aktennotizen" span={12}><textarea className="textarea" value={form.notizen || ""} onChange={(e) => setForm({ ...form, notizen: e.target.value })} /></FCell>
      </FormSection>
    </AkteWindowShell>
  );
}

/* ==========================================================================
   ZENTRALER AKTENFENSTER-HOST
   ========================================================================== */
export function AkteWindowHost(props: AkteWindowProps) {
  switch (props.modul) {
    case "vertraege":
    case "versicherungen":
      return <VertragAkteWindow {...props} />;
    case "rechnungen":
      return <RechnungAkteWindow {...props} />;
    case "lohn":
      return <LohnAkteWindow {...props} />;
    case "abwesenheiten":
      return <AbwesenheitAkteWindow {...props} />;
    case "schaeden":
      return <SchadenAkteWindow {...props} />;
    case "gesundheit":
      return <GesundheitAkteWindow {...props} />;
    case "zaehler":
      return <ZaehlerAkteWindow {...props} />;
    case "nebenkosten":
      return <NebenkostenAkteWindow {...props} />;
    case "leistungen":
      return <FallakteProsozWindow {...props} />;
    case "steuer":
      return <SteuerAkteWindow {...props} />;
    default:
      return <GenericAkteWindow {...props} />;
  }
}

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { createRoot } from "react-dom/client";
import { api, Beteiligter, Meta, Person, Rechnung, Vertrag } from "./api";
import { CmdEntry, CommandPalette } from "./command_palette";
import { GenericRegisterView, LohnView, M365HubView } from "./extended_views";
import { BankView, DashboardView, LiquiditaetView, PosteingangView, RatenplaeneView, RechnungenView, SepaView, VertraegeView } from "./invoice_views";
import { BescheideView, BeteiligteView, FristenView, ForderungenView, LeistungsaktenView, RechtsbehelfeView } from "./leistungen_views";
import { BerichteAuditView, SchreibenView, SteuerView } from "./steuer_schreiben_views";
import "./styles.css";
import { AppGridIcon, Modal, ToastItem, Toasts } from "./ui";

type AppTheme = "invoice" | "leistungen" | "steuer";

const ROUTE_THEME: Record<string, AppTheme> = {
  dashboard: "invoice", posteingang: "invoice", rechnungen: "invoice", ratenplaene: "invoice",
  bank: "invoice", sepa: "invoice", vertraege: "invoice", liquiditaet: "invoice",
  lohn: "invoice", abwesenheiten: "invoice", kredite: "invoice", schaeden: "invoice",
  gesundheit: "invoice", zaehler: "invoice", nebenkosten: "invoice", inventar: "invoice", budgets: "invoice",
  leistungen: "leistungen", bescheide: "leistungen", rechtsbehelfe: "leistungen",
  fristen: "leistungen", forderungen: "leistungen", beteiligte: "leistungen",
  bg: "leistungen", checkliste: "leistungen", anhoerungen: "leistungen",
  steuer: "steuer", steuervorgaenge: "steuer", schreiben: "steuer", berichte: "invoice", m365: "invoice",
};

const APP_META: Record<AppTheme, { name: string; sub: string; color: string; home: string }> = {
  invoice: { name: "InvoiceDesk", sub: "Finanzen, Lohn, Verträge & Haushalt", color: "#1E293B", home: "dashboard" },
  leistungen: { name: "Leistungsakten", sub: "Fallakten, BG, Bescheide & § 88 SGG", color: "#134E4A", home: "leistungen" },
  steuer: { name: "Steuerakten", sub: "VZ-Veranlagung, ELSTER & Schriftverkehr", color: "#1B365D", home: "steuer" },
};

function App() {
  const [route, setRoute] = useState(() => (window.location.hash.replace(/^#\/?/, "") || "dashboard"));
  const [meta, setMeta] = useState<Meta | null>(null);
  const [personen, setPersonen] = useState<Person[]>([]);
  const [beteiligte, setBeteiligte] = useState<Beteiligter[]>([]);
  const [vertraege, setVertraege] = useState<Vertrag[]>([]);
  const [rechnungen, setRechnungen] = useState<Rechnung[]>([]);
  const [leistungen, setLeistungen] = useState<any[]>([]);
  const [personId, setPersonId] = useState(0);
  const [compact, setCompact] = useState(() => localStorage.getItem("id_compact") === "1");
  const [switcherOpen, setSwitcherOpen] = useState(false);
  const [cmdOpen, setCmdOpen] = useState(false);
  const [newPersonOpen, setNewPersonOpen] = useState(false);
  const [newPersonName, setNewPersonName] = useState("");
  const [toasts, setToasts] = useState<ToastItem[]>([]);

  const toast = useCallback((text: string, kind: "ok" | "err" | "info" = "info") => {
    const id = Date.now() + Math.random();
    setToasts((t) => [...t, { id, text, kind }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 4200);
  }, []);

  const nav = useCallback((r: string) => {
    setRoute(r);
    window.location.hash = `#/${r}`;
    setSwitcherOpen(false);
  }, []);

  useEffect(() => {
    api.meta().then(setMeta).catch((e) => toast(`Meta-Fehler: ${e.message}`, "err"));
    api.personen().then(setPersonen).catch(() => {});
    api.beteiligte().then(setBeteiligte).catch(() => {});
  }, [toast]);

  useEffect(() => {
    api.vertraege(personId).then(setVertraege).catch(() => {});
    api.rechnungen(personId).then(setRechnungen).catch(() => {});
    api.leistungen(personId).then(setLeistungen).catch(() => {});
  }, [personId]);

  useEffect(() => {
    const onHash = () => setRoute(window.location.hash.replace(/^#\/?/, "") || "dashboard");
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setCmdOpen((o) => !o); }
    };
    window.addEventListener("hashchange", onHash);
    window.addEventListener("keydown", onKey);
    return () => { window.removeEventListener("hashchange", onHash); window.removeEventListener("keydown", onKey); };
  }, []);

  const theme: AppTheme = ROUTE_THEME[route] || "invoice";
  useEffect(() => {
    document.documentElement.setAttribute("data-app", theme);
    document.documentElement.setAttribute("data-compact", compact ? "true" : "false");
  }, [theme, compact]);

  const navEntries: [string, string, string][] = [
    ["dashboard", "Übersicht", "InvoiceDesk"], ["posteingang", "Posteingang", "InvoiceDesk"],
    ["rechnungen", "Rechnungen", "InvoiceDesk"], ["ratenplaene", "Ratenpläne", "InvoiceDesk"],
    ["bank", "Kontoumsätze", "InvoiceDesk"], ["sepa", "SEPA-Zahlungsläufe", "InvoiceDesk"],
    ["vertraege", "Vertragsakten", "InvoiceDesk"], ["liquiditaet", "Liquidität", "InvoiceDesk"],
    ["budgets", "Budgets & Soll-Ist", "InvoiceDesk"], ["lohn", "Lohn & Nachberechnung", "Arbeit"],
    ["abwesenheiten", "Abwesenheiten", "Arbeit"], ["kredite", "Kredite & Darlehen", "Haushalt"],
    ["schaeden", "Schadensfälle", "Haushalt"], ["gesundheit", "Gesundheit", "Haushalt"],
    ["zaehler", "Zählerstände", "Haushalt"], ["nebenkosten", "Nebenkosten", "Haushalt"],
    ["inventar", "Inventar & Garantie", "Haushalt"],
    ["leistungen", "Fallakten", "Leistungsakten"], ["bescheide", "Bescheide & Vergleich", "Leistungsakten"],
    ["rechtsbehelfe", "Rechtsbehelfe (§ 88)", "Leistungsakten"], ["fristen", "Fristen & Rechner", "Leistungsakten"],
    ["forderungen", "Zahlungen & Forderungen", "Leistungsakten"], ["bg", "BG-Mitglieder", "Leistungsakten"],
    ["checkliste", "Checkliste / Mitwirkung", "Leistungsakten"], ["anhoerungen", "Anhörungen & Sanktionen", "Leistungsakten"],
    ["steuer", "Steuerakten (VZ)", "Steuer"], ["steuervorgaenge", "ELSTER & Vorgänge", "Steuer"],
    ["schreiben", "Schriftverkehr", "Steuer"], ["beteiligte", "Beteiligte & Kontakte", "System"],
    ["m365", "M365 & Azure Hub", "System"], ["berichte", "Berichte & Audit", "System"],
  ];

  const cmdEntries = useMemo<CmdEntry[]>(() => [
    ...navEntries.map(([id, label, group]) => ({ id: `n-${id}`, label, group, action: () => nav(id) })),
    ...personen.map((p) => ({ id: `p-${p.id}`, label: `Person: ${p.name}`, group: "Person", action: () => setPersonId(p.id) })),
    { id: "p-all", label: "Alle Personen / Haushalt", group: "Person", action: () => setPersonId(0) },
  ], [nav, personen]);

  const navItem = (id: string, label: string) => (
    <button key={id} className={`nav-item ${route === id ? "active" : ""}`} onClick={() => nav(id)}>{label}</button>
  );

  return (
    <div className="shell">
      <header className="topbar">
        <button className="icon-btn" title="Anwendung wechseln" onClick={() => setSwitcherOpen((o) => !o)}><AppGridIcon /></button>
        <div className="topbar-brand"><span>{APP_META[theme].name}</span><span className="topbar-sub">{APP_META[theme].sub}</span></div>
        <div className="topbar-spacer" />
        <select className="topbar-select" value={personId} onChange={(e) => { if (e.target.value === "__new__") { setNewPersonOpen(true); return; } setPersonId(Number(e.target.value)); }}>
          <option value={0}>Alle Personen / Haushalt</option>
          {personen.map((p) => <option key={p.id} value={p.id}>{p.name} ({p.rolle})</option>)}
          <option value="__new__">+ Neue Person anlegen …</option>
        </select>
        <button className="topbar-pill" onClick={() => setCmdOpen(true)}>Suche <span style={{ opacity: 0.75 }}>Strg+K</span></button>
        <button className="topbar-pill" onClick={() => { const n = !compact; setCompact(n); localStorage.setItem("id_compact", n ? "1" : "0"); }}>{compact ? "Kompakt" : "Standard"}</button>
      </header>

      {switcherOpen && (
        <div className="switcher-pop" role="menu">
          {(["invoice", "leistungen", "steuer"] as AppTheme[]).map((k) => (
            <button key={k} className="switcher-item" onClick={() => nav(APP_META[k].home)}>
              <span className="switcher-dot" style={{ background: APP_META[k].color }} />
              <div><strong>{APP_META[k].name}</strong><div className="muted" style={{ fontSize: 11.5 }}>{APP_META[k].sub}</div></div>
            </button>
          ))}
        </div>
      )}

      <div className="body-wrap">
        <aside className="sidebar">
          <div className="nav-section">InvoiceDesk</div>
          {navItem("dashboard", "Übersicht")}{navItem("posteingang", "Posteingang")}{navItem("rechnungen", "Rechnungen")}
          {navItem("ratenplaene", "Ratenpläne")}{navItem("bank", "Kontoumsätze")}{navItem("sepa", "SEPA-Läufe")}
          {navItem("vertraege", "Vertragsakten")}{navItem("liquiditaet", "Liquidität")}{navItem("budgets", "Budgets & Soll-Ist")}

          <div className="nav-section">Arbeit &amp; Haushalt</div>
          {navItem("lohn", "Lohn & Nachberechnung")}{navItem("abwesenheiten", "Abwesenheiten")}
          {navItem("kredite", "Kredite & Darlehen")}{navItem("schaeden", "Schadensfälle")}
          {navItem("gesundheit", "Gesundheit")}{navItem("zaehler", "Zählerstände")}
          {navItem("nebenkosten", "Nebenkosten")}{navItem("inventar", "Inventar")}

          <div className="nav-section">Leistungsakten</div>
          {navItem("leistungen", "Fallakten")}{navItem("bescheide", "Bescheide & Vergleich")}
          {navItem("rechtsbehelfe", "Rechtsbehelfe (§ 88)")}{navItem("fristen", "Fristen & Rechner")}
          {navItem("forderungen", "Zahlungen & Forderungen")}{navItem("bg", "BG-Mitglieder")}
          {navItem("checkliste", "Checkliste / Mitwirkung")}{navItem("anhoerungen", "Anhörungen & Sanktionen")}

          <div className="nav-section">Steuer &amp; Schreiben</div>
          {navItem("steuer", "Steuerakten (VZ)")}{navItem("steuervorgaenge", "ELSTER & Vorgänge")}{navItem("schreiben", "Schriftverkehr")}

          <div className="nav-section">System &amp; M365</div>
          {navItem("beteiligte", "Beteiligte & Kontakte")}{navItem("m365", "M365 & Azure Hub")}{navItem("berichte", "Berichte & Audit")}
        </aside>

        <main className="main">
          {!meta ? <div className="muted">Portal wird initialisiert …</div> : (
            <>
              {route === "dashboard" && <DashboardView personId={personId} onNav={nav} toast={toast} />}
              {route === "posteingang" && <PosteingangView meta={meta} personen={personen} personId={personId} vertraege={vertraege} leistungen={leistungen} toast={toast} />}
              {route === "rechnungen" && <RechnungenView meta={meta} personen={personen} beteiligte={beteiligte} vertraege={vertraege} personId={personId} toast={toast} />}
              {route === "ratenplaene" && <RatenplaeneView personen={personen} personId={personId} meta={meta} toast={toast} />}
              {route === "bank" && <BankView personId={personId} rechnungen={rechnungen} vertraege={vertraege} toast={toast} />}
              {route === "sepa" && <SepaView personId={personId} meta={meta} toast={toast} />}
              {route === "vertraege" && <VertraegeView meta={meta} personen={personen} beteiligte={beteiligte} personId={personId} toast={toast} />}
              {route === "liquiditaet" && <LiquiditaetView personId={personId} />}
              {route === "lohn" && <LohnView personen={personen} personId={personId} toast={toast} />}
              {route === "abwesenheiten" && <GenericRegisterView title="Abwesenheiten" subtitle="Urlaub, Krankheit, Gleitzeit & Atteste" endpoint="abwesenheiten" personId={personId} personen={personen} toast={toast}
                columns={[{ key: "art", label: "Art", fmt: "pill" }, { key: "von", label: "Von", fmt: "date" }, { key: "bis", label: "Bis", fmt: "date" }, { key: "tage", label: "Tage" }, { key: "status", label: "Status", fmt: "pill" }]}
                fields={[{ key: "art", label: "Art", type: "select", options: ["Urlaub", "Krankheit", "Homeoffice", "Gleitzeit", "Kind krank", "Sonstiges"] }, { key: "status", label: "Status", type: "select", options: ["Beantragt", "Genehmigt", "Genommen", "Abgelehnt"] }, { key: "von", label: "Von", type: "date" }, { key: "bis", label: "Bis", type: "date" }, { key: "tage", label: "Tage", type: "num" }, { key: "attest", label: "Attest vorhanden?" }]} />}
              {route === "kredite" && <GenericRegisterView title="Kredite & Darlehen" subtitle="Restschuld, Zinssatz, Zinsbindung & Sondertilgungen" endpoint="kredite" personId={personId} personen={personen} toast={toast}
                columns={[{ key: "glaeubiger", label: "Bank / Gläubiger" }, { key: "restschuld", label: "Restschuld", fmt: "eur" }, { key: "monatsrate", label: "Rate", fmt: "eur" }, { key: "zinssatz", label: "Zins %" }, { key: "zinsbindungBis", label: "Zinsbindung", fmt: "date" }]}
                fields={[{ key: "glaeubiger", label: "Bank / Gläubiger" }, { key: "vertragsnummer", label: "Vertragsnr." }, { key: "urspruenglich", label: "Ursprungsbetrag (€)", type: "num" }, { key: "restschuld", label: "Restschuld (€)", type: "num" }, { key: "zinssatz", label: "Zinssatz (%)", type: "num" }, { key: "monatsrate", label: "Monatsrate (€)", type: "num" }, { key: "beginn", label: "Beginn", type: "date" }, { key: "zinsbindungBis", label: "Zinsbindung bis", type: "date" }]} />}
              {route === "schaeden" && <GenericRegisterView title="Versicherungs-Schadensfälle" subtitle="Schadensmeldungen, Leistungen & Zahlungen" endpoint="schaeden" personId={personId} personen={personen} toast={toast}
                columns={[{ key: "versicherer", label: "Versicherer" }, { key: "schadensdatum", label: "Datum", fmt: "date" }, { key: "gefordert", label: "Gefordert", fmt: "eur" }, { key: "ausgezahlt", label: "Ausgezahlt", fmt: "eur" }, { key: "status", label: "Status", fmt: "pill" }]}
                fields={[{ key: "art", label: "Art", type: "select", options: ["Sachschaden", "Haftpflicht", "Rechtsschutz", "Krankheit / Erstattung", "KFZ", "Sonstiges"] }, { key: "versicherer", label: "Versicherer" }, { key: "aktenzeichen", label: "Schadensnr." }, { key: "schadensdatum", label: "Schadensdatum", type: "date" }, { key: "gefordert", label: "Gefordert (€)", type: "num" }, { key: "bewilligt", label: "Bewilligt (€)", type: "num" }, { key: "ausgezahlt", label: "Ausgezahlt (€)", type: "num" }, { key: "selbstbeteiligung", label: "SB (€)", type: "num" }, { key: "status", label: "Status", type: "select", options: ["Gemeldet", "In Prüfung", "Bewilligt", "Teilreguliert", "Abgeschlossen", "Abgelehnt"] }]} />}
              {route === "gesundheit" && <GenericRegisterView title="Gesundheit & Belege" subtitle="Arztbesuche, Rezepte, ICD, Zuzahlungen & Wiedervorlagen" endpoint="gesundheit" personId={personId} personen={personen} toast={toast}
                columns={[{ key: "art", label: "Art", fmt: "pill" }, { key: "arzt", label: "Arzt / Einrichtung" }, { key: "datum", label: "Datum", fmt: "date" }, { key: "icd", label: "ICD" }, { key: "zuzahlung", label: "Zuzahlung", fmt: "eur" }]}
                fields={[{ key: "art", label: "Art", type: "select", options: ["Termin", "Rezept", "Überweisung", "AU-Bescheinigung", "Befund", "Arztrechnung", "Hilfsmittel"] }, { key: "arzt", label: "Arzt / Einrichtung" }, { key: "fachrichtung", label: "Fachrichtung" }, { key: "datum", label: "Datum", type: "date" }, { key: "gueltigBis", label: "Gültig bis", type: "date" }, { key: "icd", label: "ICD-Code" }, { key: "kosten", label: "Kosten (€)", type: "num" }, { key: "zuzahlung", label: "Zuzahlung (€)", type: "num" }]} />}
              {route === "zaehler" && <GenericRegisterView title="Zähler & Ablesungen" subtitle="Strom, Gas, Wasser & Wärme inkl. Tarife" endpoint="zaehler" personId={personId} personen={personen} toast={toast}
                columns={[{ key: "zaehlernummer", label: "Zählernr." }, { key: "medium", label: "Medium", fmt: "pill" }, { key: "raum", label: "Standort" }, { key: "arbeitspreis", label: "€/Einheit", fmt: "eur" }, { key: "abschlag", label: "Abschlag", fmt: "eur" }]}
                fields={[{ key: "zaehlernummer", label: "Zählernummer" }, { key: "medium", label: "Medium", type: "select", options: ["Strom", "Gas", "Kaltwasser", "Warmwasser", "Fernwärme", "Heizöl"] }, { key: "einheit", label: "Einheit" }, { key: "raum", label: "Raum / Standort" }, { key: "arbeitspreis", label: "Arbeitspreis (€)", type: "num" }, { key: "grundpreisMonat", label: "Grundpreis/Mon. (€)", type: "num" }, { key: "abschlag", label: "Abschlag/Mon. (€)", type: "num" }]} />}
              {route === "nebenkosten" && <GenericRegisterView title="Nebenkostenabrechnungen" subtitle="Jahresabrechnungen, Vorauszahlungen & Saldo" endpoint="nebenkosten" personId={personId} personen={personen} toast={toast}
                columns={[{ key: "zeitraumVon", label: "Von", fmt: "date" }, { key: "zeitraumBis", label: "Bis", fmt: "date" }, { key: "gesamtkosten", label: "Gesamt", fmt: "eur" }, { key: "vorauszahlungen", label: "Abschläge", fmt: "eur" }, { key: "ergebnis", label: "Saldo", fmt: "eur" }]}
                fields={[{ key: "zeitraumVon", label: "Von", type: "date" }, { key: "zeitraumBis", label: "Bis", type: "date" }, { key: "wohnflaeche", label: "Wohnfläche (m²)", type: "num" }, { key: "gesamtkosten", label: "Gesamtkosten (€)", type: "num" }, { key: "vorauszahlungen", label: "Vorauszahlungen (€)", type: "num" }, { key: "ergebnis", label: "Nachzahlung (+) / Guthaben (-)", type: "num" }, { key: "neuerAbschlag", label: "Neuer Abschlag (€)", type: "num" }, { key: "status", label: "Status", type: "select", options: ["Eingegangen", "In Prüfung", "Widerspruch", "Akzeptiert", "Erledigt"] }]} />}
              {route === "inventar" && <GenericRegisterView title="Inventar & Garantie" subtitle="Seriennummern, Kaufpreise, Garantie & Wiederbeschaffung" endpoint="inventar" personId={personId} personen={personen} toast={toast}
                columns={[{ key: "inventarNr", label: "Inv.-Nr." }, { key: "kategorie", label: "Kategorie" }, { key: "standort", label: "Standort" }, { key: "kaufpreis", label: "Kaufpreis", fmt: "eur" }, { key: "garantieBis", label: "Garantie bis", fmt: "date" }]}
                fields={[{ key: "inventarNr", label: "Inventar-Nr." }, { key: "kategorie", label: "Kategorie" }, { key: "standort", label: "Standort" }, { key: "hersteller", label: "Hersteller" }, { key: "modell", label: "Modell" }, { key: "seriennummer", label: "Seriennummer" }, { key: "kaufdatum", label: "Kaufdatum", type: "date" }, { key: "kaufpreis", label: "Kaufpreis (€)", type: "num" }, { key: "garantieBis", label: "Garantie bis", type: "date" }, { key: "wiederbeschaffung", label: "Wiederbeschaffung (€)", type: "num" }]} />}
              {route === "budgets" && <GenericRegisterView title="Budgets, Kostenstellen & Soll-Ist" subtitle="Monats-/Jahresbudgets & geplante Cashflows" endpoint="budgets" personId={personId} personen={personen} toast={toast}
                columns={[{ key: "typ", label: "Typ", fmt: "pill" }, { key: "kategorie", label: "Kategorie" }, { key: "kostenstelle", label: "Kostenstelle" }, { key: "sollBetrag", label: "Soll", fmt: "eur" }, { key: "istBetrag", label: "Ist", fmt: "eur" }]}
                fields={[{ key: "typ", label: "Typ", type: "select", options: ["Budget", "Geplanter Cashflow", "Kostenstelle"] }, { key: "jahr", label: "Jahr", type: "num" }, { key: "monat", label: "Monat (1-12)", type: "num" }, { key: "kategorie", label: "Kategorie" }, { key: "kostenstelle", label: "Kostenstelle" }, { key: "sollBetrag", label: "Soll (€)", type: "num" }, { key: "istBetrag", label: "Ist (€)", type: "num" }]} />}
              {route === "leistungen" && <LeistungsaktenView meta={meta} personen={personen} beteiligte={beteiligte} personId={personId} toast={toast} />}
              {route === "bescheide" && <BescheideView personId={personId} meta={meta} personen={personen} toast={toast} />}
              {route === "rechtsbehelfe" && <RechtsbehelfeView meta={meta} personId={personId} toast={toast} />}
              {route === "fristen" && <FristenView meta={meta} personId={personId} toast={toast} />}
              {route === "forderungen" && <ForderungenView personId={personId} meta={meta} personen={personen} toast={toast} />}
              {route === "bg" && <GenericRegisterView title="Bedarfsgemeinschaft (BG-Mitglieder)" subtitle="Rollen, Geburtsdaten, Einkommen, Mehrbedarf & Kindergeld" endpoint="bg-mitglieder" personId={personId} personen={personen} toast={toast}
                columns={[{ key: "rolle", label: "Rolle", fmt: "pill" }, { key: "geburtsdatum", label: "Geb.", fmt: "date" }, { key: "brutto", label: "Brutto", fmt: "eur" }, { key: "netto", label: "Netto", fmt: "eur" }, { key: "mehrbedarf", label: "Mehrbedarf", fmt: "eur" }]}
                fields={[{ key: "rolle", label: "Rolle", type: "select", options: ["Antragsteller/in", "Partner/in", "Kind", "Haushaltsmitglied"] }, { key: "geburtsdatum", label: "Geburtsdatum", type: "date" }, { key: "eintritt", label: "Eintritt", type: "date" }, { key: "brutto", label: "Brutto (€)", type: "num" }, { key: "netto", label: "Netto (€)", type: "num" }, { key: "mehrbedarf", label: "Mehrbedarf (€)", type: "num" }, { key: "kindergeld", label: "Kindergeld?" }]} />}
              {route === "checkliste" && <GenericRegisterView title="Checkliste & Mitwirkungspflichten" subtitle="Angeforderte Nachweise & Einreichungsstatus je Leistungsakte" endpoint="checkliste" personId={personId} personen={personen} toast={toast}
                columns={[{ key: "gruppe", label: "Gruppe" }, { key: "pflicht", label: "Pflicht" }, { key: "eingereichtAm", label: "Eingereicht", fmt: "date" }, { key: "status", label: "Status", fmt: "pill" }]}
                fields={[{ key: "gruppe", label: "Gruppe" }, { key: "pflicht", label: "Pflicht?", type: "select", options: ["Ja", "Nein"] }, { key: "status", label: "Status", type: "select", options: ["Offen", "In Beschaffung", "Eingereicht", "Erledigt"] }, { key: "eingereichtAm", label: "Eingereicht am", type: "date" }]} />}
              {route === "anhoerungen" && <GenericRegisterView title="Anhörungen, Sanktionen & Akteneinsicht" subtitle="§ 24 SGB X Anhörungen, Minderungen & Akteneinsichtsgesuche" endpoint="anhoerungen-sanktionen" personId={personId} personen={personen} toast={toast}
                columns={[{ key: "typ", label: "Typ", fmt: "pill" }, { key: "datum", label: "Datum", fmt: "date" }, { key: "fristBis", label: "Frist bis", fmt: "date" }, { key: "betrag", label: "Betrag", fmt: "eur" }, { key: "status", label: "Status", fmt: "pill" }]}
                fields={[{ key: "typ", label: "Typ", type: "select", options: ["Anhörung (§ 24 SGB X)", "Sanktion / Minderung", "Akteneinsicht (§ 25 SGB X)"] }, { key: "datum", label: "Datum", type: "date" }, { key: "fristBis", label: "Frist bis", type: "date" }, { key: "prozent", label: "Minderung (%)", type: "num" }, { key: "betrag", label: "Betrag (€)", type: "num" }, { key: "status", label: "Status", type: "select", options: ["Offen", "Beantwortet", "Wirksam", "Aufgehoben", "Erledigt"] }]} />}
              {route === "steuer" && <SteuerView personen={personen} personId={personId} toast={toast} />}
              {route === "steuervorgaenge" && <GenericRegisterView title="Steuer-Vorgänge, Belege & ELSTER-Abruf" subtitle="TaxStep, TaxItem & TaxSlip (VaSt) nach Veranlagungszeitraum" endpoint="steuer-vorgaenge" personId={personId} personen={personen} toast={toast}
                columns={[{ key: "vz", label: "VZ", fmt: "pill" }, { key: "typ", label: "Typ", fmt: "pill" }, { key: "bereich", label: "Bereich" }, { key: "datum", label: "Datum", fmt: "date" }, { key: "betrag", label: "Betrag", fmt: "eur" }]}
                fields={[{ key: "vz", label: "Veranlagungszeitraum (VZ)" }, { key: "typ", label: "Typ", type: "select", options: ["ELSTER-Beleg (TaxSlip)", "Steuerbeleg (TaxItem)", "Verfahrensschritt (TaxStep)"] }, { key: "bereich", label: "Bereich (z. B. Anlage N, Vorsorge, Werbungskosten)" }, { key: "datum", label: "Datum", type: "date" }, { key: "betrag", label: "Betrag (€)", type: "num" }, { key: "quelle", label: "Quelle" }, { key: "status", label: "Status", type: "select", options: ["Erfasst", "Geprüft", "Übernommen", "Offen"] }]} />}
              {route === "schreiben" && <SchreibenView beteiligte={beteiligte} personId={personId} toast={toast} />}
              {route === "beteiligte" && <BeteiligteView toast={toast} />}
              {route === "m365" && <M365HubView personId={personId} toast={toast} />}
              {route === "berichte" && <BerichteAuditView personId={personId} />}
            </>
          )}
        </main>
      </div>

      {cmdOpen && <CommandPalette entries={cmdEntries} personId={personId} onNav={nav} onClose={() => setCmdOpen(false)} />}
      {newPersonOpen && (
        <Modal title="Neue Person / Haushalt anlegen" size="sm" onClose={() => setNewPersonOpen(false)} footer={
          <>
            <button className="btn" onClick={() => setNewPersonOpen(false)}>Abbrechen</button>
            <button className="btn btn-primary" onClick={async () => {
              if (!newPersonName.trim()) return;
              try {
                const r = await api.createPerson({ name: newPersonName.trim(), rolle: "Haushaltsmitglied" });
                setPersonen(await api.personen()); setPersonId(r.id); setNewPersonName(""); setNewPersonOpen(false);
                toast("Person angelegt", "ok");
              } catch (e: any) { toast(e.message, "err"); }
            }}>Anlegen</button>
          </>
        }>
          <div className="field"><label>Name</label><input className="input" autoFocus value={newPersonName} onChange={(e) => setNewPersonName(e.target.value)} /></div>
        </Modal>
      )}
      <Toasts items={toasts} />
    </div>
  );
}

createRoot(document.getElementById("root")!).render(<App />);

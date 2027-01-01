import React, { useCallback, useEffect, useMemo, useState } from "react";
import { createRoot } from "react-dom/client";
import { AkteWindowHost } from "./akte_windows";
import {
  api, Beteiligter, Leistungsakte, Meta, openAkteFenster, Person, Rechnung,
  safeGetHash, safeSetHash, safeStorageGet, safeStorageSet,
  Steuerakte, Vertrag, ViewMode,
} from "./api";
import { CmdEntry, CommandPalette } from "./command_palette";
import { EAktenSchrankView } from "./eakte";
import {
  AbwesenheitenView, GenericRegisterView, GesundheitView, LohnView,
  M365HubView, NebenkostenView, SchaedenView, VersicherungenView, ZaehlerView,
} from "./extended_views";
import {
  BankView, DashboardView, LiquiditaetView, PosteingangView,
  RatenplaeneView, RechnungenView, SepaView, VertraegeView,
} from "./invoice_views";
import {
  BescheideView, BeteiligteView, ForderungenView, FristenView,
  LeistungsaktenView, RechtsbehelfeView,
} from "./leistungen_views";
import { BerichteAuditView, SchreibenView, SteuerView } from "./steuer_schreiben_views";
import "./styles.css";
import { AppGridIcon, Modal, ToastItem, Toasts } from "./ui";

class ViewErrorBoundary extends React.Component<{ routeKey: string; children: React.ReactNode }, { error: Error | null }> {
  constructor(props: { routeKey: string; children: React.ReactNode }) {
    super(props);
    this.state = { error: null };
  }
  static getDerivedStateFromError(error: Error) {
    return { error };
  }
  componentDidUpdate(prevProps: { routeKey: string }) {
    if (prevProps.routeKey !== this.props.routeKey && this.state.error) {
      this.setState({ error: null });
    }
  }
  render() {
    if (this.state.error) {
      return (
        <div className="panel" style={{ padding: 20, margin: 16 }}>
          <h3 style={{ marginTop: 0 }}>Ansicht konnte nicht geladen werden</h3>
          <p className="muted">{String(this.state.error.message || this.state.error)}</p>
          <button className="btn btn-primary" onClick={() => this.setState({ error: null })}>Erneut versuchen</button>
        </div>
      );
    }
    return this.props.children;
  }
}

type AppTheme = "invoice" | "leistungen" | "steuer";

const ROUTE_THEME: Record<string, AppTheme> = {
  dashboard: "invoice", eakten: "invoice", posteingang: "invoice", rechnungen: "invoice", ratenplaene: "invoice",
  bank: "invoice", sepa: "invoice", vertraege: "invoice", liquiditaet: "invoice",
  lohn: "invoice", abwesenheiten: "invoice", versicherungen: "invoice", schaeden: "invoice",
  kredite: "invoice", gesundheit: "invoice", zaehler: "invoice", nebenkosten: "invoice",
  inventar: "invoice", budgets: "invoice",
  leistungen: "leistungen", bescheide: "leistungen", rechtsbehelfe: "leistungen",
  fristen: "leistungen", forderungen: "leistungen", beteiligte: "leistungen",
  bg: "leistungen", checkliste: "leistungen", anhoerungen: "leistungen",
  steuer: "steuer", steuervorgaenge: "steuer", schreiben: "steuer", berichte: "invoice", m365: "invoice",
};

const MODUL_THEME: Record<string, AppTheme> = {
  leistungen: "leistungen", bescheide: "leistungen", rechtsbehelfe: "leistungen",
  fristen: "leistungen", forderungen: "leistungen", "bg-mitglieder": "leistungen",
  checkliste: "leistungen", "anhoerungen-sanktionen": "leistungen",
  steuer: "steuer", "steuer-vorgaenge": "steuer",
};

const APP_META: Record<AppTheme, { name: string; sub: string; color: string; home: string }> = {
  invoice: { name: "InvoiceDesk", sub: "Finanzen, Verträge, Versicherungen, Haushalt & eAkten", color: "#1E293B", home: "dashboard" },
  leistungen: { name: "Leistungsakten", sub: "Fallakten (PROSOZ/COLIBRI/A2LL), BG, KdU & § 88 SGG", color: "#134E4A", home: "leistungen" },
  steuer: { name: "Steuerakten", sub: "AO/EStG-Anlagen, Auto-Import, eAkte & Schriftverkehr", color: "#1B365D", home: "steuer" },
};

function parseStandaloneWindow(rawRoute: string): { modul: string; recordId: number | "neu" } | null {
  if (!rawRoute.startsWith("fenster/")) return null;
  const parts = rawRoute.split("/");
  if (parts.length < 3) return null;
  const modul = decodeURIComponent(parts[1] || "vertraege");
  const idRaw = parts[2];
  return { modul, recordId: idRaw === "neu" ? "neu" : Number(idRaw || 0) };
}

function App() {
  const [route, setRoute] = useState(() => (safeGetHash().replace(/^#\/?/, "") || "dashboard"));
  const [meta, setMeta] = useState<Meta | null>(null);
  const [personen, setPersonen] = useState<Person[]>([]);
  const [beteiligte, setBeteiligte] = useState<Beteiligter[]>([]);
  const [vertraege, setVertraege] = useState<Vertrag[]>([]);
  const [rechnungen, setRechnungen] = useState<Rechnung[]>([]);
  const [leistungen, setLeistungen] = useState<Leistungsakte[]>([]);
  const [steuerakten, setSteuerakten] = useState<Steuerakte[]>([]);
  const [personId, setPersonId] = useState(0);
  const [compact, setCompact] = useState(() => safeStorageGet("id_compact") === "1");
  const [winMode, setWinMode] = useState<"popup" | "floating">(() => (safeStorageGet("id_win_mode") === "floating" ? "floating" : "popup"));
  const [overlayWin, setOverlayWin] = useState<{ modul: string; recordId: number | "neu" } | null>(null);
  const viewMode: ViewMode = "360";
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
    setOverlayWin(null);
    setRoute(r);
    safeSetHash(`#/${r}`);
    setSwitcherOpen(false);
  }, []);

  const refreshContext = useCallback(() => {
    api.vertraege(personId).then(setVertraege).catch(() => {});
    api.rechnungen(personId).then(setRechnungen).catch(() => {});
    api.leistungen(personId).then(setLeistungen).catch(() => {});
    api.steuer(personId).then(setSteuerakten).catch(() => {});
    api.beteiligte().then(setBeteiligte).catch(() => {});
  }, [personId]);

  useEffect(() => {
    api.meta().then(setMeta).catch((e) => toast(`Meta-Fehler: ${e.message}`, "err"));
    api.personen().then(setPersonen).catch(() => {});
    api.beteiligte().then(setBeteiligte).catch(() => {});
  }, [toast]);

  useEffect(() => { refreshContext(); }, [refreshContext]);

  useEffect(() => {
    const onHash = () => setRoute(safeGetHash().replace(/^#\/?/, "") || "dashboard");
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setCmdOpen((o) => !o); }
    };
    const onOpenWin = (ev: Event) => {
      const d = (ev as CustomEvent).detail;
      if (d?.modul) setOverlayWin({ modul: d.modul, recordId: d.recordId ?? "neu" });
    };
    const onDataChanged = () => refreshContext();
    const onMessage = (ev: MessageEvent) => {
      if (ev.data?.type === "id365-data-changed") {
        refreshContext();
        window.dispatchEvent(new CustomEvent("id365-data-changed", { detail: ev.data }));
      } else if (ev.data?.type === "id365-nav" && ev.data?.route) {
        nav(ev.data.route);
      }
    };
    let bc: BroadcastChannel | null = null;
    try {
      if (typeof BroadcastChannel !== "undefined") {
        bc = new BroadcastChannel("id365_live_sync");
        bc.onmessage = (ev) => {
          if (ev.data?.type === "id365-data-changed") {
            refreshContext();
            window.dispatchEvent(new CustomEvent("id365-data-changed", { detail: ev.data }));
          }
        };
      }
    } catch { /* ignore */ }

    window.addEventListener("hashchange", onHash);
    window.addEventListener("keydown", onKey);
    window.addEventListener("id365-open-window", onOpenWin);
    window.addEventListener("id365-data-changed", onDataChanged);
    window.addEventListener("message", onMessage);
    return () => {
      window.removeEventListener("hashchange", onHash);
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("id365-open-window", onOpenWin);
      window.removeEventListener("id365-data-changed", onDataChanged);
      window.removeEventListener("message", onMessage);
      try { bc?.close(); } catch { /* ignore */ }
    };
  }, [nav, refreshContext]);

  const standaloneWin = parseStandaloneWindow(route);
  const theme: AppTheme = standaloneWin
    ? (MODUL_THEME[standaloneWin.modul] || "invoice")
    : (ROUTE_THEME[route] || "invoice");

  useEffect(() => {
    document.documentElement.setAttribute("data-app", theme);
    document.documentElement.setAttribute("data-compact", compact ? "true" : "false");
  }, [theme, compact]);

  const navEntries: [string, string, string][] = [
    ["dashboard", "Übersicht", "InvoiceDesk"], ["eakten", "📁 eAkten-Schrank (DMS)", "InvoiceDesk"],
    ["posteingang", "Posteingang", "InvoiceDesk"], ["rechnungen", "Rechnungen", "InvoiceDesk"],
    ["ratenplaene", "Ratenpläne", "InvoiceDesk"], ["bank", "Kontoumsätze", "InvoiceDesk"],
    ["sepa", "SEPA-Zahlungsläufe", "InvoiceDesk"], ["vertraege", "Vertragsakten (360°)", "InvoiceDesk"],
    ["liquiditaet", "Liquidität", "InvoiceDesk"], ["budgets", "Budgets & Soll-Ist", "InvoiceDesk"],
    ["lohn", "Lohn & Jahreskonto", "Arbeit"], ["abwesenheiten", "Abwesenheiten & Urlaub", "Arbeit"],
    ["versicherungen", "Versicherungen (Policen)", "Haushalt"], ["schaeden", "Schadensfälle", "Haushalt"],
    ["gesundheit", "Gesundheit (§ 62 SGB V)", "Haushalt"], ["zaehler", "Zählerstände", "Haushalt"],
    ["nebenkosten", "Nebenkosten (§ 2 BetrKV)", "Haushalt"], ["kredite", "Kredite & Darlehen", "Haushalt"],
    ["inventar", "Inventar & Garantie", "Haushalt"],
    ["leistungen", "Fallakten (PROSOZ/A2LL)", "Leistungsakten"], ["bescheide", "Bescheide & Vergleich", "Leistungsakten"],
    ["rechtsbehelfe", "Rechtsbehelfe (§ 88)", "Leistungsakten"], ["fristen", "Fristen & Rechner", "Leistungsakten"],
    ["forderungen", "Zahlungen & Forderungen", "Leistungsakten"], ["bg", "BG-Mitglieder", "Leistungsakten"],
    ["checkliste", "Checkliste / Mitwirkung", "Leistungsakten"], ["anhoerungen", "Anhörungen & Sanktionen", "Leistungsakten"],
    ["steuer", "Steuerakten (AO/EStG)", "Steuer"], ["steuervorgaenge", "ELSTER & Steuerposten", "Steuer"],
    ["schreiben", "Schriftverkehr (DIN 5008)", "Steuer"], ["beteiligte", "Beteiligte & Kontakte", "System"],
    ["m365", "M365 & Azure Hub", "System"], ["berichte", "Berichte & Audit", "System"],
  ];

  const cmdEntries = useMemo<CmdEntry[]>(() => [
    ...navEntries.map(([id, label, group]) => ({ id: `n-${id}`, label, group, action: () => nav(id) })),
    { id: "new-vertrag", label: "+ Neue Vertragsakte im eigenen Fenster öffnen ↗", group: "Neu", action: () => openAkteFenster("vertraege", "neu") },
    { id: "new-rechnung", label: "+ Neue Rechnung im eigenen Fenster öffnen ↗", group: "Neu", action: () => openAkteFenster("rechnungen", "neu") },
    { id: "new-fallakte", label: "+ Neue PROSOZ/A2LL-Fallakte im eigenen Fenster öffnen ↗", group: "Neu", action: () => openAkteFenster("leistungen", "neu") },
    { id: "new-steuerakte", label: "+ Neue Steuerakte (AO/EStG) im eigenen Fenster öffnen ↗", group: "Neu", action: () => openAkteFenster("steuer", "neu") },
    ...personen.map((p) => ({ id: `p-${p.id}`, label: `Person: ${p.name}`, group: "Person", action: () => setPersonId(p.id) })),
    { id: "p-all", label: "Alle Personen / Haushalt", group: "Person", action: () => setPersonId(0) },
  ], [nav, personen]);

  const navItem = (id: string, label: string) => (
    <button key={id} className={`nav-item ${route === id ? "active" : ""}`} onClick={() => nav(id)}>{label}</button>
  );

  // ECHTES EIGENSTÄNDIGES BROWSER-AKTENFENSTER (#/fenster/<modul>/<id>)
  if (standaloneWin) {
    return (
      <ViewErrorBoundary routeKey={route}>
        {!meta ? (
          <div style={{ padding: 32 }} className="muted">Aktenfenster wird geladen …</div>
        ) : (
          <AkteWindowHost
            standalone={true}
            modul={standaloneWin.modul}
            recordId={standaloneWin.recordId}
            meta={meta}
            personen={personen}
            beteiligte={beteiligte}
            vertraege={vertraege}
            rechnungen={rechnungen}
            leistungen={leistungen}
            steuerakten={steuerakten}
            defaultPersonId={personId}
            onClose={() => {
              try { window.close(); } catch { /* ignore */ }
              setTimeout(() => {
                if (!window.closed) nav("dashboard");
              }, 120);
            }}
            onSaved={() => refreshContext()}
            onNavMain={(targetRoute) => {
              try {
                if (window.opener && !window.opener.closed) {
                  window.opener.postMessage({ type: "id365-nav", route: targetRoute }, "*");
                  window.opener.focus();
                  window.close();
                  return;
                }
              } catch { /* ignore */ }
              nav(targetRoute);
            }}
            toast={toast}
          />
        )}
        <Toasts items={toasts} />
      </ViewErrorBoundary>
    );
  }

  return (
    <div className="shell">
      <header className="topbar">
        <button className="icon-btn" title="Anwendung wechseln" onClick={() => setSwitcherOpen((o) => !o)}><AppGridIcon /></button>
        <div className="topbar-brand"><span>{APP_META[theme].name}</span><span className="topbar-sub">{APP_META[theme].sub}</span></div>
        <div className="topbar-spacer" />
        <button className={`topbar-pill ${route === "eakten" ? "active" : ""}`} onClick={() => nav("eakten")} title="Zentraler elektronischer Aktenschrank über alle Module">
          📁 eAkten-Schrank
        </button>
        <select className="topbar-select" value={personId} onChange={(e) => { if (e.target.value === "__new__") { setNewPersonOpen(true); return; } setPersonId(Number(e.target.value)); }}>
          <option value={0}>Alle Personen / Haushalt</option>
          {personen.map((p) => <option key={p.id} value={p.id}>{p.name} ({p.rolle})</option>)}
          <option value="__new__">+ Neue Person anlegen …</option>
        </select>
        <button
          className={`topbar-pill ${winMode === "popup" ? "active" : ""}`}
          title="Bestimmt, ob Detail- & Bearbeitungsmasken als echtes separates Browser-Fenster (window.open) oder als vollflächiges abgedocktes Arbeitsfenster starten"
          onClick={() => {
            const nxt = winMode === "popup" ? "floating" : "popup";
            setWinMode(nxt);
            safeStorageSet("id_win_mode", nxt);
          }}
        >
          Masken: {winMode === "popup" ? "Neues Browser-Fenster ↗" : "Großes Arbeitsfenster"}
        </button>
        <button className="topbar-pill" onClick={() => setCmdOpen(true)}>Suche <span style={{ opacity: 0.75 }}>Strg+K</span></button>
        <button className="topbar-pill" onClick={() => { const n = !compact; setCompact(n); safeStorageSet("id_compact", n ? "1" : "0"); }}>{compact ? "Kompakt" : "Standard"}</button>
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
          <div className="nav-section">InvoiceDesk &amp; DMS</div>
          {navItem("dashboard", "Übersicht")}
          {navItem("eakten", "📁 eAkten-Schrank (DMS)")}
          {navItem("posteingang", "Posteingang")}{navItem("rechnungen", "Rechnungen")}
          {navItem("ratenplaene", "Ratenpläne")}{navItem("bank", "Kontoumsätze")}{navItem("sepa", "SEPA-Läufe")}
          {navItem("vertraege", "Vertragsakten (360°)")}{navItem("liquiditaet", "Liquidität")}{navItem("budgets", "Budgets & Soll-Ist")}

          <div className="nav-section">Arbeit, Versicherung &amp; Haushalt</div>
          {navItem("lohn", "Lohn & Jahreskonto")}{navItem("abwesenheiten", "Abwesenheiten & Urlaub")}
          {navItem("versicherungen", "Versicherungen (Policen)")}{navItem("schaeden", "Schadensfälle")}
          {navItem("gesundheit", "Gesundheit (§ 62 SGB V)")}{navItem("zaehler", "Zählerstände")}
          {navItem("nebenkosten", "Nebenkosten (§ 2 BetrKV)")}{navItem("kredite", "Kredite & Darlehen")}{navItem("inventar", "Inventar & Garantie")}

          <div className="nav-section">Leistungsakten (SGB)</div>
          {navItem("leistungen", "Fallakten (PROSOZ/A2LL)")}{navItem("bescheide", "Bescheide & Vergleich")}
          {navItem("rechtsbehelfe", "Rechtsbehelfe (§ 88)")}{navItem("fristen", "Fristen & Rechner")}
          {navItem("forderungen", "Zahlungen & Forderungen")}{navItem("bg", "BG-Mitglieder")}
          {navItem("checkliste", "Checkliste / Mitwirkung")}{navItem("anhoerungen", "Anhörungen & Sanktionen")}

          <div className="nav-section">Steuer (AO/EStG) &amp; Briefe</div>
          {navItem("steuer", "Steuerakten (VZ)")}{navItem("steuervorgaenge", "ELSTER & Steuerposten")}{navItem("schreiben", "Schriftverkehr")}

          <div className="nav-section">System &amp; M365</div>
          {navItem("beteiligte", "Beteiligte & Kontakte")}{navItem("m365", "M365 & Azure Hub")}{navItem("berichte", "Berichte & Audit")}
        </aside>

        <main className="main">
          <ViewErrorBoundary routeKey={route}>
          {!meta ? <div className="muted">Portal wird initialisiert …</div> : (
            <>
              {route === "dashboard" && <DashboardView personId={personId} onNav={nav} toast={toast} />}
              {route === "eakten" && <EAktenSchrankView personId={personId} toast={toast} />}
              {route === "posteingang" && <PosteingangView meta={meta} personen={personen} personId={personId} vertraege={vertraege} leistungen={leistungen} toast={toast} />}
              {route === "rechnungen" && <RechnungenView meta={meta} personen={personen} beteiligte={beteiligte} vertraege={vertraege} personId={personId} viewMode={viewMode} onNav={nav} toast={toast} />}
              {route === "ratenplaene" && <RatenplaeneView personen={personen} personId={personId} meta={meta} toast={toast} />}
              {route === "bank" && <BankView personId={personId} rechnungen={rechnungen} vertraege={vertraege} toast={toast} />}
              {route === "sepa" && <SepaView personId={personId} meta={meta} toast={toast} />}
              {route === "vertraege" && <VertraegeView meta={meta} personen={personen} beteiligte={beteiligte} personId={personId} viewMode={viewMode} onNav={nav} onChanged={refreshContext} toast={toast} />}
              {route === "liquiditaet" && <LiquiditaetView personId={personId} />}

              {route === "lohn" && <LohnView personen={personen} vertraege={vertraege} personId={personId} viewMode={viewMode} onNav={nav} toast={toast} />}
              {route === "abwesenheiten" && <AbwesenheitenView personen={personen} vertraege={vertraege} personId={personId} viewMode={viewMode} onNav={nav} toast={toast} />}
              {route === "versicherungen" && <VersicherungenView meta={meta} personen={personen} beteiligte={beteiligte} personId={personId} onNav={nav} onChanged={refreshContext} toast={toast} />}
              {route === "schaeden" && <SchaedenView personen={personen} vertraege={vertraege} rechnungen={rechnungen} personId={personId} viewMode={viewMode} onNav={nav} toast={toast} />}
              {route === "gesundheit" && <GesundheitView personen={personen} vertraege={vertraege} rechnungen={rechnungen} personId={personId} viewMode={viewMode} onNav={nav} toast={toast} />}
              {route === "zaehler" && <ZaehlerView personen={personen} vertraege={vertraege} personId={personId} meta={meta} viewMode={viewMode} onNav={nav} toast={toast} />}
              {route === "nebenkosten" && <NebenkostenView personen={personen} vertraege={vertraege} leistungen={leistungen} personId={personId} viewMode={viewMode} onNav={nav} toast={toast} />}

              {route === "kredite" && <GenericRegisterView title="Kredite & Darlehen" subtitle="Restschuld, Zinssatz, Zinsbindung, Vertragsverknüpfung & Kredit-eAkte" endpoint="kredite" linkType="vertrag" vertraege={vertraege} viewMode={viewMode} onNav={nav} personId={personId} personen={personen} toast={toast}
                columns={[{ key: "glaeubiger", label: "Bank / Gläubiger" }, { key: "restschuld", label: "Restschuld", fmt: "eur" }, { key: "monatsrate", label: "Rate", fmt: "eur" }, { key: "zinssatz", label: "Zins %" }, { key: "zinsbindungBis", label: "Zinsbindung", fmt: "date" }]} />}
              {route === "inventar" && <GenericRegisterView title="Inventar, Hausrat & Garantie" subtitle="Seriennummern, Kaufpreise, Garantie & Kaufbeleg-eAkte (für Hausratpolice)" endpoint="inventar" linkType="vertrag" vertraege={vertraege} viewMode={viewMode} onNav={nav} personId={personId} personen={personen} toast={toast}
                columns={[{ key: "inventarNr", label: "Inv.-Nr." }, { key: "kategorie", label: "Kategorie" }, { key: "standort", label: "Standort" }, { key: "kaufpreis", label: "Kaufpreis", fmt: "eur" }, { key: "garantieBis", label: "Garantie bis", fmt: "date" }]} />}
              {route === "budgets" && <GenericRegisterView title="Budgets, Kostenstellen & Soll-Ist" subtitle="Monats-/Jahresbudgets & geplante Cashflows inkl. Belegakte" endpoint="budgets" viewMode={viewMode} personId={personId} personen={personen} toast={toast}
                columns={[{ key: "typ", label: "Typ", fmt: "pill" }, { key: "kategorie", label: "Kategorie" }, { key: "kostenstelle", label: "Kostenstelle" }, { key: "sollBetrag", label: "Soll", fmt: "eur" }, { key: "istBetrag", label: "Ist", fmt: "eur" }]} />}

              {route === "leistungen" && <LeistungsaktenView meta={meta} personen={personen} beteiligte={beteiligte} personId={personId} viewMode={viewMode} onNav={nav} onChanged={refreshContext} toast={toast} />}
              {route === "bescheide" && <BescheideView personId={personId} meta={meta} personen={personen} toast={toast} />}
              {route === "rechtsbehelfe" && <RechtsbehelfeView meta={meta} personId={personId} toast={toast} />}
              {route === "fristen" && <FristenView meta={meta} personId={personId} toast={toast} />}
              {route === "forderungen" && <ForderungenView personId={personId} meta={meta} personen={personen} toast={toast} />}
              {route === "bg" && <GenericRegisterView title="Bedarfsgemeinschaft (BG-Mitglieder)" subtitle="Fallaktenübergreifendes Verzeichnis der BG-Mitglieder, Einkommen & Mehrbedarfe" endpoint="bg-mitglieder" linkType="leistung" leistungen={leistungen} viewMode={viewMode} personId={personId} personen={personen} toast={toast}
                columns={[{ key: "rolle", label: "Rolle", fmt: "pill" }, { key: "geburtsdatum", label: "Geb.", fmt: "date" }, { key: "brutto", label: "Brutto", fmt: "eur" }, { key: "netto", label: "Netto", fmt: "eur" }, { key: "mehrbedarf", label: "Mehrbedarf", fmt: "eur" }]} />}
              {route === "checkliste" && <GenericRegisterView title="Checkliste & Mitwirkungspflichten (§§ 60–66 SGB I)" subtitle="Angeforderte Nachweise & Einreichungsstatus je Fallakte inkl. Nachweis-eAkte" endpoint="checkliste" linkType="leistung" leistungen={leistungen} viewMode={viewMode} personId={personId} personen={personen} toast={toast}
                columns={[{ key: "gruppe", label: "Gruppe" }, { key: "pflicht", label: "Pflicht" }, { key: "eingereichtAm", label: "Eingereicht", fmt: "date" }, { key: "status", label: "Status", fmt: "pill" }]} />}
              {route === "anhoerungen" && <GenericRegisterView title="Anhörungen, Minderungen & Akteneinsicht" subtitle="§ 24 SGB X Anhörungen, § 31 SGB II Leistungsminderungen & § 25 SGB X Akteneinsicht" endpoint="anhoerungen-sanktionen" linkType="leistung" leistungen={leistungen} viewMode={viewMode} personId={personId} personen={personen} toast={toast}
                columns={[{ key: "typ", label: "Typ", fmt: "pill" }, { key: "datum", label: "Datum", fmt: "date" }, { key: "fristBis", label: "Frist bis", fmt: "date" }, { key: "betrag", label: "Betrag", fmt: "eur" }, { key: "status", label: "Status", fmt: "pill" }]} />}

              {route === "steuer" && <SteuerView meta={meta} personen={personen} personId={personId} viewMode={viewMode} onNav={nav} onChanged={refreshContext} toast={toast} />}
              {route === "steuervorgaenge" && <GenericRegisterView title="ELSTER-Belege (VaSt), Steuerposten & Prüfschritte" subtitle="Alle TaxSlip-, TaxItem- & TaxStep-Einträge verknüpft mit Steuerakten & Beleg-eAkte" endpoint="steuer-vorgaenge" linkType="steuer" steuerakten={steuerakten} viewMode={viewMode} personId={personId} personen={personen} toast={toast}
                columns={[{ key: "vz", label: "VZ", fmt: "pill" }, { key: "typ", label: "Typ", fmt: "pill" }, { key: "bereich", label: "ESt-Anlage / Bereich" }, { key: "datum", label: "Datum", fmt: "date" }, { key: "betrag", label: "Betrag", fmt: "eur" }]} />}
              {route === "schreiben" && <SchreibenView beteiligte={beteiligte} personId={personId} toast={toast} />}
              {route === "beteiligte" && <BeteiligteView onChanged={() => api.beteiligte().then(setBeteiligte)} toast={toast} />}
              {route === "m365" && <M365HubView personId={personId} toast={toast} />}
              {route === "berichte" && <BerichteAuditView personId={personId} />}
            </>
          )}
          </ViewErrorBoundary>
        </main>
      </div>

      {/* FALLBACK / GROSSES ABGEDOCKTES AKTENFENSTER (wenn Popup im Sandbox-Iframe blockiert oder 'Großes Arbeitsfenster' gewählt) */}
      {overlayWin && meta && (
        <AkteWindowHost
          standalone={false}
          modul={overlayWin.modul}
          recordId={overlayWin.recordId}
          meta={meta}
          personen={personen}
          beteiligte={beteiligte}
          vertraege={vertraege}
          rechnungen={rechnungen}
          leistungen={leistungen}
          steuerakten={steuerakten}
          defaultPersonId={personId}
          onClose={() => setOverlayWin(null)}
          onSaved={() => refreshContext()}
          onNavMain={(r) => { setOverlayWin(null); nav(r); }}
          toast={toast}
        />
      )}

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

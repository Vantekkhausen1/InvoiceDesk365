// Typisierter REST-Client für InvoiceDesk, Leistungsakten & Steuerakten (360°-Ausbau)

export type ViewMode = "360" | "klassisch";

export interface AktenFeld {
  key: string;
  label: string;
  kind: string;
  options: string[];
  placeholder: string;
  spCol?: string | null;
  contactField?: string | null;
}

export interface AktenTyp {
  id: string;
  label: string;
  kategorie: string;
  akteBezeichnung: string;
  basisStatus: string[];
  fields: AktenFeld[];
}

export interface Meta {
  ok: boolean;
  sharepointConnected: boolean;
  siteUrl: string;
  lists: string[];
  today: string;
  rules: {
    kategorien: string[];
    belegarten: string[];
    dokumentarten: string[];
    leistungsarten: string[];
    rechtsbehelf_arten: string[];
    einstellungen: Record<string, unknown>;
  };
  aktentypen: AktenTyp[];
  sender: Record<string, string>;
  hasBankConfigured: boolean;
}

export interface Person {
  id: number;
  name: string;
  kuerzel: string;
  typ: string;
  rolle: string;
  haushalt: string;
  geburtsdatum: string;
  steuerId: string;
  standardIbanMaskiert: string;
  standardBic: string;
  hatBankdaten: boolean;
  email: string;
  aktiv: boolean;
  notizen: string;
}

export interface Beteiligter {
  id: number;
  name: string;
  art: string;
  kategorie: string;
  kundennummer: string;
  aktenzeichen: string;
  anschrift: string;
  email: string;
  telefon: string;
  fax: string;
  ibanMaskiert: string;
  iban: string;
  bic: string;
  notizen: string;
}

export interface Rechnung {
  id: number;
  rechnungsNr: string;
  titel: string;
  belegart: string;
  glaeubiger: string;
  rechnungsnummer: string;
  rechnungsdatum: string;
  faelligAm: string;
  betrag: number;
  status: string;
  sepaFreigegeben: boolean;
  sepaFreigabeAm: string;
  sepaLaufId: number;
  iban: string;
  ibanMaskiert: string;
  bic: string;
  verwendungszweck: string;
  periode: string;
  belegLink: string;
  driveItemId: string;
  dateiname: string;
  vertragId: number;
  leistungsakteId: number;
  beteiligterId: number;
  personId: number;
  personName: string;
  kategorie: string;
  zusatzdaten: Record<string, any>;
  notizen: string;
}

export interface RateItem {
  nr: number;
  faelligAm: string;
  planBetrag: number;
  gezahltBetrag: number;
  gezahltAm: string;
  status: string;
  hinweis: string;
}

export interface Ratenplan {
  id: number;
  planNr: string;
  titel: string;
  glaeubiger: string;
  aktenzeichen: string;
  gesamtbetrag: number;
  rateBetrag: number;
  anzahlRaten: number;
  ersteRateAm: string;
  status: string;
  rechnungId: number;
  personId: number;
  personName: string;
  raten: RateItem[];
  summary: {
    planSumme: number;
    gezahltSumme: number;
    restbetrag: number;
    anzahlRaten: number;
    offeneRaten: number;
    naechsteRate: RateItem | null;
    status: string;
  };
  notizen: string;
}

export interface BankTx {
  id: number;
  titel: string;
  buchungsdatum: string;
  wertstellung: string;
  betrag: number;
  gegenkonto: string;
  iban?: string;
  ibanMaskiert: string;
  verwendungszweck: string;
  abgleichStatus: string;
  rechnungId: number;
  vertragId: number;
  personId: number;
  personName: string;
  gesperrt: boolean;
}

export interface Vertrag {
  id: number;
  aktenNr: string;
  titel: string;
  kategorie: string;
  typId: string;
  typInferred?: boolean;
  typLabel: string;
  vertragsart: string;
  partner: string;
  beteiligterId: number;
  vertragsnummer: string;
  kundennummer: string;
  status: string;
  beginn: string;
  ende: string;
  kuendigungsfristMonate: number;
  autoVerlaengerung: boolean;
  betrag: number;
  intervall: string;
  zahlungsart: string;
  naechsteRechnungAm: string;
  ordnerPfad: string;
  ordnerUrl: string;
  personId: number;
  personName: string;
  notizen: string;
  zusatzdaten: Record<string, any>;
  zusatzdatenLesbar?: { label: string; value: string }[];
}

export interface Untaetigkeit {
  faellig: boolean;
  monate?: number;
  stichtag: string | null;
  tage: number | null;
  hinweis: string;
}

export interface Leistungsakte {
  id: number;
  aktenNr: string;
  titel: string;
  leistungsart: string;
  rechtsgebiet: string;
  behoerde: string;
  beteiligterId: number;
  aktenzeichen: string;
  status: string;
  antragAm: string;
  bwzVon: string;
  bwzBis: string;
  betragMonat: number;
  prioritaet: string;
  ordnerPfad: string;
  ordnerUrl: string;
  personId: number;
  personName: string;
  untaetigkeit: Untaetigkeit | null;
  mietvertragId?: number;
  fachdaten?: Record<string, any>;
  notizen: string;
}

export interface Bescheid {
  id: number;
  titel: string;
  leistungsakteId: number;
  bescheidart: string;
  bescheiddatum: string;
  zugangAm: string;
  bwzVon: string;
  bwzBis: string;
  betragMonat: number;
  vorlaeufig: boolean;
  rechtsbehelfsfristAm: string;
  status: string;
  monatsbetraege: Record<string, number>;
  personId: number;
  personName: string;
  fachdaten?: Record<string, any>;
  notizen: string;
}

export interface Rechtsbehelf {
  id: number;
  rbNr: string;
  titel: string;
  leistungsakteId: number;
  bescheidId: number;
  art: string;
  aktenzeichen: string;
  eingereichtAm: string;
  versandart: string;
  fristEnde: string;
  status: string;
  ergebnis: string;
  personId: number;
  personName: string;
  untaetigkeit: Untaetigkeit | null;
  notizen: string;
}

export interface FristItem {
  id: number;
  titel: string;
  modul: string;
  art: string;
  faelligAm: string;
  tageBis: number | null;
  prioritaet: string;
  status: string;
  bezugTyp: string;
  bezugNr: string;
  vertragId: number;
  leistungsakteId: number;
  steuerakteId: number;
  personId: number;
  personName: string;
  notizen: string;
}

export interface ZahlungItem {
  id: number;
  titel: string;
  leistungsakteId: number;
  art: string;
  betrag: number;
  faelligAm: string;
  bezahltAm: string;
  status: string;
  empfaenger: string;
  aktenzeichen: string;
  iban?: string;
  ibanMaskiert: string;
  uebergebenRechnungId: number;
  personId: number;
  personName: string;
  notizen: string;
}

export interface JournalItem {
  id: number;
  svNr: string;
  titel: string;
  datum: string;
  richtung: string;
  kanal: string;
  partner: string;
  empfaengerEmail: string;
  empfaengerFax: string;
  aktenzeichen: string;
  status: string;
  dateiLink: string;
  versandnachweisLink: string;
  versandnachweisName: string;
  vertragId: number;
  leistungsakteId: number;
  steuerakteId: number;
  personId: number;
  personName: string;
  inhalt: string;
}

export interface Steuerakte {
  id: number;
  aktenNr: string;
  titel: string;
  vz: string;
  steuerart: string;
  finanzamt: string;
  steuernummer: string;
  status: string;
  abgabefristAm: string;
  eingereichtAm: string;
  bescheidAm: string;
  ergebnisBetrag: number | null;
  ordnerPfad: string;
  ordnerUrl: string;
  personId: number;
  personName: string;
  fachdaten?: Record<string, any>;
  notizen: string;
}

export async function req<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    try {
      const data = await res.json();
      msg = data.detail || msg;
    } catch {
      /* ignore */
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

const j = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

const p = (body: unknown): RequestInit => ({
  method: "PATCH",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

const del = (): RequestInit => ({ method: "DELETE" });

export const pq = (personId: number) => (personId ? `?personId=${personId}` : "");

export const api = {
  meta: () => req<Meta>("/api/meta"),
  dashboard: (personId: number) => req<any>(`/api/dashboard${pq(personId)}`),
  personen: () => req<Person[]>("/api/personen"),
  createPerson: (d: Partial<Person> & { standardIban?: string }) => req<{ id: number }>("/api/personen", j(d)),
  updatePerson: (id: number, d: any) => req<any>(`/api/personen/${id}`, p(d)),
  deletePerson: (id: number) => req<any>(`/api/personen/${id}`, del()),

  beteiligte: (q = "") => req<Beteiligter[]>(`/api/beteiligte${q ? `?q=${encodeURIComponent(q)}` : ""}`),
  createBeteiligter: (d: Partial<Beteiligter>) => req<{ id: number }>("/api/beteiligte", j(d)),
  updateBeteiligter: (id: number, d: any) => req<any>(`/api/beteiligte/${id}`, p(d)),
  deleteBeteiligter: (id: number) => req<any>(`/api/beteiligte/${id}`, del()),

  posteingang: () => req<any[]>("/api/posteingang"),
  uploadPosteingang: (files: FileList | File[]) => {
    const fd = new FormData();
    Array.from(files).forEach((f) => fd.append("files", f));
    return req<{ uploaded: any[] }>("/api/posteingang/upload", { method: "POST", body: fd });
  },
  analysePosteingang: (driveItemId: string, name: string) =>
    req<any>(`/api/posteingang/${encodeURIComponent(driveItemId)}/analyse?name=${encodeURIComponent(name)}`, { method: "POST" }),
  einordnen: (driveItemId: string, body: any) => req<any>(`/api/posteingang/${encodeURIComponent(driveItemId)}/einordnen`, j(body)),
  ordnerDateien: (pfad: string) => req<any[]>(`/api/ordner/dateien?pfad=${encodeURIComponent(pfad)}`),
  updateAblageMeta: (listItemId: number, body: any) => req<any>(`/api/ablage/${listItemId}/meta`, p(body)),

  rechnungen: (personId: number) => req<Rechnung[]>(`/api/rechnungen${pq(personId)}`),
  checkDuplikate: (body: any) => req<any[]>("/api/rechnungen/duplikate", j(body)),
  createRechnung: (body: any) => req<any>("/api/rechnungen", j(body)),
  updateRechnung: (id: number, body: any) => req<any>(`/api/rechnungen/${id}`, p(body)),
  deleteRechnung: (id: number) => req<any>(`/api/rechnungen/${id}`, del()),

  ratenplaene: (personId: number) => req<Ratenplan[]>(`/api/ratenplaene${pq(personId)}`),
  createRatenplan: (body: any) => req<any>("/api/ratenplaene", j(body)),
  updateRatenplan: (id: number, body: any) => req<any>(`/api/ratenplaene/${id}`, p(body)),
  deleteRatenplan: (id: number) => req<any>(`/api/ratenplaene/${id}`, del()),
  buchenRate: (planId: number, rateNr: number, body: any) => req<any>(`/api/ratenplaene/${planId}/rate/${rateNr}/buchen`, j(body)),

  bank: (personId: number) => req<BankTx[]>(`/api/bank${pq(personId)}`),
  importBank: (file: File, personId: number) => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("person_id", String(personId || 0));
    return req<{ imported: number; skippedDuplicates: number }>("/api/bank/import", { method: "POST", body: fd });
  },
  abgleichenBank: (txId: number, body: any) => req<any>(`/api/bank/${txId}/abgleichen`, j(body)),
  deleteBank: (id: number) => req<any>(`/api/bank/${id}`, del()),

  sepaLaeufe: (personId: number) => req<any[]>(`/api/sepa${pq(personId)}`),
  exportSepa: async (body: any) => {
    const res = await fetch("/api/sepa/export", j(body));
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: `HTTP ${res.status}` }));
      throw new Error(err.detail || "SEPA-Export fehlgeschlagen");
    }
    const blob = await res.blob();
    const disp = res.headers.get("Content-Disposition") || "";
    const m = disp.match(/filename="([^"]+)"/);
    return { blob, filename: m?.[1] || "SEPA.xml", count: res.headers.get("X-SEPA-Count") || "0", sum: res.headers.get("X-SEPA-Sum") || "0" };
  },

  vertraege: (personId: number) => req<Vertrag[]>(`/api/vertraege${pq(personId)}`),
  createVertrag: (body: any) => req<any>("/api/vertraege", j(body)),
  updateVertrag: (id: number, body: any) => req<any>(`/api/vertraege/${id}`, p(body)),
  deleteVertrag: (id: number) => req<any>(`/api/vertraege/${id}`, del()),
  createVertragsRechnung: (id: number, body: any = {}) => req<any>(`/api/vertraege/${id}/rechnung-erzeugen`, j(body)),
  vertragFachanalyse: (id: number) => req<any>(`/api/vertraege/${id}/fachanalyse`),
  vertragNachtrag: (id: number, body: any) => req<any>(`/api/vertraege/${id}/nachtrag`, j(body)),

  versicherungenCockpit: (personId: number) => req<any>(`/api/versicherungen/cockpit${pq(personId)}`),
  abwesenheitenKonto: (personId: number, jahr = "") =>
    req<any>(`/api/abwesenheiten/konto?personId=${personId}${jahr ? `&jahr=${encodeURIComponent(jahr)}` : ""}`),
  gesundheitBelastungsgrenze: (body: any) => req<any>("/api/gesundheit/belastungsgrenze", j(body)),
  nebenkostenAnLeistungsakte: (id: number, leistungsakteId: number) =>
    req<any>(`/api/nebenkosten/${id}/an-leistungsakte`, j({ leistungsakteId })),

  lohn: (personId: number, vertragId = 0) =>
    req<any[]>(`/api/lohn?personId=${personId}${vertragId ? `&vertragId=${vertragId}` : ""}`),
  pruefenLohn: (body: any) => req<any>("/api/lohn/pruefen", j(body)),
  createLohn: (body: any) => req<any>("/api/lohn", j(body)),
  updateLohn: (id: number, body: any) => req<any>(`/api/lohn/${id}`, p(body)),
  deleteLohn: (id: number) => req<any>(`/api/lohn/${id}`, del()),

  extList: (endpoint: string, personId: number, extraQuery = "") =>
    req<any[]>(`/api/${endpoint}?personId=${personId}${extraQuery ? `&${extraQuery}` : ""}`),
  extCreate: (endpoint: string, body: any) => req<any>(`/api/${endpoint}`, j(body)),
  extUpdate: (endpoint: string, id: number, body: any) => req<any>(`/api/${endpoint}/${id}`, p(body)),
  extDelete: (endpoint: string, id: number) => req<any>(`/api/${endpoint}/${id}`, del()),

  leistungen: (personId: number) => req<Leistungsakte[]>(`/api/leistungen${pq(personId)}`),
  createLeistung: (body: any) => req<any>("/api/leistungen", j(body)),
  updateLeistung: (id: number, body: any) => req<any>(`/api/leistungen/${id}`, p(body)),
  deleteLeistung: (id: number) => req<any>(`/api/leistungen/${id}`, del()),
  leistungArbeitsplatz: (id: number) => req<any>(`/api/leistungen/${id}/arbeitsplatz`),
  updateLeistungFachdaten: (id: number, body: any) => req<any>(`/api/leistungen/${id}/fachdaten`, p(body)),
  freibetragRechner: (body: any) => req<any>("/api/leistungen/freibetrag-rechner", j(body)),
  mehrbedarfRechner: (body: any) => req<any>("/api/leistungen/mehrbedarf-rechner", j(body)),
  leistungMusterschreiben: (id: number, body: any) => req<any>(`/api/leistungen/${id}/musterschreiben`, j(body)),

  bescheide: (personId: number, akteId = 0) =>
    req<Bescheid[]>(`/api/bescheide?personId=${personId}${akteId ? `&akteId=${akteId}` : ""}`),
  createBescheid: (body: any) => req<any>("/api/bescheide", j(body)),
  updateBescheid: (id: number, body: any) => req<any>(`/api/bescheide/${id}`, p(body)),
  deleteBescheid: (id: number) => req<any>(`/api/bescheide/${id}`, del()),
  vergleichBescheide: (altId: number, neuId: number) => req<any>("/api/bescheide/vergleich", j({ altId, neuId })),
  monatsrasterBescheid: (body: any) => req<Record<string, number>>("/api/bescheide/monatsraster", j(body)),

  rechtsbehelfe: (personId: number, akteId = 0) =>
    req<Rechtsbehelf[]>(`/api/rechtsbehelfe?personId=${personId}${akteId ? `&akteId=${akteId}` : ""}`),
  createRechtsbehelf: (body: any) => req<any>("/api/rechtsbehelfe", j(body)),
  updateRechtsbehelf: (id: number, body: any) => req<any>(`/api/rechtsbehelfe/${id}`, p(body)),
  deleteRechtsbehelf: (id: number) => req<any>(`/api/rechtsbehelfe/${id}`, del()),

  fristen: (personId: number) => req<FristItem[]>(`/api/fristen${pq(personId)}`),
  createFrist: (body: any) => req<any>("/api/fristen", j(body)),
  updateFrist: (id: number, body: any) => req<any>(`/api/fristen/${id}`, p(body)),
  deleteFrist: (id: number) => req<any>(`/api/fristen/${id}`, del()),
  rechnerFrist: (body: any) => req<any>("/api/fristen/rechner", j(body)),

  zahlungen: (personId: number, akteId = 0) =>
    req<ZahlungItem[]>(`/api/zahlungen?personId=${personId}${akteId ? `&akteId=${akteId}` : ""}`),
  createZahlung: (body: any) => req<any>("/api/zahlungen", j(body)),
  updateZahlung: (id: number, body: any) => req<any>(`/api/zahlungen/${id}`, p(body)),
  deleteZahlung: (id: number) => req<any>(`/api/zahlungen/${id}`, del()),
  uebergabeInvoiceDesk: (zId: number) => req<any>(`/api/zahlungen/${zId}/an-invoicedesk`, { method: "POST" }),

  steuer: (personId: number) => req<Steuerakte[]>(`/api/steuer${pq(personId)}`),
  createSteuer: (body: any) => req<any>("/api/steuer", j(body)),
  updateSteuer: (id: number, body: any) => req<any>(`/api/steuer/${id}`, p(body)),
  deleteSteuer: (id: number) => req<any>(`/api/steuer/${id}`, del()),
  steuerArbeitsplatz: (id: number) => req<any>(`/api/steuer/${id}/arbeitsplatz`),
  steuerAutoImport: (id: number) => req<any>(`/api/steuer/${id}/auto-import`, { method: "POST" }),
  pendlerRechner: (body: any) => req<any>("/api/steuer/pendler-rechner", j(body)),
  steuerMusterschreiben: (id: number, body: any) => req<any>(`/api/steuer/${id}/musterschreiben`, j(body)),

  journal: (personId: number, vertragId = 0, leistungsakteId = 0) =>
    req<JournalItem[]>(`/api/journal?personId=${personId}${vertragId ? `&vertragId=${vertragId}` : ""}${leistungsakteId ? `&leistungsakteId=${leistungsakteId}` : ""}`),
  createJournal: (body: any) => req<any>("/api/journal", j(body)),
  updateJournal: (id: number, body: any) => req<any>(`/api/journal/${id}`, p(body)),
  deleteJournal: (id: number) => req<any>(`/api/journal/${id}`, del()),
  erstellenSchreiben: async (fd: FormData) => {
    const res = await fetch("/api/schreiben/erstellen", { method: "POST", body: fd });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: `HTTP ${res.status}` }));
      throw new Error(err.detail || "Schreiben konnte nicht erstellt werden");
    }
    const blob = await res.blob();
    const disp = res.headers.get("Content-Disposition") || "";
    const m = disp.match(/filename="([^"]+)"/);
    return { blob, filename: m?.[1] || "Schreiben.pdf", svNr: res.headers.get("X-Sv-Nr") || "" };
  },
  uploadVersandnachweis: (journalId: number, file: File, kanal: string) => {
    const fd = new FormData();
    fd.append("datei", file);
    fd.append("kanal", kanal);
    return req<any>(`/api/journal/${journalId}/versandnachweis`, { method: "POST", body: fd });
  },
  liquiditaet: (personId: number, startSaldo: number) =>
    req<any>(`/api/liquiditaet?personId=${personId}&startSaldo=${startSaldo}`),
  audit: () => req<any[]>("/api/audit"),
  nummernkreise: () => req<any[]>("/api/nummernkreise"),

  // Komfort-Methoden für alle erweiterten Fachregister & M365
  freigabeRechnung: (id: number, sepaFreigegeben: boolean) => req<any>(`/api/rechnungen/${id}`, p({ sepaFreigegeben })),
  abwesenheiten: (personId: number) => req<any[]>(`/api/abwesenheiten?personId=${personId}`),
  schaeden: (personId: number) => req<any[]>(`/api/schaeden?personId=${personId}`),
  gesundheit: (personId: number) => req<any[]>(`/api/gesundheit?personId=${personId}`),
  zaehler: (personId: number) => req<any[]>(`/api/zaehler?personId=${personId}`),
  nebenkosten: (personId: number) => req<any[]>(`/api/nebenkosten?personId=${personId}`),
  listGeneric: (endpoint: string, personId: number) => req<any[]>(`/api/${endpoint}?personId=${personId}`),
  forderungen: (personId: number) => req<ZahlungItem[]>(`/api/zahlungen?personId=${personId}`),
  uebergebenForderung: (zId: number) => req<any>(`/api/zahlungen/${zId}/an-invoicedesk`, { method: "POST" }),
  m365Status: (_personId = 0) => req<any>("/api/m365/status"),
  m365SyncFristen: (personId = 0) => req<any>(`/api/m365/todo-sync${pq(personId)}`, { method: "POST" }),

  // Elektronische Akte (eAkte) & eAkten-Schrank (DMS)
  eakteBaum: (personId: number) => req<any>(`/api/eakte/baum${pq(personId)}`),
  eakteDetail: (modul: string, recordId: number) => req<any>(`/api/eakte/${encodeURIComponent(modul)}/${recordId}`),
  eakteUpload: (modul: string, recordId: number, files: FileList | File[], meta: { register?: string; dokumentart?: string; datum?: string; notiz?: string }) => {
    const fd = new FormData();
    Array.from(files).forEach((f) => fd.append("files", f));
    if (meta.register) fd.append("register", meta.register);
    if (meta.dokumentart) fd.append("dokumentart", meta.dokumentart);
    if (meta.datum) fd.append("datum", meta.datum);
    if (meta.notiz) fd.append("notiz", meta.notiz);
    return req<any>(`/api/eakte/${encodeURIComponent(modul)}/${recordId}/upload`, { method: "POST", body: fd });
  },
  eakteVermerk: (modul: string, recordId: number, body: { titel: string; kanal?: string; richtung?: string; partner?: string; datum?: string; inhalt: string }) =>
    req<any>(`/api/eakte/${encodeURIComponent(modul)}/${recordId}/vermerk`, j(body)),
  eakteDeleteDatei: (driveItemId: string) => req<any>(`/api/eakte/datei/${encodeURIComponent(driveItemId)}`, del()),
};

export function fmtEur(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return "–";
  return Number(v).toLocaleString("de-DE", { style: "currency", currency: "EUR" });
}

export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return "–";
  const s = String(iso).slice(0, 10);
  const parts = s.split("-");
  if (parts.length === 3) return `${parts[2]}.${parts[1]}.${parts[0]}`;
  return s;
}

export function triggerDownload(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 4000);
}

const _memStore: Record<string, string> = {};

export function safeStorageGet(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return Object.prototype.hasOwnProperty.call(_memStore, key) ? _memStore[key] : null;
  }
}

export function safeStorageSet(key: string, val: string): void {
  _memStore[key] = val;
  try {
    window.localStorage.setItem(key, val);
  } catch {
    /* sandboxed iframe / file:// fallback */
  }
}

export function safeGetHash(): string {
  try {
    return (window.location && window.location.hash) || "";
  } catch {
    return _memStore.__hash__ || "";
  }
}

export function safeSetHash(hash: string): void {
  _memStore.__hash__ = hash;
  try {
    window.location.hash = hash;
  } catch {
    /* ignore in restricted sandboxes */
  }
}

/**
 * Öffnet eine Detail-/Bearbeitungsmaske inkl. eAkte in einem neuen Browser-Fenster (window.open).
 * Falls der Browser oder ein Sandbox-Iframe Popups blockiert (oder der Modus 'floating' gewählt ist),
 * öffnet sich nahtlos das großflächige abgedockte Aktenfenster.
 */
export function openAkteFenster(modul: string, recordId: number | "neu", forcePopup = false): void {
  const pref = safeStorageGet("id_win_mode") || "popup";
  if (pref === "popup" || forcePopup) {
    try {
      const base = (window.location.href || "").split("#")[0];
      const targetUrl = `${base}#/fenster/${encodeURIComponent(modul)}/${recordId}`;
      const winName = `id365_akte_${modul}_${recordId}_${Date.now() % 10000}`;
      const features = "width=1520,height=940,left=60,top=40,resizable=yes,scrollbars=yes";
      if (base && !base.startsWith("about:")) {
        const w = window.open(targetUrl, winName, features);
        if (w) {
          try { w.focus(); } catch { /* ignore */ }
          return;
        }
      }
    } catch {
      /* fallback below */
    }
  }
  window.dispatchEvent(new CustomEvent("id365-open-window", { detail: { modul, recordId } }));
}

/** Synchronisiert Änderungen aus einem geöffneten Akten-Zweitfenster sofort zurück ins Hauptfenster. */
export function notifyDataChanged(modul?: string): void {
  try {
    window.dispatchEvent(new CustomEvent("id365-data-changed", { detail: { modul } }));
  } catch { /* ignore */ }
  try {
    if (window.opener && !window.opener.closed) {
      window.opener.postMessage({ type: "id365-data-changed", modul }, "*");
    }
  } catch { /* ignore */ }
  try {
    if (typeof BroadcastChannel !== "undefined") {
      const bc = new BroadcastChannel("id365_live_sync");
      bc.postMessage({ type: "id365-data-changed", modul });
      bc.close();
    }
  } catch { /* ignore */ }
}

let _schreibenDraftMem: string | null = null;

export function consumeSchreibenDraft(): string | null {
  const mem = _schreibenDraftMem;
  _schreibenDraftMem = null;
  try {
    const raw = window.sessionStorage.getItem("id_schreiben_draft");
    if (raw) window.sessionStorage.removeItem("id_schreiben_draft");
    return raw || mem;
  } catch {
    return mem;
  }
}

/** Übergibt einen vorbereiteten Brieftext direkt an die DIN-5008-Schreiben-Ansicht. */
export function openInSchreiben(draft: {
  titel?: string;
  empfaengerName?: string;
  aktenzeichen?: string;
  betreff: string;
  text: string;
  vertragId?: number;
  leistungsakteId?: number;
  steuerakteId?: number;
}, onNav?: (route: string) => void) {
  const serialized = JSON.stringify(draft);
  _schreibenDraftMem = serialized;
  try {
    window.sessionStorage.setItem("id_schreiben_draft", serialized);
  } catch {
    /* ignore */
  }
  if (onNav) onNav("schreiben");
  else safeSetHash("#/schreiben");
}

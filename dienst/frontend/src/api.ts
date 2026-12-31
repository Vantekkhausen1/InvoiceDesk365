// Typisierter REST-Client für InvoiceDesk & Leistungsakten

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
  zusatzdaten: Record<string, unknown>;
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
  zusatzdaten: Record<string, string>;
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
  notizen: string;
}

async function req<T>(url: string, init?: RequestInit): Promise<T> {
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

export const pq = (personId: number) => (personId ? `?personId=${personId}` : "");

export const api = {
  meta: () => req<Meta>("/api/meta"),
  dashboard: (personId: number) => req<any>(`/api/dashboard${pq(personId)}`),
  personen: () => req<Person[]>("/api/personen"),
  createPerson: (d: Partial<Person> & { standardIban?: string }) => req<{ id: number }>("/api/personen", j(d)),
  beteiligte: (q = "") => req<Beteiligter[]>(`/api/beteiligte${q ? `?q=${encodeURIComponent(q)}` : ""}`),
  createBeteiligter: (d: Partial<Beteiligter>) => req<{ id: number }>("/api/beteiligte", j(d)),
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
  ratenplaene: (personId: number) => req<Ratenplan[]>(`/api/ratenplaene${pq(personId)}`),
  createRatenplan: (body: any) => req<any>("/api/ratenplaene", j(body)),
  buchenRate: (planId: number, rateNr: number, body: any) => req<any>(`/api/ratenplaene/${planId}/rate/${rateNr}/buchen`, j(body)),
  bank: (personId: number) => req<BankTx[]>(`/api/bank${pq(personId)}`),
  importBank: (file: File, personId: number) => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("person_id", String(personId || 0));
    return req<{ imported: number; skippedDuplicates: number }>("/api/bank/import", { method: "POST", body: fd });
  },
  abgleichenBank: (txId: number, body: any) => req<any>(`/api/bank/${txId}/abgleichen`, j(body)),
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
  createVertragsRechnung: (id: number, body: any = {}) => req<any>(`/api/vertraege/${id}/rechnung-erzeugen`, j(body)),
  leistungen: (personId: number) => req<Leistungsakte[]>(`/api/leistungen${pq(personId)}`),
  createLeistung: (body: any) => req<any>("/api/leistungen", j(body)),
  updateLeistung: (id: number, body: any) => req<any>(`/api/leistungen/${id}`, p(body)),
  bescheide: (personId: number, akteId = 0) =>
    req<Bescheid[]>(`/api/bescheide?personId=${personId}${akteId ? `&akteId=${akteId}` : ""}`),
  createBescheid: (body: any) => req<any>("/api/bescheide", j(body)),
  vergleichBescheide: (altId: number, neuId: number) => req<any>("/api/bescheide/vergleich", j({ altId, neuId })),
  rechtsbehelfe: (personId: number) => req<Rechtsbehelf[]>(`/api/rechtsbehelfe${pq(personId)}`),
  createRechtsbehelf: (body: any) => req<any>("/api/rechtsbehelfe", j(body)),
  updateRechtsbehelf: (id: number, body: any) => req<any>(`/api/rechtsbehelfe/${id}`, p(body)),
  fristen: (personId: number) => req<FristItem[]>(`/api/fristen${pq(personId)}`),
  createFrist: (body: any) => req<any>("/api/fristen", j(body)),
  updateFrist: (id: number, body: any) => req<any>(`/api/fristen/${id}`, p(body)),
  rechnerFrist: (body: any) => req<any>("/api/fristen/rechner", j(body)),
  zahlungen: (personId: number) => req<ZahlungItem[]>(`/api/zahlungen${pq(personId)}`),
  createZahlung: (body: any) => req<any>("/api/zahlungen", j(body)),
  uebergabeInvoiceDesk: (zId: number) => req<any>(`/api/zahlungen/${zId}/an-invoicedesk`, { method: "POST" }),
  steuer: (personId: number) => req<Steuerakte[]>(`/api/steuer${pq(personId)}`),
  createSteuer: (body: any) => req<any>("/api/steuer", j(body)),
  journal: (personId: number, vertragId = 0, leistungsakteId = 0) =>
    req<JournalItem[]>(`/api/journal?personId=${personId}${vertragId ? `&vertragId=${vertragId}` : ""}${leistungsakteId ? `&leistungsakteId=${leistungsakteId}` : ""}`),
  createJournal: (body: any) => req<any>("/api/journal", j(body)),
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
};

export function fmtEur(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return "–";
  return Number(v).toLocaleString("de-DE", { style: "currency", currency: "EUR" });
}

export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return "–";
  const s = iso.slice(0, 10);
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

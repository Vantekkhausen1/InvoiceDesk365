"""Dokumenten- und PDF-Analyse ohne Umbenennung von Original-Dateinamen."""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from pypdf import PdfReader


@dataclass
class AnalysisResult:
    dokumentart: str = "Sonstiges Schreiben"
    kategorie: str = "Sonstiges"
    belegart: str = ""
    datum: date | None = None
    faellig_am: date | None = None
    betrag: float | None = None
    rechnungsnummer: str = ""
    aktenzeichen: str = ""
    iban: str = ""
    vz: str = ""
    hinweise: list[str] = field(default_factory=list)


def extract_text(name: str, data: bytes) -> str:
    low = (name or "").lower()
    if low.endswith(".pdf"):
        try:
            rdr = PdfReader(io.BytesIO(data))
            return "\n".join((p.extract_text() or "") for p in rdr.pages[:10])[:40000]
        except Exception:  # noqa: BLE001
            return ""
    if low.endswith((".txt", ".csv", ".eml")):
        for enc in ("utf-8", "cp1252", "latin-1"):
            try:
                return data.decode(enc)[:40000]
            except UnicodeDecodeError:
                continue
    return ""


def _parse_de_date(s: str) -> date | None:
    m = re.match(r"(\d{1,2})\.(\d{1,2})\.(20\d{2}|\d{2})", s.strip())
    if not m:
        return None
    d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if y < 100:
        y += 2000
    try:
        return date(y, mo, d)
    except ValueError:
        return None


def analyse_text(text: str, filename: str = "") -> AnalysisResult:
    """Erkennt Dokumenttyp, Beträge, Nummern und VZ – lässt Dateinamen stets unangetastet."""
    res = AnalysisResult()
    blob = f"{filename}\n{text}"
    low = blob.lower()

    if any(w in low for w in ("steuerbescheid", "einkommensteuer", "finanzamt", "elster", "lohnsteuerbescheinigung")):
        res.kategorie = "Steuer"
        res.dokumentart = "Lohnsteuerbescheinigung" if "lohnsteuerbescheinigung" in low else "Steuerbescheid"
        m_vz = re.search(r"(?:veranlagungszeitraum|vz|für\s+das\s+jahr|bescheid\s+für)\D{0,15}(20\d{2})", low)
        if m_vz:
            res.vz = m_vz.group(1)
            res.hinweise.append(f"Steuer-VZ erkannt: {res.vz} – bitte vor Einsortierung bestätigen")
        else:
            res.hinweise.append("Steuerdokument – Veranlagungszeitraum (VZ) bitte angeben")
    elif any(w in low for w in ("bewilligungsbescheid", "änderungsbescheid", "aufhebungsbescheid", "bürgergeld", "wohngeld", "kinderzuschlag", "jobcenter", "familienkasse", "unterhaltsvorschuss")):
        res.kategorie = "Familie" if any(w in low for w in ("kindergeld", "kinderzuschlag", "unterhalt", "kita")) else "Sonstiges"
        if "ablehnung" in low:
            res.dokumentart = "Ablehnungsbescheid"
        elif "vorläufig" in low:
            res.dokumentart = "Vorläufiger Bescheid"
        elif "änderung" in low:
            res.dokumentart = "Änderungsbescheid"
        elif "aufhebung" in low or "erstattung" in low or "rückforderung" in low:
            res.dokumentart = "Aufhebungs- / Erstattungsbescheid"
        else:
            res.dokumentart = "Bewilligungsbescheid"
    elif any(w in low for w in ("lohnabrechnung", "verdienstabrechnung", "entgeltabrechnung", "nachberechnung")):
        res.kategorie = "Einkommen"
        res.dokumentart = "Nachberechnung" if "nachberechnung" in low else "Lohnabrechnung"
    elif any(w in low for w in ("mahnung", "zahlungserinnerung", "letzte mahnung")):
        res.kategorie = "Finanzen"
        res.dokumentart = "Mahnung / Zahlungserinnerung"
        res.belegart = "Mahnung"
    elif any(w in low for w in ("gutschrift", "erstattungsbeleg")):
        res.kategorie = "Finanzen"
        res.dokumentart = "Gutschrift"
        res.belegart = "Gutschrift"
    elif any(w in low for w in ("rechnung", "rechnungsnummer", "re-nr", "gesamtbetrag", "zu zahlen")):
        res.kategorie = "Finanzen"
        res.dokumentart = "Rechnung"
        res.belegart = "Rechnung"
    elif any(w in low for w in ("nebenkostenabrechnung", "betriebskostenabrechnung", "mietvertrag")):
        res.kategorie = "Wohnen"
        res.dokumentart = "Nebenkostenabrechnung" if "kosten" in low else "Mietvertrag"
    elif any(w in low for w in ("versicherungsschein", "police", "beitragsrechnung")):
        res.kategorie = "Versicherungen"
        res.dokumentart = "Versicherungsschein"

    m_rn = re.search(r"(?:rechnungs?(?:nummer|nr\.?)|re-?nr\.?|beleg-?nr\.?)\s*[:#]?\s*([A-Za-z0-9./_-]{3,40})", blob, re.I)
    if m_rn:
        res.rechnungsnummer = m_rn.group(1).strip(" .,:;")
    m_az = re.search(r"(?:aktenzeichen|az\.?|kundennummer|kd-?nr\.?|geschäftszeichen|steuernummer)\s*[:#]?\s*([A-Za-z0-9./_-]{3,40})", blob, re.I)
    if m_az:
        res.aktenzeichen = m_az.group(1).strip(" .,:;")
    m_iban = re.search(r"\b(DE\d{2}\s?(?:\d{4}\s?){4}\d{2})\b", blob, re.I)
    if m_iban:
        res.iban = re.sub(r"\s+", "", m_iban.group(1)).upper()

    m_amt = re.search(r"(?:gesamtbetrag|endbetrag|rechnungsbetrag|zu\s+zahlen|betrag|summe)\D{0,20}(\d{1,3}(?:\.\d{3})*,\d{2})\s*(?:€|eur)?", low)
    if m_amt:
        try:
            res.betrag = float(m_amt.group(1).replace(".", "").replace(",", "."))
        except ValueError:
            pass

    for m_d in re.finditer(r"(?:datum|vom|rechnungsdatum)\D{0,10}(\d{1,2}\.\d{1,2}\.(?:20\d{2}|\d{2}))", low):
        d = _parse_de_date(m_d.group(1))
        if d:
            res.datum = d
            break
    for m_f in re.finditer(r"(?:fällig|zahlbar\s+bis|frist\s+bis|bis\s+zum)\D{0,10}(\d{1,2}\.\d{1,2}\.(?:20\d{2}|\d{2}))", low):
        d = _parse_de_date(m_f.group(1))
        if d:
            res.faellig_am = d
            break
    return res

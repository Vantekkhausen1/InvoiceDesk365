"""Fachlogik für InvoiceDesk & Leistungsakten (rein deterministisch, gut testbar)."""
from __future__ import annotations

import calendar
import hashlib
import json
import re
from datetime import date, timedelta
from typing import Any
from xml.sax.saxutils import escape as xml_esc


# ---------------------------------------------------------------------------
# Nummernkreise & Perioden-Schlüssel
# ---------------------------------------------------------------------------
def format_nummer(prefix: str, jahr: int | None, seq: int, pad: int = 4) -> str:
    if jahr:
        return f"{prefix}-{jahr}-{seq:0{pad}d}"
    return f"{prefix}-{seq:0{pad}d}"


def safe_filename(name: str, max_len: int = 120) -> str:
    """Bereinigt nur verbotene Dateisystem-/SharePoint-Zeichen; Originalname bleibt erhalten."""
    s = re.sub(r'[\\/:*?"<>|#%]+', "_", (name or "").strip())
    s = re.sub(r"\s+", " ", s).strip(" .")
    return s[:max_len] or "Dokument"


def periode_kennung(intervall: str, ref: date) -> str:
    """Zeitliche Kennung für wiederkehrende Vertragsrechnungen (Monat / Quartal / Halbjahr / Jahr)."""
    iv = (intervall or "monatlich").strip().lower()
    if iv == "monatlich":
        return f"{ref.year:04d}-{ref.month:02d}"
    if iv in ("vierteljährlich", "quartal", "quartalsweise"):
        q = (ref.month - 1) // 3 + 1
        return f"{ref.year:04d}-Q{q}"
    if iv in ("halbjährlich", "halbjahr"):
        h = 1 if ref.month <= 6 else 2
        return f"{ref.year:04d}-H{h}"
    if iv in ("jährlich", "jahr"):
        return f"{ref.year:04d}"
    return ref.isoformat()


def vertrags_rechnungsnummer(
    vertragsnummer: str,
    kundennummer: str,
    akten_nr: str,
    intervall: str,
    ref: date,
) -> tuple[str, str]:
    """Erzeugt sinnvolle, reproduzierbare Rechnungsnummer aus Vertrags-/Kundennr + Periode."""
    basis = (vertragsnummer or kundennummer or akten_nr or "VTR").strip()
    basis_clean = re.sub(r"[^A-Za-z0-9._-]+", "-", basis).strip("-")[:32] or "VTR"
    pk = periode_kennung(intervall, ref)
    return f"{basis_clean}-{pk}", pk


# ---------------------------------------------------------------------------
# Duplettenprüfung (Rechnungen & Kontoumsätze)
# ---------------------------------------------------------------------------
def _norm_text(s: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(s or "").lower())


def parse_euro(v: Any) -> float | None:
    if v in (None, ""):
        return None
    if isinstance(v, (int, float)):
        return round(float(v), 2)
    s = str(v).strip().replace("€", "").replace("EUR", "").replace(" ", "")
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")
    try:
        return round(float(s), 2)
    except ValueError:
        return None


def rechnung_duplikate(kandidat: dict[str, Any], bestehende: list[dict[str, Any]], exclude_id: int = 0) -> list[dict[str, Any]]:
    """Intelligente Duplettenprüfung für das Rechnungseingangsbuch."""
    k_nr = _norm_text(kandidat.get("rechnungsnummer"))
    k_gl = _norm_text(kandidat.get("glaeubiger") or kandidat.get("partner"))
    k_betrag = parse_euro(kandidat.get("betrag"))
    k_datum = str(kandidat.get("rechnungsdatum") or "")[:10]
    k_vertrag = int(kandidat.get("vertragId") or 0)
    k_periode = _norm_text(kandidat.get("periode"))

    treffer: list[dict[str, Any]] = []
    for r in bestehende:
        rid = int(r.get("id") or r.get("_id") or 0)
        if exclude_id and rid == exclude_id:
            continue
        r_nr = _norm_text(r.get("rechnungsnummer") or r.get("Rechnungsnummer"))
        r_gl = _norm_text(r.get("glaeubiger") or r.get("Glaeubiger"))
        r_betrag = parse_euro(r.get("betrag") if "betrag" in r else r.get("Betrag"))
        r_datum = str(r.get("rechnungsdatum") or r.get("Rechnungsdatum") or "")[:10]
        r_vertrag = int(r.get("vertragId") or r.get("VertragLookupId") or 0)
        r_periode = _norm_text(r.get("periode") or r.get("Periode"))

        score = 0
        gruende: list[str] = []

        if k_nr and r_nr and k_nr == r_nr:
            if not k_gl or not r_gl or k_gl == r_gl:
                score = 100
                gruende.append("Identische Rechnungsnummer beim selben Gläubiger")
            else:
                score = max(score, 75)
                gruende.append("Gleiche Rechnungsnummer")

        if k_vertrag and r_vertrag == k_vertrag and k_periode and r_periode == k_periode:
            score = 100
            gruende.append("Vertragsrechnung für diese Periode existiert bereits")

        if k_betrag is not None and r_betrag is not None and abs(k_betrag - r_betrag) < 0.01:
            if k_gl and r_gl and (k_gl in r_gl or r_gl in k_gl):
                if k_datum and r_datum:
                    try:
                        diff = abs((date.fromisoformat(k_datum) - date.fromisoformat(r_datum)).days)
                    except ValueError:
                        diff = 999
                    if diff <= 3:
                        score = max(score, 90)
                        gruende.append(f"Gleicher Gläubiger & Betrag innerhalb von {diff} Tag(en)")
                    elif diff <= 35:
                        score = max(score, 60)
                        gruende.append(f"Gleicher Gläubiger & Betrag innerhalb von {diff} Tagen")
                else:
                    score = max(score, 55)
                    gruende.append("Gleicher Gläubiger & identischer Betrag")

        if score >= 55:
            treffer.append({
                "id": rid,
                "titel": str(r.get("titel") or r.get("Title") or ""),
                "rechnungsnummer": str(r.get("rechnungsnummer") or r.get("Rechnungsnummer") or ""),
                "betrag": r_betrag,
                "rechnungsdatum": r_datum,
                "score": score,
                "sicherheit": "hoch" if score >= 85 else "mittel",
                "gruende": gruende,
            })
    treffer.sort(key=lambda x: x["score"], reverse=True)
    return treffer


def bank_fingerprint(datum_iso: str, betrag: float, gegenkonto: str, verwendungszweck: str, iban: str = "") -> str:
    """Eindeutiger Fingerprint gegen Doppelbuchungen beim CSV-/Bankimport."""
    basis = "|".join([
        str(datum_iso or "")[:10],
        f"{round(float(betrag), 2):.2f}",
        _norm_text(gegenkonto),
        _norm_text(iban),
        _norm_text(verwendungszweck)[:160],
    ])
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()[:24]


def bank_buchung_sperre_pruefen(tx: dict[str, Any], ziel_typ: str) -> tuple[bool, str]:
    """Verhindert, dass abgeglichene Vertragszahlungen nachträglich einer Rechnung zugeordnet werden."""
    status = str(tx.get("abgleichStatus") or tx.get("AbgleichStatus") or "Offen")
    vertrag_id = int(tx.get("vertragId") or tx.get("VertragLookupId") or 0)
    if ziel_typ == "rechnung" and (status == "Abgeglichen (Vertrag)" or (vertrag_id > 0 and status.startswith("Abgeglichen"))):
        return False, "Diese Zahlung ist bereits fest mit einem Vertrag abgeglichen und kann keiner Rechnung mehr zugeordnet werden."
    return True, ""


# ---------------------------------------------------------------------------
# Ratenzahlungspläne (Berechnung & Nachverfolgung)
# ---------------------------------------------------------------------------
def add_months(d: date, months: int) -> date:
    m = d.month - 1 + months
    y = d.year + m // 12
    mo = m % 12 + 1
    day = min(d.day, calendar.monthrange(y, mo)[1])
    return date(y, mo, day)


def ratenplan_erstellen(gesamt: float, anzahl_raten: int, erste_rate_am: date, rate_betrag: float | None = None) -> list[dict[str, Any]]:
    """Erzeugt einen exakten Ratenzahlungsplan inkl. Cent-Ausgleich in der letzten Rate."""
    gesamt = round(max(0.0, float(gesamt)), 2)
    if gesamt <= 0:
        return []
    if rate_betrag and rate_betrag > 0:
        r_val = round(float(rate_betrag), 2)
        raten: list[dict[str, Any]] = []
        rest = gesamt
        idx = 1
        while rest > 0.005 and idx <= 240:
            betrag = round(min(r_val, rest), 2)
            raten.append({
                "nr": idx,
                "faelligAm": add_months(erste_rate_am, idx - 1).isoformat(),
                "planBetrag": betrag,
                "gezahltBetrag": 0.0,
                "gezahltAm": "",
                "status": "Offen",
                "hinweis": "",
            })
            rest = round(rest - betrag, 2)
            idx += 1
        return raten

    n = max(1, min(240, int(anzahl_raten or 1)))
    basis = round(gesamt // n if gesamt == int(gesamt) else int((gesamt / n) * 100) / 100.0, 2)
    if basis * n > gesamt:
        basis = round(basis - 0.01, 2)
    raten = []
    summe = 0.0
    for idx in range(1, n + 1):
        betrag = round(gesamt - summe, 2) if idx == n else basis
        summe = round(summe + betrag, 2)
        raten.append({
            "nr": idx,
            "faelligAm": add_months(erste_rate_am, idx - 1).isoformat(),
            "planBetrag": betrag,
            "gezahltBetrag": 0.0,
            "gezahltAm": "",
            "status": "Offen",
            "hinweis": "",
        })
    return raten


def ratenplan_status(raten: list[dict[str, Any]]) -> dict[str, Any]:
    plan_sum = round(sum(float(r.get("planBetrag") or 0) for r in raten), 2)
    gezahlt_sum = round(sum(float(r.get("gezahltBetrag") or 0) for r in raten), 2)
    rest = round(max(0.0, plan_sum - gezahlt_sum), 2)
    offene = [r for r in raten if r.get("status") != "Bezahlt"]
    naechste = sorted(offene, key=lambda r: r.get("faelligAm") or "9999")[0] if offene else None
    if not raten:
        st = "Entwurf"
    elif rest <= 0.009:
        st = "Erledigt"
    elif gezahlt_sum > 0:
        st = "Aktiv (teilbezahlt)"
    else:
        st = "Aktiv"
    return {
        "planSumme": plan_sum,
        "gezahltSumme": gezahlt_sum,
        "restbetrag": rest,
        "anzahlRaten": len(raten),
        "offeneRaten": len(offene),
        "naechsteRate": naechste,
        "status": st,
    }


def raten_json_decode(raw: Any) -> list[dict[str, Any]]:
    if isinstance(raw, list):
        return raw
    try:
        val = json.loads(str(raw or "[]"))
        return val if isinstance(val, list) else []
    except ValueError:
        return []


# ---------------------------------------------------------------------------
# SEPA pain.001.003.03 XML (nur für manuell freigegebene Rechnungen!)
# ---------------------------------------------------------------------------
def sepa_pain001_xml(
    *,
    msg_id: str,
    debtor_name: str,
    debtor_iban: str,
    debtor_bic: str,
    exec_date: date,
    payments: list[dict[str, Any]],
) -> tuple[str, dict[str, Any]]:
    """Erstellt eine SEPA-Überweisungsdatei (pain.001.003.03) ausschließlich für freigegebene Posten."""
    d_iban = re.sub(r"\s+", "", debtor_iban or "").upper()
    d_bic = re.sub(r"\s+", "", debtor_bic or "").upper()
    valid: list[dict[str, Any]] = []
    skipped: list[str] = []
    for p in payments:
        if not p.get("sepaFreigegeben"):
            skipped.append(f"{p.get('titel', 'Posten')}: nicht für SEPA freigegeben")
            continue
        iban = re.sub(r"\s+", "", str(p.get("iban") or "")).upper()
        betrag = parse_euro(p.get("betrag")) or 0.0
        if not iban or len(iban) < 15 or betrag <= 0:
            skipped.append(f"{p.get('titel', 'Posten')}: IBAN oder Betrag ungültig")
            continue
        valid.append({**p, "iban": iban, "betrag": betrag})

    ctrl_sum = round(sum(p["betrag"] for p in valid), 2)
    tx_xml = []
    for idx, p in enumerate(valid, 1):
        end_to_end = xml_esc(re.sub(r"[^A-Za-z0-9./ -]", "", str(p.get("rechnungsnummer") or f"E2E-{idx}"))[:35] or f"E2E-{idx}")
        c_name = xml_esc(str(p.get("glaeubiger") or p.get("titel") or "Empfänger")[:70])
        c_bic = xml_esc(re.sub(r"\s+", "", str(p.get("bic") or "")).upper()[:11])
        vwz = xml_esc(str(p.get("verwendungszweck") or p.get("rechnungsnummer") or p.get("titel") or "")[:140])
        bic_block = f"<CdtrAgt><FinInstnId><BIC>{c_bic}</BIC></FinInstnId></CdtrAgt>" if c_bic else "<CdtrAgt><FinInstnId><Othr><Id>NOTPROVIDED</Id></Othr></FinInstnId></CdtrAgt>"
        tx_xml.append(
            f"<CdtTrfTxInf>"
            f"<PmtId><EndToEndId>{end_to_end}</EndToEndId></PmtId>"
            f"<Amt><InstdAmt Ccy=\"EUR\">{p['betrag']:.2f}</InstdAmt></Amt>"
            f"{bic_block}"
            f"<Cdtr><Nm>{c_name}</Nm></Cdtr>"
            f"<CdtrAcct><Id><IBAN>{xml_esc(p['iban'])}</IBAN></Id></CdtrAcct>"
            f"<RmtInf><Ustrd>{vwz}</Ustrd></RmtInf>"
            f"</CdtTrfTxInf>"
        )

    dbtr_agent = (
        f"<DbtrAgt><FinInstnId><BIC>{xml_esc(d_bic)}</BIC></FinInstnId></DbtrAgt>"
        if d_bic else "<DbtrAgt><FinInstnId><Othr><Id>NOTPROVIDED</Id></Othr></FinInstnId></DbtrAgt>"
    )
    mid = xml_esc(re.sub(r"[^A-Za-z0-9_-]", "", msg_id)[:35] or "SEPA-LAUF")
    now_iso = f"{exec_date.isoformat()}T08:00:00"
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Document xmlns="urn:iso:std:iso:20022:tech:xsd:pain.001.003.03">'
        '<CstmrCdtTrfInitn>'
        f'<GrpHdr><MsgId>{mid}</MsgId><CreDtTm>{now_iso}</CreDtTm>'
        f'<NbOfTxs>{len(valid)}</NbOfTxs><CtrlSum>{ctrl_sum:.2f}</CtrlSum>'
        f'<InitgPty><Nm>{xml_esc((debtor_name or "Kontoinhaber")[:70])}</Nm></InitgPty></GrpHdr>'
        '<PmtInf>'
        f'<PmtInfId>{mid}-P1</PmtInfId><PmtMtd>TRF</PmtMtd>'
        f'<NbOfTxs>{len(valid)}</NbOfTxs><CtrlSum>{ctrl_sum:.2f}</CtrlSum>'
        f'<ReqdExctnDt>{exec_date.isoformat()}</ReqdExctnDt>'
        f'<Dbtr><Nm>{xml_esc((debtor_name or "Kontoinhaber")[:70])}</Nm></Dbtr>'
        f'<DbtrAcct><Id><IBAN>{xml_esc(d_iban)}</IBAN></Id></DbtrAcct>'
        f'{dbtr_agent}'
        + "".join(tx_xml)
        + '</PmtInf></CstmrCdtTrfInitn></Document>'
    )
    return xml, {"anzahl": len(valid), "summe": ctrl_sum, "uebersprungen": skipped}


# ---------------------------------------------------------------------------
# Leistungsakten: Fristenrechner (SGB / AO), Untätigkeitsklage & Bescheidvergleich
# ---------------------------------------------------------------------------
def _naechster_werktag(d: date) -> date:
    """Verschiebt Wochenende (Sa/So) auf Montag gemäß § 193 BGB / § 26 SGB X / § 108 AO."""
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def frist_berechnen(
    ereignis_datum: date,
    *,
    rechtsgebiet: str = "SGB",
    bekanntgabe_fiktion: bool = True,
    monate: int = 1,
    tage: int = 0,
    fiktion_tage: int = 4,
) -> dict[str, Any]:
    """Berechnet Bekanntgabedatum und Fristende nach SGB X / AO / BGB (§ 193 BGB)."""
    zugang = _naechster_werktag(ereignis_datum + timedelta(days=fiktion_tage)) if bekanntgabe_fiktion else ereignis_datum
    if tage > 0:
        roh = zugang + timedelta(days=tage)
    else:
        roh = add_months(zugang, monate)
    ende = _naechster_werktag(roh)
    vorwarn = ende - timedelta(days=7)
    return {
        "ereignisDatum": ereignis_datum.isoformat(),
        "rechtsgebiet": rechtsgebiet,
        "bekanntgabeDatum": zugang.isoformat(),
        "rohEnde": roh.isoformat(),
        "fristEnde": ende.isoformat(),
        "vorwarnungDatum": vorwarn.isoformat(),
        "hinweis": (
            f"Zugangsfiktion +{fiktion_tage} Tage ({rechtsgebiet}-Standardabgleich inkl. § 193 BGB Wochenendverschiebung)"
            if bekanntgabe_fiktion else "Fristbeginn direkt ab Zustellungs-/Empfangsdatum"
        ),
    }


def untaetigkeit_pruefen(antrag_datum: date | None, art: str, today: date | None = None) -> dict[str, Any]:
    """Prüft die Sperrfrist für eine Untätigkeitsklage gemäß § 88 SGG (6 Mon. Antrag / 3 Mon. Widerspruch)."""
    if not antrag_datum:
        return {"faellig": False, "stichtag": None, "tage": None, "hinweis": "Kein Datum hinterlegt"}
    heute = today or date.today()
    monate = 3 if "widerspruch" in (art or "").lower() else 6
    stichtag = add_months(antrag_datum, monate)
    diff = (stichtag - heute).days
    return {
        "faellig": diff <= 0,
        "monate": monate,
        "stichtag": stichtag.isoformat(),
        "tage": diff,
        "hinweis": (
            f"Untätigkeitsklage nach § 88 SGG seit {abs(diff)} Tag(en) zulässig"
            if diff <= 0 else f"Noch {diff} Tag(e) bis zum Ablauf der {monate}-Monats-Frist (§ 88 SGG)"
        ),
    }


def bescheid_vergleich(alt: dict[str, Any], neu: dict[str, Any]) -> dict[str, Any]:
    """Vergleicht Monatsbeträge und Eckdaten zweier Bescheide (z. B. vorläufig vs. endgültig)."""
    alt_m = alt.get("monatsbetraege") or {}
    neu_m = neu.get("monatsbetraege") or {}
    if isinstance(alt_m, str):
        try:
            alt_m = json.loads(alt_m)
        except ValueError:
            alt_m = {}
    if isinstance(neu_m, str):
        try:
            neu_m = json.loads(neu_m)
        except ValueError:
            neu_m = {}

    monate = sorted(set(alt_m.keys()) | set(neu_m.keys()))
    zeilen = []
    sum_alt = sum_neu = 0.0
    for m in monate:
        va = parse_euro(alt_m.get(m)) or 0.0
        vn = parse_euro(neu_m.get(m)) or 0.0
        diff = round(vn - va, 2)
        sum_alt = round(sum_alt + va, 2)
        sum_neu = round(sum_neu + vn, 2)
        zeilen.append({"monat": m, "alt": va, "neu": vn, "differenz": diff})

    if not zeilen:
        ba = parse_euro(alt.get("betragMonat") or alt.get("BetragMonat")) or 0.0
        bn = parse_euro(neu.get("betragMonat") or neu.get("BetragMonat")) or 0.0
        sum_alt, sum_neu = ba, bn
        zeilen.append({"monat": "Monatsbetrag", "alt": ba, "neu": bn, "differenz": round(bn - ba, 2)})

    diff_total = round(sum_neu - sum_alt, 2)
    return {
        "altTitel": str(alt.get("titel") or alt.get("Title") or "Alter Bescheid"),
        "neuTitel": str(neu.get("titel") or neu.get("Title") or "Neuer Bescheid"),
        "summeAlt": sum_alt,
        "summeNeu": sum_neu,
        "differenzGesamt": diff_total,
        "bewertung": "Nachzahlung" if diff_total > 0.009 else ("Rückforderung" if diff_total < -0.009 else "Unverändert"),
        "zeilen": zeilen,
    }

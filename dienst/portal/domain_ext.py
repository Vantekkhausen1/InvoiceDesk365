"""Fachlogik-Erweiterungen aus InvoiceDesk-main.zip (IBAN Mod-97, Lohn-Plausibilität,
Zähler/Nebenkosten, Bank-±2T-Duplikate, Bescheid-Monatsraster, § 88 SGG Mustertext).
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any

from .domain import add_months, parse_euro


# ---------------------------------------------------------------------------
# IBAN Mod-97 Validierung (ISO 13616)
# ---------------------------------------------------------------------------
def validate_iban(iban: str) -> tuple[bool, str]:
    s = re.sub(r"\s+", "", str(iban or "")).upper()
    if not s:
        return True, ""
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}", s):
        return False, "IBAN-Format ungültig (erwartet Ländercode + 2 Prüfziffern + Kontonr.)."
    if s.startswith("DE") and len(s) != 22:
        return False, "Deutsche IBAN muss genau 22 Zeichen lang sein."
    rearr = s[4:] + s[:4]
    num_str = "".join(str(ord(ch) - 55) if ch.isalpha() else ch for ch in rearr)
    if int(num_str) % 97 != 1:
        return False, "IBAN-Prüfziffer (Mod-97) ist ungültig."
    return True, s


# ---------------------------------------------------------------------------
# Lohnabrechnungen & Nachberechnungen (DATEV-Modi + Plausibilitätsprüfung)
# ---------------------------------------------------------------------------
def lohn_plausibilitaet(entry: dict[str, Any]) -> dict[str, Any]:
    """Prüft Lohnschein-Werte auf Rechenstimmigkeit und erkennt gemischte Nachberechnungs-Modi."""
    g = lambda k: parse_euro(entry.get(k)) or 0.0
    brutto = g("gesamtbrutto")
    steuern = g("lohnsteuer") + g("soli") + g("kirchensteuer")
    sv = g("kvAn") + g("pvAn") + g("rvAn") + g("avAn")
    netto = g("nettoverdienst")
    sonst = g("sonstigeAbzuege")
    ausz = g("auszahlungsbetrag")
    modus = str(entry.get("korrekturModus") or "normal")  # normal | differenz | ersetzend

    warnungen: list[str] = []
    erwartetes_netto = round(brutto - steuern - sv, 2)
    diff_netto = round(netto - erwartetes_netto, 2)
    if abs(diff_netto) > 0.05:
        if modus == "differenz" and brutto > 100 and abs(netto) < 50:
            warnungen.append("Differenz-Modus gewählt, aber Gesamtbrutto eingetragen! Bei Nachberechnung bitte nur Differenzen (±) oder den Modus 'Ersetzend' wählen.")
        else:
            warnungen.append(f"Abweichung Netto: erwartet {erwartetes_netto:.2f} € (Brutto − Steuern − SV), erfasst {netto:.2f} € (Diff: {diff_netto:+.2f} €).")

    erwartete_ausz = round(netto - sonst, 2)
    diff_ausz = round(ausz - erwartete_ausz, 2)
    if ausz != 0 and abs(diff_ausz) > 0.05:
        warnungen.append(f"Abweichung Auszahlung: erwartet {erwartete_ausz:.2f} €, erfasst {ausz:.2f} € (Diff: {diff_ausz:+.2f} €).")
        if modus in ("differenz", "ersetzend") and abs(sonst) > 100:
            warnungen.append("Hinweis: DATEV-Zeile 'bereits ausbezahlt' NICHT als 'Sonstige Abzüge' erfassen!")

    return {
        "ok": len(warnungen) == 0,
        "modus": modus,
        "steuernGesamt": round(steuern, 2),
        "svGesamt": round(sv, 2),
        "erwartetesNetto": erwartetes_netto,
        "diffNetto": diff_netto,
        "erwarteteAuszahlung": erwartete_ausz,
        "diffAuszahlung": diff_ausz,
        "warnungen": warnungen,
    }


# ---------------------------------------------------------------------------
# Zähler & Nebenkostenabrechnung
# ---------------------------------------------------------------------------
def zaehler_verbrauch(start_val: float, end_val: float, factor: float = 1.0, price_per_unit: float = 0.0) -> dict[str, float]:
    units = round(max(0.0, float(end_val) - float(start_val)), 3)
    weighted = round(units * (float(factor) if factor else 1.0), 3)
    cost = round(weighted * float(price_per_unit or 0.0), 2)
    return {"einheiten": units, "gewichtet": weighted, "kosten": cost}


def nebenkosten_saldo(gesamtkosten: float, vorauszahlungen: float) -> dict[str, Any]:
    diff = round(float(gesamtkosten or 0.0) - float(vorauszahlungen or 0.0), 2)
    return {
        "ergebnis": diff,
        "art": "Nachzahlung" if diff > 0.009 else ("Guthaben" if diff < -0.009 else "Ausgeglichen"),
    }


# ---------------------------------------------------------------------------
# Bank-Duplikaterkennung (±2 Tage Wertstellungs-/Buchungsdatum-Toleranz)
# ---------------------------------------------------------------------------
def bank_fuzzy_duplikat(
    datum_iso: str,
    betrag: float,
    gegenkonto: str,
    zweck: str,
    bestehende: list[dict[str, Any]],
    import_batch: str = "",
) -> dict[str, Any] | None:
    """Erkennt Doppelbuchungen über verschiedene Importläufe inkl. ±2 Tage Toleranz."""
    try:
        d_new = date.fromisoformat(str(datum_iso)[:10])
    except ValueError:
        return None
    g_new = re.sub(r"[^a-z0-9]+", "", str(gegenkonto or "").lower())
    z_new = re.sub(r"[^a-z0-9]+", "", str(zweck or "").lower())[:80]
    b_new = round(float(betrag), 2)

    for tx in bestehende:
        # Echte Mehrfachbuchungen innerhalb derselben Import-Datei bleiben erhalten
        if import_batch and str(tx.get("ImportBatch") or "") == import_batch:
            continue
        t_amt = parse_euro(tx.get("Betrag") if "Betrag" in tx else tx.get("betrag"))
        if t_amt is None or abs(t_amt - b_new) >= 0.01:
            continue
        d_raw = str(tx.get("Buchungsdatum") or tx.get("buchungsdatum") or "")[:10]
        try:
            d_old = date.fromisoformat(d_raw)
        except ValueError:
            continue
        if abs((d_new - d_old).days) > 2:
            continue
        g_old = re.sub(r"[^a-z0-9]+", "", str(tx.get("Gegenkonto") or tx.get("gegenkonto") or "").lower())
        z_old = re.sub(r"[^a-z0-9]+", "", str(tx.get("Verwendungszweck") or tx.get("verwendungszweck") or "").lower())[:80]
        if (g_new and g_old and g_new == g_old) or (z_new and z_old and z_new[:40] == z_old[:40]):
            return {"id": tx.get("_id") or tx.get("id"), "grund": f"Gleicher Betrag & Empfänger innerhalb von {abs((d_new - d_old).days)} Tag(en)"}
    return None


# ---------------------------------------------------------------------------
# Bescheid: Monatsbeträge-Raster aus BWZ automatisch vorbefüllen
# ---------------------------------------------------------------------------
def bwz_monatsraster(bwz_von: date, bwz_bis: date, betrag_monat: float) -> dict[str, float]:
    out: dict[str, float] = {}
    cur = date(bwz_von.year, bwz_von.month, 1)
    end = date(bwz_bis.year, bwz_bis.month, 1)
    val = round(float(betrag_monat or 0.0), 2)
    idx = 0
    while cur <= end and idx < 60:
        out[f"{cur.year:04d}-{cur.month:02d}"] = val
        cur = add_months(cur, 1)
        idx += 1
    return out


# ---------------------------------------------------------------------------
# Dynamische Belegart-Auswertung (Schlussrechnung Live-Differenz)
# ---------------------------------------------------------------------------
def belegart_berechnung(belegart: str, betrag: float, zusatzdaten: dict[str, Any]) -> dict[str, Any]:
    if belegart == "Schlussrechnung":
        abschlaege = parse_euro(zusatzdaten.get("gezahlteAbschlaege")) or 0.0
        rest = round(float(betrag or 0.0) - abschlaege, 2)
        return {"typ": "Schlussrechnung", "abschlaege": abschlaege, "restbetrag": rest, "bewertung": "Nachzahlung" if rest > 0 else ("Guthaben" if rest < 0 else "Ausgeglichen")}
    if belegart == "Abschlagsrechnung":
        return {"typ": "Abschlagsrechnung", "periode": str(zusatzdaten.get("abrechnungszeitraum") or "")}
    if belegart == "Korrekturrechnung":
        return {"typ": "Korrekturrechnung", "ursprungNr": str(zusatzdaten.get("ursprungsRechnungsnummer") or "")}
    return {"typ": belegart}


# ---------------------------------------------------------------------------
# § 88 SGG Sachstandsanfrage / Untätigkeitsklage Mustertext
# ---------------------------------------------------------------------------
def untaetigkeit_mustertext(akte: dict[str, Any], art: str = "sachstand") -> tuple[str, str]:
    az = akte.get("aktenzeichen") or akte.get("aktenNr") or "-"
    leistung = akte.get("leistungsart") or "Leistung"
    antrag = str(akte.get("antragAm") or "")[:10]
    antrag_de = f"{antrag[8:10]}.{antrag[5:7]}.{antrag[0:4]}" if len(antrag) == 10 else antrag
    if art == "klage":
        betreff = f"Untätigkeitsklage gemäß § 88 SGG – {leistung} (Az.: {az})"
        text = (
            f"Sehr geehrte Damen und Herren,\n\n"
            f"hiermit erhebe ich gemäß § 88 Abs. 1 SGG Untätigkeitsklage gegen die oben genannte Behörde.\n\n"
            f"Am {antrag_de} habe ich den Antrag auf {leistung} (Aktenzeichen: {az}) gestellt. "
            f"Seit der Antragstellung sind mehr als sechs Monate vergangen, ohne dass über den Antrag in der Sache entschieden wurde. "
            f"Ein zureichender Grund für die Verzögerung ist nicht erkennbar.\n\n"
            f"Ich beantrage, die Beklagte zu verurteilen, den Antrag vom {antrag_de} unter Beachtung der Rechtsauffassung des Gerichts zu bescheiden.\n\n"
            f"Mit freundlichen Grüßen"
        )
    else:
        betreff = f"Sachstandsanfrage mit Fristsetzung (§ 88 SGG) – {leistung} (Az.: {az})"
        text = (
            f"Sehr geehrte Damen und Herren,\n\n"
            f"bezugnehmend auf meinen Antrag auf {leistung} vom {antrag_de} (Aktenzeichen: {az}) bitte ich höflich um Mitteilung des aktuellen Bearbeitungsstandes.\n\n"
            f"Sofern mir bis zum Ablauf von 14 Tagen ab Zugang dieses Schreibens kein Bescheid bzw. keine nachvollziehbare Begründung der Verzögerung vorliegt, "
            f"behalte ich mir die Erhebung einer Untätigkeitsklage gemäß § 88 SGG ausdrücklich vor.\n\n"
            f"Mit freundlichen Grüßen"
        )
    return betreff, text

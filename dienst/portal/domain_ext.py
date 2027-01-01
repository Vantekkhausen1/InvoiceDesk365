"""Fachlogik-Erweiterungen:
- Verlustfreie Fachdaten-Kodierung in SharePoint-Notizfeldern
- IBAN Mod-97, Lohn-Plausibilität (alle 29 DATEV-Felder), Werktags- & § 3 EFZG-Rechner
- Vertragsspezifische Analysen (Kündigung § 309 Nr. 9 BGB, Miete § 558 BGB, Energie, Arbeit, Versicherung, Kredit, Garantie)
- Zähler-Jahreshochrechnung & Nebenkosten-Prüfung (§ 556 Abs. 3 BGB + § 2 BetrKV + § 35a EStG)
- Gesundheit § 62 SGB V Belastungsgrenze (2 % / 1 % Chroniker)
- Fallakten-Berechnungskern nach Vorbild PROSOZ / COLIBRI / A2LL (§ 11b SGB II Freibetrag, § 21 Mehrbedarfe, § 22 KdU, §§ 42a/43 Aufrechnung, 6-fach Musterschreiben)
- Steuerakten-Berechnungskern nach AO / EStG (Anlage N Pendler/Homeoffice, Vorsorge, § 33 Abs. 3 EStG Zumutbarkeit, § 35a EStG, Bescheid-Abweichung, 5-fach AO-Schreiben)
"""
from __future__ import annotations

import json
import math
import re
from datetime import date, timedelta
from typing import Any

from .domain import add_months, frist_berechnen, parse_euro

FACH_MARKER = "[FACH-DATEN]: "
ALT_MARKER = "[AKTEN-DATEN]: "

REGELBEDARF_STUFEN: dict[str, float] = {
    "RBS 1 (Alleinstehend / Alleinerziehend)": 563.0,
    "RBS 2 (Volljährige Partner je)": 506.0,
    "RBS 3 (Volljährig im Haushalt / U25)": 451.0,
    "RBS 4 (Jugendliche 14–17 J.)": 471.0,
    "RBS 5 (Kinder 6–13 J.)": 390.0,
    "RBS 6 (Kinder 0–5 J.)": 357.0,
}

NICHT_UMLAGEFAEHIGE_STICHWORTE = (
    "instandhaltung", "instandsetzung", "reparatur", "rücklage", "ruecklage",
    "verwaltung", "hausverwaltung", "bankgebühr", "kontoführung", "leerstand",
    "mietausfall", "rechtschutz", "rechtsberatung", "anschaffung",
)


def _iso_de(iso_str: str) -> str:
    s = str(iso_str or "")[:10]
    return f"{s[8:10]}.{s[5:7]}.{s[0:4]}" if len(s) == 10 and s[4] == "-" else (s or "–")


def _parse_d(raw: Any) -> date | None:
    s = str(raw or "").strip()[:10]
    if not s:
        return None
    try:
        return date.fromisoformat(s)
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Verlustfreie Fachdaten-Persistenz in Notizen (100% SharePoint-kompatibel)
# ---------------------------------------------------------------------------
def decode_fach_notizen(raw: Any) -> tuple[str, dict[str, Any]]:
    """Trennt Freitext-Notiz und eingebettete JSON-Fachdaten aus einer SharePoint-Notizspalte."""
    text = str(raw or "")
    for marker in (FACH_MARKER, ALT_MARKER):
        if marker in text:
            head, tail = text.split(marker, 1)
            line = tail.splitlines()[0].strip()
            try:
                data = json.loads(line)
                if not isinstance(data, dict):
                    data = {}
            except ValueError:
                data = {}
            if "--- Zusatzdaten ---" in head:
                head = head.split("--- Zusatzdaten ---", 1)[0]
            return head.strip(), data
    return text.strip(), {}


def encode_fach_notizen(plain: str, fachdaten: dict[str, Any] | None) -> str:
    """Kombiniert Freitext-Notiz und strukturierte Fachdaten verlustfrei in einem Notizfeld."""
    clean_plain = str(plain or "").strip()
    for m in (FACH_MARKER, ALT_MARKER):
        if m in clean_plain:
            clean_plain = clean_plain.split(m, 1)[0].strip()
    clean_data = {
        k: v for k, v in (fachdaten or {}).items()
        if v not in (None, "", [], {})
    }
    if not clean_data:
        return clean_plain
    payload = f"{FACH_MARKER}{json.dumps(clean_data, ensure_ascii=False)}"
    return f"{clean_plain}\n\n{payload}" if clean_plain else payload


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
# Lohnabrechnungen (alle 29 Felder + Plausibilitätsprüfung + Vertragsabgleich)
# ---------------------------------------------------------------------------
LOHN_EXTRA_KEYS: tuple[str, ...] = (
    "grundgehalt", "zuschlaegeSteuerfrei", "einmalbezuege", "sachbezuege",
    "vwlArbeitgeber", "bavEntgeltumwandlung", "steuerklasse", "kinderfreibetraege",
    "steuerfaktor", "kirchensteuerMerkmal", "svTage", "bezahlteStunden",
    "kvAg", "rvAg", "avAg", "pvAg", "urlaubGenommen", "resturlaub", "personalnummer",
)


def lohn_plausibilitaet(entry: dict[str, Any], vertrag: dict[str, Any] | None = None) -> dict[str, Any]:
    """Prüft Lohnschein-Werte auf Rechenstimmigkeit, DATEV-Modi und Abweichung zum Arbeitsvertrag."""
    g = lambda k: parse_euro(entry.get(k)) or 0.0
    brutto = g("gesamtbrutto")
    steuern = g("lohnsteuer") + g("soli") + g("kirchensteuer")
    sv = g("kvAn") + g("pvAn") + g("rvAn") + g("avAn")
    netto = g("nettoverdienst")
    sonst = g("sonstigeAbzuege")
    bav = g("bavEntgeltumwandlung")
    sach = g("sachbezuege")
    ausz = g("auszahlungsbetrag")
    modus = str(entry.get("korrekturModus") or "normal")

    warnungen: list[str] = []
    erwartetes_netto = round(brutto - bav - steuern - sv, 2)
    diff_netto = round(netto - erwartetes_netto, 2)
    if abs(diff_netto) > 0.05:
        if modus == "differenz" and brutto > 100 and abs(netto) < 50:
            warnungen.append("Differenz-Modus gewählt, aber Gesamtbrutto eingetragen! Bei Nachberechnung bitte nur Differenzen (±) oder den Modus 'Ersetzend' wählen.")
        else:
            warnungen.append(f"Abweichung Netto: erwartet {erwartetes_netto:.2f} € (Brutto − Steuern − SV − bAV), erfasst {netto:.2f} € (Diff: {diff_netto:+.2f} €).")

    erwartete_ausz = round(netto - sonst - sach, 2)
    diff_ausz = round(ausz - erwartete_ausz, 2)
    if ausz != 0 and abs(diff_ausz) > 0.05:
        warnungen.append(f"Abweichung Auszahlung: erwartet {erwartete_ausz:.2f} €, erfasst {ausz:.2f} € (Diff: {diff_ausz:+.2f} €).")
        if modus in ("differenz", "ersetzend") and abs(sonst) > 100:
            warnungen.append("Hinweis: DATEV-Zeile 'bereits ausbezahlt' NICHT als 'Sonstige Abzüge' erfassen!")

    soll_brutto = None
    diff_vertrag = None
    if vertrag and modus != "differenz":
        zd = vertrag.get("zusatzdaten") or {}
        sb = parse_euro(zd.get("bruttoMonat")) or parse_euro(vertrag.get("betrag"))
        if sb and sb > 0:
            soll_brutto = round(sb, 2)
            einmal = g("einmalbezuege") + g("zuschlaegeSteuerfrei")
            diff_vertrag = round((brutto - einmal) - soll_brutto, 2)
            if abs(diff_vertrag) > 5.0:
                warnungen.append(f"Abweichung zum Arbeitsvertrag ({vertrag.get('aktenNr') or vertrag.get('titel')}): Soll-Grundbrutto {soll_brutto:.2f} €, Ist (ohne Einmalbezüge) {brutto - einmal:.2f} € ({diff_vertrag:+.2f} €).")

    return {
        "ok": len(warnungen) == 0,
        "modus": modus,
        "steuernGesamt": round(steuern, 2),
        "svGesamt": round(sv, 2),
        "agAnteileGesamt": round(g("kvAg") + g("rvAg") + g("avAg") + g("pvAg"), 2),
        "erwartetesNetto": erwartetes_netto,
        "diffNetto": diff_netto,
        "erwarteteAuszahlung": erwartete_ausz,
        "diffAuszahlung": diff_ausz,
        "sollBruttoVertrag": soll_brutto,
        "diffVertrag": diff_vertrag,
        "warnungen": warnungen,
    }


def werktage_zwischen(von_iso: str, bis_iso: str, wochentage: int = 5) -> float:
    """Berechnet Arbeitstage zwischen zwei ISO-Daten (Mo–Fr bzw. anteilig bei Teilzeit-Wochentagen)."""
    d1, d2 = _parse_d(von_iso), _parse_d(bis_iso)
    if not d1 or not d2 or d2 < d1:
        return 0.0
    mo_fr = 0
    cur = d1
    while cur <= d2 and (cur - d1).days <= 370:
        if cur.weekday() < 5:
            mo_fr += 1
        cur += timedelta(days=1)
    if wochentage and wochentage != 5:
        return round(mo_fr * (wochentage / 5.0), 1)
    return float(mo_fr)


# ---------------------------------------------------------------------------
# Zähler & Nebenkostenabrechnung (§ 556 Abs. 3 BGB + § 2 BetrKV + § 35a EStG)
# ---------------------------------------------------------------------------
def zaehler_verbrauch(start_val: float, end_val: float, factor: float = 1.0, price_per_unit: float = 0.0) -> dict[str, float]:
    units = round(max(0.0, float(end_val) - float(start_val)), 3)
    weighted = round(units * (float(factor) if factor else 1.0), 3)
    cost = round(weighted * float(price_per_unit or 0.0), 2)
    return {"einheiten": units, "gewichtet": weighted, "kosten": cost}


def zaehler_auswertung(z: dict[str, Any]) -> dict[str, Any]:
    """Berechnet aus der Ablesungshistorie Verbrauch, Tagesdurchschnitt, Jahreshochrechnung und Abschlagsempfehlung."""
    raw_abl = z.get("ablesungen") or []
    pts: list[tuple[date, float, str]] = []
    for a in raw_abl:
        if not isinstance(a, dict):
            continue
        d = _parse_d(a.get("datum"))
        st = parse_euro(a.get("stand"))
        if d is not None and st is not None:
            pts.append((d, st, str(a.get("art") or "Regelablesung")))
    pts.sort(key=lambda x: x[0])

    ap_raw = float(z.get("arbeitspreis") or 0.0)
    # Wenn Arbeitspreis > 2.5 bei Strom/Gas eingegeben wurde (z. B. 32.5 ct/kWh), automatisch in €/kWh umrechnen
    ap_eur = ap_raw / 100.0 if ap_raw > 2.5 and str(z.get("medium") or "").lower() in ("strom", "gas", "fernwärme", "heizstrom") else ap_raw
    gp_monat = float(z.get("grundpreisMonat") or 0.0)
    abschlag = float(z.get("abschlag") or 0.0)

    if len(pts) < 2:
        letzter = pts[-1][1] if pts else None
        letztes_datum = pts[-1][0].isoformat() if pts else ""
        return {
            "anzahlAblesungen": len(pts),
            "letzterStand": letzter,
            "letztesDatum": letztes_datum,
            "verbrauchZeitraum": 0.0,
            "tageZeitraum": 0,
            "tagesdurchschnitt": 0.0,
            "jahreshochrechnung": 0.0,
            "jahreskostenPrognose": round(gp_monat * 12.0, 2),
            "jahresabschlagAktuell": round(abschlag * 12.0, 2),
            "prognoseSaldo": round(abschlag * 12.0 - gp_monat * 12.0, 2),
            "empfohlenerAbschlag": round(gp_monat, 2),
        }

    d_start, v_start, _ = pts[0]
    d_end, v_end, _ = pts[-1]
    tage = max(1, (d_end - d_start).days)
    verbr = max(0.0, round(v_end - v_start, 2))
    pro_tag = verbr / tage
    jahres_verbr = round(pro_tag * 365.0, 1)
    jahres_kosten = round(jahres_verbr * ap_eur + gp_monat * 12.0, 2)
    gezahlt_jahr = round(abschlag * 12.0, 2)
    saldo = round(gezahlt_jahr - jahres_kosten, 2)  # positiv = Guthaben, negativ = Nachzahlung
    empf = round(math.ceil((jahres_kosten / 12.0) * 1.03), 2) if jahres_kosten > 0 else 0.0
    return {
        "anzahlAblesungen": len(pts),
        "letzterStand": v_end,
        "letztesDatum": d_end.isoformat(),
        "verbrauchZeitraum": verbr,
        "tageZeitraum": tage,
        "tagesdurchschnitt": round(pro_tag, 2),
        "jahreshochrechnung": jahres_verbr,
        "arbeitspreisEffektivEur": round(ap_eur, 4),
        "jahreskostenPrognose": jahres_kosten,
        "jahresabschlagAktuell": gezahlt_jahr,
        "prognoseSaldo": saldo,
        "empfohlenerAbschlag": empf,
    }


def nebenkosten_saldo(gesamtkosten: float, vorauszahlungen: float) -> dict[str, Any]:
    diff = round(float(gesamtkosten or 0.0) - float(vorauszahlungen or 0.0), 2)
    return {
        "ergebnis": diff,
        "art": "Nachzahlung" if diff > 0.009 else ("Guthaben" if diff < -0.009 else "Ausgeglichen"),
    }


def nebenkosten_pruefung(nk: dict[str, Any], vertrag: dict[str, Any] | None = None, today: date | None = None) -> dict[str, Any]:
    """Prüft Betriebskostenabrechnung nach § 556 Abs. 3 BGB (12-Monats-Frist), § 2 BetrKV & § 35a EStG."""
    heute = today or date.today()
    bis_d = _parse_d(nk.get("zeitraumBis"))
    von_d = _parse_d(nk.get("zeitraumVon"))
    fach = nk.get("fachdaten") or {}
    zugang_d = _parse_d(fach.get("zugangAm") or nk.get("zugangAm"))

    gesamtkosten = float(nk.get("gesamtkosten") or 0.0)
    voraus = float(nk.get("vorauszahlungen") or 0.0)
    saldo_info = nebenkosten_saldo(gesamtkosten, voraus)
    ergebnis = float(nk.get("ergebnis") if nk.get("ergebnis") not in (None, "") else saldo_info["ergebnis"])

    warnungen: list[str] = []
    hinweise: list[str] = []

    # 1. Abrechnungszeitraum max. 12 Monate (§ 556 Abs. 3 S. 1 BGB)
    if von_d and bis_d and (bis_d - von_d).days > 366:
        warnungen.append(f"Abrechnungszeitraum überschreitet 12 Monate ({(bis_d - von_d).days} Tage, Verstoß gegen § 556 Abs. 3 S. 1 BGB).")

    # 2. 12-Monats-Ausschlussfrist (§ 556 Abs. 3 S. 2 & 3 BGB)
    ausschluss_frist = None
    verfristet = False
    if bis_d:
        # Ende des 12. Monats nach Ende des Abrechnungszeitraums
        end_m = add_months(date(bis_d.year, bis_d.month, 1), 13) - timedelta(days=1)
        ausschluss_frist = end_m.isoformat()
        check_d = zugang_d or heute
        if check_d > end_m:
            verfristet = True
            if ergebnis > 0:
                warnungen.append(
                    f"Nachforderung ({ergebnis:.2f} €) nach § 556 Abs. 3 S. 3 BGB ausgeschlossen! "
                    f"Ausschlussfrist endete am {_iso_de(ausschluss_frist)} (Zugang: {_iso_de(zugang_d.isoformat()) if zugang_d else 'noch offen'})."
                )
            else:
                hinweise.append("Abrechnung verspätet zugegangen – ein Guthaben muss der Vermieter dennoch voll auszahlen!")

    # 3. Wohnflächen-Abgleich mit Mietvertrag (>10 % BGH-Grenze / exakte Fläche)
    nk_qm = float(nk.get("wohnflaeche") or 0.0)
    v_qm = parse_euro((vertrag or {}).get("zusatzdaten", {}).get("wohnflaeche")) if vertrag else None
    if nk_qm > 0 and v_qm and abs(nk_qm - v_qm) > 0.5:
        warnungen.append(f"Wohnflächen-Abweichung: Abrechnung nennt {nk_qm:g} m², Mietvertrag weist {v_qm:g} m² aus!")

    # 4. Einzelpositionen nach § 2 BetrKV & § 35a EStG prüfen
    positionen = nk.get("positionen") or []
    sum_pos = 0.0
    sum_35a = 0.0
    nicht_umlagefaehig: list[dict[str, Any]] = []
    for p in positionen:
        if not isinstance(p, dict):
            continue
        bez = str(p.get("bezeichnung") or p.get("name") or "")
        anteil = parse_euro(p.get("anteil") if "anteil" in p else p.get("betrag")) or 0.0
        p35a = parse_euro(p.get("anteil35a")) or 0.0
        umlage_ok = p.get("umlagefaehig", True)
        sum_pos += anteil
        sum_35a += p35a
        low = bez.lower()
        if umlage_ok is False or any(w in low for w in NICHT_UMLAGEFAEHIGE_STICHWORTE):
            nicht_umlagefaehig.append({"bezeichnung": bez, "betrag": round(anteil, 2)})

    if nicht_umlagefaehig:
        abzug = sum(x["betrag"] for x in nicht_umlagefaehig)
        warnungen.append(
            f"{len(nicht_umlagefaehig)} nicht umlagefähige Position(en) (§ 1 Abs. 2 BetrKV) im Umfang von {abzug:.2f} € erkannt: "
            + ", ".join(f"{x['bezeichnung']} ({x['betrag']:.2f} €)" for x in nicht_umlagefaehig)
        )
    if positionen and gesamtkosten > 0 and abs(sum_pos - gesamtkosten) > 1.0:
        warnungen.append(f"Rechendifferenz: Summe der Einzelpositionen ({sum_pos:.2f} €) weicht von Gesamtkosten ({gesamtkosten:.2f} €) ab.")

    # 5. Widerspruchs- & Belegeinsichts-Musterschreiben (§ 259 BGB / § 556 Abs. 3 S. 5 BGB)
    vermieter = (vertrag or {}).get("partner") or "Vermieter / Hausverwaltung"
    zeitraum_lbl = f"{_iso_de(nk.get('zeitraumVon') or '')} bis {_iso_de(nk.get('zeitraumBis') or '')}"
    beanstandungen = "\n".join(f"- {w}" for w in warnungen) if warnungen else "- Bitte um Übersendung der Einzelbelege, Verträge und Ableseprotokolle (§ 259 BGB)."
    widerspruch_text = (
        f"Sehr geehrte Damen und Herren,\n\n"
        f"gegen die Betriebskostenabrechnung für den Zeitraum {zeitraum_lbl} erhebe ich hiermit fristgemäß Einwendungen gemäß § 556 Abs. 3 Satz 5 BGB.\n\n"
        f"Im Einzelnen beanstande ich folgende Punkte bzw. bitte um Prüfung:\n{beanstandungen}\n\n"
        f"Zugleich bitte ich gemäß § 259 BGB um Gewährung der Belegeinsicht (gerne durch Übersendung digitaler Belegkopien). "
        f"Bis zur Klärung und Belegprüfung mache ich von meinem Zurückbehaltungsrecht gemäß § 273 BGB Gebrauch.\n\n"
        f"Mit freundlichen Grüßen"
    )

    return {
        "ok": len(warnungen) == 0,
        "saldo": round(ergebnis, 2),
        "saldoArt": "Nachzahlung" if ergebnis > 0.009 else ("Guthaben" if ergebnis < -0.009 else "Ausgeglichen"),
        "ausschlussFrist": ausschluss_frist,
        "verfristet": verfristet,
        "summePositionen": round(sum_pos, 2),
        "nichtUmlagefaehig": nicht_umlagefaehig,
        "summeNichtUmlagefaehig": round(sum(x["betrag"] for x in nicht_umlagefaehig), 2),
        "paragraph35aSumme": round(sum_35a, 2),
        "paragraph35aSteuerabzug": round(min(4000.0, sum_35a * 0.20), 2),
        "kostenProQmMonat": round(gesamtkosten / nk_qm / 12.0, 2) if nk_qm > 0 else None,
        "warnungen": warnungen,
        "hinweise": hinweise,
        "widerspruchBetreff": f"Einwendungen & Belegeinsicht zur Betriebskostenabrechnung ({zeitraum_lbl})",
        "widerspruchEmpfaenger": vermieter,
        "widerspruchText": widerspruch_text,
    }


# ---------------------------------------------------------------------------
# Gesundheit: § 62 SGB V Belastungsgrenze (2 % / 1 % Chroniker)
# ---------------------------------------------------------------------------
def gesundheit_belastungsgrenze(
    eintraege: list[dict[str, Any]],
    jahresbrutto: float,
    chronisch: bool = False,
    verheiratet: bool = False,
    kinder_anzahl: int = 0,
    jahr: str = "",
) -> dict[str, Any]:
    """Berechnet die gesetzliche Zuzahlungs-Belastungsgrenze nach § 62 SGB V sowie § 33 EStG-Eigenanteile."""
    freibetrag_partner = 6741.0 if verheiratet else 0.0
    freibetrag_kinder = max(0, int(kinder_anzahl)) * 9600.0
    massgeblich = max(0.0, float(jahresbrutto or 0.0) - freibetrag_partner - freibetrag_kinder)
    satz = 0.01 if chronisch else 0.02
    grenze = round(massgeblich * satz, 2)

    zuzahlungen = 0.0
    gesamtkosten = 0.0
    erstattungen = 0.0
    eigenanteile_33 = 0.0
    for e in eintraege:
        d = str(e.get("datum") or "")
        if jahr and d and not d.startswith(str(jahr)):
            continue
        kosten = float(e.get("kosten") or 0.0)
        zuz = float(e.get("zuzahlung") or 0.0)
        fd = e.get("fachdaten") or {}
        erst = (parse_euro(fd.get("erstattetKasse")) or 0.0) + (parse_euro(fd.get("erstattetZusatz")) or 0.0)
        eigen = max(0.0, kosten - erst) if kosten > 0 else zuz
        zuzahlungen += zuz
        gesamtkosten += kosten
        erstattungen += erst
        if fd.get("steuerRelevant", True):
            eigenanteile_33 += eigen if kosten > 0 else zuz

    ueberschreitung = round(zuzahlungen - grenze, 2)
    return {
        "jahr": jahr or "Alle",
        "jahresbrutto": round(float(jahresbrutto or 0.0), 2),
        "freibetraege": round(freibetrag_partner + freibetrag_kinder, 2),
        "massgeblichesEinkommen": round(massgeblich, 2),
        "satzProzent": 1 if chronisch else 2,
        "belastungsgrenze": grenze,
        "zuzahlungenGesamt": round(zuzahlungen, 2),
        "befreiungMoeglich": ueberschreitung > 0 and grenze >= 0,
        "erstattungsanspruchKasse": max(0.0, ueberschreitung),
        "restBisGrenze": max(0.0, round(grenze - zuzahlungen, 2)),
        "gesamtkostenBelege": round(gesamtkosten, 2),
        "erstattungenGesamt": round(erstattungen, 2),
        "eigenanteilSteuer33": round(eigenanteile_33, 2),
    }


# ---------------------------------------------------------------------------
# Vertragsspezifische Fachanalyse (alle Vertragstypen + Kündigung + Sub-Items)
# ---------------------------------------------------------------------------
def vertrag_fachanalyse(
    vertrag: dict[str, Any],
    *,
    lohn_rows: list[dict[str, Any]] | None = None,
    abw_rows: list[dict[str, Any]] | None = None,
    zaehler_rows: list[dict[str, Any]] | None = None,
    nk_rows: list[dict[str, Any]] | None = None,
    schaeden_rows: list[dict[str, Any]] | None = None,
    gesundheit_rows: list[dict[str, Any]] | None = None,
    kredit_rows: list[dict[str, Any]] | None = None,
    rechnungen_rows: list[dict[str, Any]] | None = None,
    today: date | None = None,
) -> dict[str, Any]:
    """Berechnet Kündigungsstichtage (§ 309 Nr. 9 BGB), Jahreskosten, Musterschreiben und typspezifische Kennzahlen."""
    heute = today or date.today()
    zd = vertrag.get("zusatzdaten") or {}
    betrag = float(vertrag.get("betrag") or 0.0)
    iv = str(vertrag.get("intervall") or "monatlich").lower()
    div = 1.0 if iv == "monatlich" else (3.0 if "viertel" in iv or "quart" in iv else (6.0 if "halb" in iv else (12.0 if "jähr" in iv else 0.0)))
    kosten_monat = round(betrag / div, 2) if div > 0 else 0.0
    kosten_jahr = round(kosten_monat * 12.0, 2) if div > 0 else round(betrag, 2)

    beginn_d = _parse_d(vertrag.get("beginn"))
    ende_d = _parse_d(vertrag.get("ende"))
    k_monate = int(vertrag.get("kuendigungsfristMonate") or 0)
    auto_verl = bool(vertrag.get("autoVerlaengerung"))
    nach_2022 = bool(zd.get("vertragNachMaerz2022")) or (beginn_d is not None and beginn_d >= date(2022, 3, 1))
    typ_id = str(vertrag.get("typId") or "")

    # § 309 Nr. 9 BGB (Gesetz für faire Verbraucherverträge ab 01.03.2022): nach Ablauf Erstlaufzeit 1 Monat Frist
    p309_aktiv = False
    stichtag_d: date | None = None
    vertragsende_moeglich: date | None = None
    if typ_id in ("Strom / Gas / Energie", "Internet / Mobilfunk", "Abonnement / Mitgliedschaft", "KFZ / Mobilitätsvertrag"):
        if nach_2022 and ende_d and heute >= ende_d:
            p309_aktiv = True
            vertragsende_moeglich = add_months(heute, 1)
            stichtag_d = heute
        elif ende_d and ende_d > heute:
            vertragsende_moeglich = ende_d
            stichtag_d = add_months(ende_d, -max(1, k_monate or 1))
        else:
            p309_aktiv = nach_2022
            vertragsende_moeglich = add_months(heute, max(1, k_monate or 1))
            stichtag_d = heute
    elif ende_d:
        vertragsende_moeglich = ende_d
        stichtag_d = add_months(ende_d, -k_monate) if k_monate > 0 else ende_d
    elif k_monate > 0:
        vertragsende_moeglich = add_months(heute, k_monate)
        stichtag_d = heute

    rest_monate = max(0.0, (vertragsende_moeglich - heute).days / 30.44) if vertragsende_moeglich and vertragsende_moeglich > heute else 0.0
    rest_kosten = round(rest_monate * kosten_monat, 2)

    vnr = vertrag.get("vertragsnummer") or vertrag.get("kundennummer") or vertrag.get("aktenNr") or "–"
    kuendigung_betreff = f"Ordentliche Kündigung des Vertrages {vnr} ({vertrag.get('titel') or typ_id})"
    kuendigung_text = (
        f"Sehr geehrte Damen und Herren,\n\n"
        f"hiermit kündige ich den oben genannten Vertrag (Vertrags-/Kundennummer: {vnr}) ordentlich und fristgerecht zum nächstmöglichen Zeitpunkt"
        f"{f' (voraussichtlich zum {_iso_de(vertragsende_moeglich.isoformat())})' if vertragsende_moeglich else ''}"
        f"{', hilfsweise gemäß § 309 Nr. 9 BGB / § 57 TKG mit einmonatiger Frist' if p309_aktiv else ''}.\n\n"
        f"Bitte bestätigen Sie mir den Eingang dieser Kündigung sowie das genaue Vertragsende schriftlich innerhalb von 14 Tagen. "
        f"Ein erteiltes SEPA-Lastschriftmandat widerrufe ich mit Ablauf des Vertrages nach Ausgleich der Schlussabrechnung.\n\n"
        f"Mit freundlichen Grüßen"
    )

    spezifisch: dict[str, Any] = {"typ": typ_id}

    # --- 1. MIETVERTRAG ---
    if typ_id == "Mietvertrag":
        km = parse_euro(zd.get("kaltmiete")) or 0.0
        nk = parse_euro(zd.get("nebenkosten")) or 0.0
        hk = parse_euro(zd.get("heizkosten")) or 0.0
        st = parse_euro(zd.get("stellplatzMiete")) or 0.0
        wm = parse_euro(zd.get("warmmiete")) or round(km + nk + hk + st, 2) or betrag
        qm = parse_euro(zd.get("wohnflaeche")) or 0.0
        msp = parse_euro(zd.get("mietspiegelQm"))
        vor3 = parse_euro(zd.get("vorherigeKaltmiete"))
        kaution = parse_euro(zd.get("kaution")) or 0.0
        letzte_erh = _parse_d(zd.get("letzteMieterhoehungAm"))
        sperrfrist_bis = add_months(letzte_erh, 15).isoformat() if letzte_erh else ""
        spezifisch = {
            "typ": "Mietvertrag",
            "kaltmiete": round(km, 2),
            "bruttokaltmiete": round(km + nk, 2),
            "heizkosten": round(hk, 2),
            "warmmieteBerechnet": round(km + nk + hk + st, 2),
            "warmmieteErfasst": round(wm, 2),
            "wohnflaeche": qm,
            "quadratmeterpreisKalt": round(km / qm, 2) if qm > 0 and km > 0 else None,
            "mietspiegelVergleich": round((km / qm) - msp, 2) if qm > 0 and km > 0 and msp else None,
            "kappungsgrenze15Max": round(vor3 * 1.15, 2) if vor3 else None,
            "kappungsgrenze20Max": round(vor3 * 1.20, 2) if vor3 else None,
            "sperrfrist558Bis": sperrfrist_bis,
            "kautionMax551": round(km * 3.0, 2) if km > 0 else None,
            "kautionUeberhoeht": bool(km > 0 and kaution > km * 3.0 + 0.01),
            "verknuepfteZaehler": len(zaehler_rows or []),
            "verknuepfteNebenkosten": len(nk_rows or []),
        }

    # --- 2. ENERGIEVERTRAG ---
    elif typ_id == "Strom / Gas / Energie":
        ap_ct = parse_euro(zd.get("arbeitspreis")) or 0.0
        gp = parse_euro(zd.get("grundpreis")) or 0.0
        abschl = parse_euro(zd.get("abschlag")) or kosten_monat
        mon_anz = int(parse_euro(zd.get("abschlagsfreieMonate")) or 12)
        jv_vertrag = parse_euro(zd.get("jahresverbrauch")) or 0.0
        bonus = parse_euro(zd.get("neukundenbonus")) or 0.0
        pg_bis = _parse_d(zd.get("preisgarantieBis"))
        z_stats = [zaehler_auswertung(z) for z in (zaehler_rows or [])]
        ist_jv = sum(s["jahreshochrechnung"] for s in z_stats if s["jahreshochrechnung"] > 0) or jv_vertrag
        ap_eur = ap_ct / 100.0 if ap_ct > 2.0 else ap_ct
        jahres_soll = round(max(0.0, ist_jv * ap_eur + gp * 12.0 - bonus), 2) if (ap_eur > 0 or gp > 0) else kosten_jahr
        jahres_abschl = round(abschl * mon_anz, 2)
        spezifisch = {
            "typ": "Energie",
            "sparte": zd.get("sparte") or "Strom",
            "kalkulierterVerbrauch": jv_vertrag,
            "hochgerechneterVerbrauch": round(ist_jv, 1),
            "arbeitspreisCt": ap_ct,
            "grundpreisMonat": gp,
            "erwarteteJahreskosten": jahres_soll,
            "gezahlteAbschlaegeJahr": jahres_abschl,
            "prognoseSaldo": round(jahres_abschl - jahres_soll, 2),
            "empfohlenerAbschlag": round(jahres_soll / max(1, mon_anz), 2),
            "preisgarantieBis": pg_bis.isoformat() if pg_bis else "",
            "preisgarantieTage": (pg_bis - heute).days if pg_bis else None,
            "verknuepfteZaehler": len(zaehler_rows or []),
        }

    # --- 3. ARBEITSVERTRAG / MINIJOB ---
    elif typ_id in ("Arbeitsvertrag", "Nebenjob / Minijob"):
        soll_b = parse_euro(zd.get("bruttoMonat")) or betrag
        urlaub_soll = (parse_euro(zd.get("urlaubstage")) or 0.0) + (parse_euro(zd.get("resturlaubVorjahr")) or 0.0)
        jahr_str = str(heute.year)
        l_ytd = [l for l in (lohn_rows or []) if str(l.get("monat") or "").startswith(jahr_str)] or list(lohn_rows or [])
        a_ytd = [a for a in (abw_rows or []) if str(a.get("von") or "").startswith(jahr_str)] or list(abw_rows or [])
        urlaub_ist = sum(float(a.get("tage") or 0) for a in a_ytd if str(a.get("art") or "") == "Urlaub" and str(a.get("status") or "") != "Abgelehnt")
        krank_tage = sum(float(a.get("tage") or 0) for a in a_ytd if "Krank" in str(a.get("art") or ""))
        ho_tage = sum(float(a.get("tage") or 0) for a in a_ytd if str(a.get("art") or "") == "Homeoffice")
        brutto_sum = round(sum(float(l.get("gesamtbrutto") or 0) for l in l_ytd), 2)
        netto_sum = round(sum(float(l.get("nettoverdienst") or 0) for l in l_ytd), 2)
        lst_sum = round(sum(float(l.get("lohnsteuer") or 0) for l in l_ytd), 2)
        minijob_warn = typ_id == "Nebenjob / Minijob" and (soll_b > 556.0 or brutto_sum > 6672.0)
        spezifisch = {
            "typ": "Arbeit",
            "sollBruttoMonat": round(soll_b, 2),
            "erfassteLohnmonate": len(l_ytd),
            "ytdBrutto": brutto_sum,
            "ytdNetto": netto_sum,
            "ytdLohnsteuer": lst_sum,
            "urlaubAnspruchGesamt": urlaub_soll,
            "urlaubGenommen": round(urlaub_ist, 1),
            "resturlaub": round(urlaub_soll - urlaub_ist, 1) if urlaub_soll > 0 else None,
            "krankheitstage": round(krank_tage, 1),
            "efzg6WochenWarnung": krank_tage >= 30,
            "homeofficeTage": int(ho_tage),
            "homeofficePauschaleSteuer": round(min(1260.0, ho_tage * 6.0), 2),
            "entfernungKm": parse_euro(zd.get("entfernungKm")) or 0.0,
            "minijobGrenzeWarnung": minijob_warn,
        }

    # --- 4. VERSICHERUNG ---
    elif typ_id == "Versicherung":
        sb = parse_euro(zd.get("selbstbeteiligung")) or 0.0
        budget = parse_euro(zd.get("jahresbudget")) or 0.0
        satz = parse_euro(zd.get("erstattungsSatzProzent")) or 100.0
        gefordert = sum(float(s.get("gefordert") or 0) for s in (schaeden_rows or []))
        ausgezahlt = sum(float(s.get("ausgezahlt") or 0) for s in (schaeden_rows or []))
        ges_erst = sum(
            (parse_euro((g.get("fachdaten") or {}).get("erstattetZusatz")) or 0.0)
            + (parse_euro((g.get("fachdaten") or {}).get("erstattetKasse")) or 0.0)
            for g in (gesundheit_rows or [])
        )
        leistungen_gesamt = round(ausgezahlt + ges_erst, 2)
        spezifisch = {
            "typ": "Versicherung",
            "versicherungszweig": zd.get("versicherungszweig") or "Sonstige",
            "deckungssumme": zd.get("deckungssumme") or "–",
            "selbstbeteiligung": sb,
            "erstattungsSatzProzent": satz,
            "jahrespraemie": kosten_jahr,
            "jahresbudget": budget,
            "jahresbudgetVerbleibend": round(max(0.0, budget - leistungen_gesamt), 2) if budget > 0 else None,
            "gemeldeteSchaeden": len(schaeden_rows or []),
            "geforderteSumme": round(gefordert, 2),
            "erhalteneLeistungen": leistungen_gesamt,
            "bilanzLeistungMinusPraemie": round(leistungen_gesamt - kosten_jahr, 2),
            "hauptfaelligkeit": zd.get("hauptfaelligkeit") or "",
            "schadenshotline": zd.get("schadenshotline") or "",
        }

    # --- 5. BANK / KREDIT / RATENZAHLUNG ---
    elif typ_id in ("Bank / Kredit / Depot", "Ratenzahlung / Vereinbarung"):
        rest = parse_euro(zd.get("restschuld") or zd.get("restbetrag")) or sum(float(k.get("restschuld") or 0) for k in (kredit_rows or []))
        zins = parse_euro(zd.get("zinssatz")) or (float(kredit_rows[0].get("zinssatz") or 0) if kredit_rows else 0.0)
        rate = parse_euro(zd.get("rateMonat")) or kosten_monat or (float(kredit_rows[0].get("monatsrate") or 0) if kredit_rows else 0.0)
        rest_mon = math.ceil(rest / rate) if rate > 0 and rest > 0 else 0
        sonder489 = bool(beginn_d and (heute - beginn_d).days >= 365 * 10)
        spezifisch = {
            "typ": "Finanzen",
            "produktart": zd.get("produktart") or typ_id,
            "restschuld": round(rest, 2),
            "zinssatz": zins,
            "monatsrate": round(rate, 2),
            "geschaetzteRestmonate": rest_mon,
            "sonderkuendigungsrecht489BGB": sonder489,
            "verknuepfteKredite": len(kredit_rows or []),
        }

    # --- 6. KAUF- / GARANTIEVERTRAG ---
    elif typ_id == "Kauf- / Garantievertrag":
        kd = _parse_d(zd.get("kaufdatum")) or beginn_d
        gew_bis = _parse_d(zd.get("gewaehrleistungBis")) or (add_months(kd, 24) if kd else None)
        beweis_bis = add_months(kd, 12) if kd else None
        gar_bis = _parse_d(zd.get("garantieBis")) or ende_d
        spezifisch = {
            "typ": "Garantie",
            "kaufdatum": kd.isoformat() if kd else "",
            "gewaehrleistungBis": gew_bis.isoformat() if gew_bis else "",
            "beweislastumkehr477Bis": beweis_bis.isoformat() if beweis_bis else "",
            "garantieBis": gar_bis.isoformat() if gar_bis else "",
            "gewaehrleistungAktiv": bool(gew_bis and gew_bis >= heute),
        }

    historie = list((vertrag.get("zusatzdaten") or {}).get("_historie") or []) if isinstance((vertrag.get("zusatzdaten") or {}).get("_historie"), list) else []

    return {
        "vertragId": vertrag.get("id"),
        "typId": typ_id,
        "kostenMonat": kosten_monat,
        "kostenJahr": kosten_jahr,
        "kuendigungsStichtag": stichtag_d.isoformat() if stichtag_d else "",
        "tageBisKuendigungsStichtag": (stichtag_d - heute).days if stichtag_d else None,
        "naechstesVertragsende": vertragsende_moeglich.isoformat() if vertragsende_moeglich else "",
        "paragraph309Greift": p309_aktiv,
        "autoVerlaengerung": auto_verl,
        "restlaufzeitKosten": rest_kosten,
        "kuendigungBetreff": kuendigung_betreff,
        "kuendigungText": kuendigung_text,
        "verknuepfteRechnungen": len(rechnungen_rows or []),
        "rechnungenSumme": round(sum(float(r.get("betrag") or 0) for r in (rechnungen_rows or [])), 2),
        "spezifisch": spezifisch,
        "historie": historie,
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
# Fallakten / Leistungsakten nach Vorbild PROSOZ / COLIBRI / A2LL (SGB II/XII/WoGG)
# ---------------------------------------------------------------------------
def sgb2_freibetrag_rechner(
    brutto: float,
    netto: float,
    hat_minderjaehriges_kind: bool = False,
    nachgewiesene_aufwendungen: float = 0.0,
) -> dict[str, Any]:
    """Berechnet den Erwerbstätigenfreibetrag gemäß § 11b Abs. 2 & Abs. 3 SGB II (aktueller Bürgergeld-Rechtsstand: 20%/30%/10%)."""
    b = max(0.0, float(brutto or 0.0))
    n = max(0.0, float(netto or 0.0))
    if b <= 0:
        return {"brutto": 0.0, "netto": n, "grundfreibetrag": 0.0, "erwerbstaetigenFreibetrag": 0.0, "freibetragGesamt": 0.0, "anrechenbaresEinkommen": n}

    grund = min(b, 100.0)
    if b > 400.0 and float(nachgewiesene_aufwendungen or 0.0) > 100.0:
        grund = float(nachgewiesene_aufwendungen)

    # § 11b Abs. 3 SGB II Stufen:
    # 1) > 100 bis 520 €: 20 %
    st1 = max(0.0, min(b, 520.0) - 100.0) * 0.20
    # 2) > 520 bis 1.000 €: 30 %
    st2 = max(0.0, min(b, 1000.0) - 520.0) * 0.30
    # 3) > 1.000 bis 1.200 € (bzw. 1.500 € mit minderjährigem Kind): 10 %
    deckel = 1500.0 if hat_minderjaehriges_kind else 1200.0
    st3 = max(0.0, min(b, deckel) - 1000.0) * 0.10

    erw_fb = round(st1 + st2 + st3, 2)
    gesamt_fb = round(min(n, grund + erw_fb), 2)
    anrechenbar = round(max(0.0, n - gesamt_fb), 2)
    return {
        "brutto": round(b, 2),
        "netto": round(n, 2),
        "grundfreibetrag": round(grund, 2),
        "stufe1_20Prozent": round(st1, 2),
        "stufe2_30Prozent": round(st2, 2),
        "stufe3_10Prozent": round(st3, 2),
        "erwerbstaetigenFreibetrag": erw_fb,
        "freibetragGesamt": gesamt_fb,
        "anrechenbaresEinkommen": anrechenbar,
    }


def sgb2_mehrbedarf_rechner(
    regelbedarf: float = 563.0,
    *,
    schwanger: bool = False,
    alleinerziehend_prozent: float = 0.0,
    behinderung_teilhabe: bool = False,
    warmwasser_dezentral: bool = False,
    warmwasser_prozent: float = 2.3,
    kostenaufwaendige_ernaehrung: float = 0.0,
    unabweisbarer_mehrbedarf: float = 0.0,
) -> dict[str, Any]:
    """Berechnet Mehrbedarfe nach § 21 Abs. 2 bis Abs. 7 SGB II."""
    rb = float(regelbedarf or 563.0)
    pos: list[dict[str, Any]] = []
    if schwanger:
        pos.append({"paragraph": "§ 21 Abs. 2 SGB II", "bezeichnung": "Schwangerschaft ab 13. SSW (17 %)", "betrag": round(rb * 0.17, 2)})
    if alleinerziehend_prozent and alleinerziehend_prozent > 0:
        p = min(60.0, float(alleinerziehend_prozent))
        pos.append({"paragraph": "§ 21 Abs. 3 SGB II", "bezeichnung": f"Alleinerziehend ({p:g} %)", "betrag": round(rb * (p / 100.0), 2)})
    if behinderung_teilhabe:
        pos.append({"paragraph": "§ 21 Abs. 4 SGB II", "bezeichnung": "Teilhabe am Arbeitsleben / Behinderung (35 %)", "betrag": round(rb * 0.35, 2)})
    if kostenaufwaendige_ernaehrung and kostenaufwaendige_ernaehrung > 0:
        pos.append({"paragraph": "§ 21 Abs. 5 SGB II", "bezeichnung": "Kostenaufwändige Ernährung (MEB)", "betrag": round(float(kostenaufwaendige_ernaehrung), 2)})
    if unabweisbarer_mehrbedarf and unabweisbarer_mehrbedarf > 0:
        pos.append({"paragraph": "§ 21 Abs. 6 SGB II", "bezeichnung": "Unabweisbarer laufender Mehrbedarf", "betrag": round(float(unabweisbarer_mehrbedarf), 2)})
    if warmwasser_dezentral:
        wp = float(warmwasser_prozent or 2.3)
        pos.append({"paragraph": "§ 21 Abs. 7 SGB II", "bezeichnung": f"Dezentrale Warmwassererzeugung ({wp:g} %)", "betrag": round(rb * (wp / 100.0), 2)})
    summe = round(sum(x["betrag"] for x in pos), 2)
    return {"regelbedarf": rb, "positionen": pos, "summeMehrbedarfe": summe}


def fallakte_berechnungsbogen(
    akte: dict[str, Any],
    bg_mitglieder: list[dict[str, Any]],
    bescheide: list[dict[str, Any]],
    zahlungen: list[dict[str, Any]],
    mietvertrag: dict[str, Any] | None = None,
    today: date | None = None,
) -> dict[str, Any]:
    """Erstellt einen vollständigen PROSOZ / ALLEGRO-orientierten Berechnungs- & Prüfbogen für die Fallakte."""
    heute = today or date.today()
    fach = akte.get("fachdaten") or {}
    kdu_cfg = dict(fach.get("kdu") or {})
    if mietvertrag and not kdu_cfg.get("kaltmiete"):
        mzd = mietvertrag.get("zusatzdaten") or {}
        kdu_cfg.setdefault("kaltmiete", parse_euro(mzd.get("kaltmiete")) or 0.0)
        kdu_cfg.setdefault("nebenkosten", parse_euro(mzd.get("nebenkosten")) or 0.0)
        kdu_cfg.setdefault("heizkosten", parse_euro(mzd.get("heizkosten")) or 0.0)
        kdu_cfg.setdefault("wohnflaeche", parse_euro(mzd.get("wohnflaeche")) or 0.0)
        if "dezentral" in str(mzd.get("heizungsart") or "").lower():
            kdu_cfg.setdefault("warmwasserDezentral", True)

    kalt = parse_euro(kdu_cfg.get("kaltmiete")) or 0.0
    nk = parse_euro(kdu_cfg.get("nebenkosten")) or 0.0
    heiz = parse_euro(kdu_cfg.get("heizkosten")) or 0.0
    bruttokalt = round(kalt + nk, 2)
    kdu_tatsaechlich = round(bruttokalt + heiz, 2)
    angemessen_bk = parse_euro(kdu_cfg.get("angemessenBruttokalt"))
    anerkannt_kdu = parse_euro(kdu_cfg.get("anerkanntGesamt"))
    if anerkannt_kdu is None:
        anerkannt_kdu = kdu_tatsaechlich
    karenz_bis = str(kdu_cfg.get("karenzzeitBis") or "")
    in_karenz = bool(_parse_d(karenz_bis) and _parse_d(karenz_bis) >= heute)  # type: ignore[operator]
    kdu_luecke = round(max(0.0, kdu_tatsaechlich - anerkannt_kdu), 2)

    hat_kind = any("kind" in str(m.get("rolle") or "").lower() for m in bg_mitglieder)
    personen_zeilen: list[dict[str, Any]] = []
    sum_rb = 0.0
    sum_mb = 0.0
    sum_eink_anrechenbar = 0.0

    if bg_mitglieder:
        for m in bg_mitglieder:
            m_fach = m.get("fachdaten") or {}
            rbs_key = str(m_fach.get("rbs") or "")
            rb_val = parse_euro(m_fach.get("regelbedarfBetrag"))
            if rb_val is None:
                if rbs_key in REGELBEDARF_STUFEN:
                    rb_val = REGELBEDARF_STUFEN[rbs_key]
                else:
                    rolle_low = str(m.get("rolle") or "").lower()
                    rb_val = 506.0 if "partner" in rolle_low else (390.0 if "kind" in rolle_low else 563.0)
            mb_val = float(m.get("mehrbedarf") or 0.0)
            brutto = float(m.get("brutto") or 0.0)
            netto = float(m.get("netto") or 0.0)
            sonst = float(m.get("sonstEinkommen") or 0.0)
            kg = parse_euro(m.get("kindergeld")) or (255.0 if str(m.get("kindergeld") or "").strip().lower() in ("ja", "true", "1") else 0.0)
            fb = sgb2_freibetrag_rechner(brutto, netto, hat_minderjaehriges_kind=hat_kind, nachgewiesene_aufwendungen=parse_euro(m_fach.get("aufwendungen")) or 0.0)
            anr = round(fb["anrechenbaresEinkommen"] + sonst + kg, 2)
            sum_rb += rb_val
            sum_mb += mb_val
            sum_eink_anrechenbar += anr
            personen_zeilen.append({
                "id": m.get("id"),
                "name": m.get("titel") or m.get("rolle") or "BG-Mitglied",
                "rolle": m.get("rolle") or "Antragsteller/in",
                "rbs": rbs_key or ("RBS 1" if rb_val == 563 else f"{rb_val:.0f} €"),
                "regelbedarf": round(rb_val, 2),
                "mehrbedarf": round(mb_val, 2),
                "brutto": round(brutto, 2),
                "netto": round(netto, 2),
                "freibetrag": fb["freibetragGesamt"],
                "kindergeldSonst": round(sonst + kg, 2),
                "anrechenbaresEinkommen": anr,
                "individualBedarf": round(rb_val + mb_val, 2),
            })
    else:
        # Fallback für Einzelantragsteller, falls noch keine BG-Mitglieder-Zeile erfasst ist
        rb_default = 563.0 if str(akte.get("rechtsgebiet") or "SGB II") in ("SGB II", "SGB XII") else 0.0
        sum_rb = rb_default

    gesamtbedarf_soll = round(sum_rb + sum_mb + kdu_tatsaechlich, 2)
    anspruch_berechnet = round(max(0.0, gesamtbedarf_soll - sum_eink_anrechenbar), 2)

    akt_bescheid = bescheide[0] if bescheide else None
    bewilligt_ist = float(akt_bescheid.get("betragMonat") if akt_bescheid else (akte.get("betragMonat") or 0.0))
    differenz_monat = round(anspruch_berechnet - bewilligt_ist, 2)

    # WBA-Weiterbewilligungs-Warnung (45 Tage vor Ablauf BWZ)
    bwz_bis_d = _parse_d(akte.get("bwzBis")) or (_parse_d(akt_bescheid.get("bwzBis")) if akt_bescheid else None)
    tage_bis_bwz_ende = (bwz_bis_d - heute).days if bwz_bis_d else None
    wba_warnung = tage_bis_bwz_ende is not None and 0 <= tage_bis_bwz_ende <= 45

    # § 41a SGB II Schlussbescheid-Prüfung (1 Jahr nach Ende BWZ gilt vorläufige Leistung als abschließend festgesetzt!)
    vorlaeufige = [b for b in bescheide if b.get("vorlaeufig")]
    p41a_hinweise: list[str] = []
    for vb in vorlaeufige:
        vb_end = _parse_d(vb.get("bwzBis"))
        if vb_end:
            frist_41a = add_months(vb_end, 12)
            p41a_hinweise.append(
                f"Bescheid '{vb.get('titel')}' ist vorläufig (§ 41a SGB II) – 1-Jahres-Frist für Schlussfestsetzung endet am {_iso_de(frist_41a.isoformat())}."
            )

    # §§ 42a, 43 SGB II Darlehens- & Erstattungs-Aufrechnungsprüfung
    aufrechnungen = list(fach.get("aufrechnungen") or [])
    sum_aufr = sum(parse_euro(a.get("betragMonat")) or 0.0 for a in aufrechnungen if isinstance(a, dict))
    max_aufr_10 = round((sum_rb or 563.0) * 0.10, 2)
    max_aufr_5 = round((sum_rb or 563.0) * 0.05, 2)
    aufrechnung_warnung = ""
    if sum_aufr > max_aufr_10 + 0.05 and sum_rb > 0:
        aufrechnung_warnung = f"Laufende Aufrechnungen ({sum_aufr:.2f} €/Monat) überschreiten die reguläre 10-%-Grenze nach § 43 Abs. 2 SGB II ({max_aufr_10:.2f} €; bei Kautionsdarlehen § 42a SGB II nur 5 % = {max_aufr_5:.2f} €)!"

    # Soll/Ist-Monatsmatrix über BWZ
    bwz_von_d = _parse_d(akte.get("bwzVon")) or (_parse_d(akt_bescheid.get("bwzVon")) if akt_bescheid else None)
    monatsmatrix: list[dict[str, Any]] = []
    if bwz_von_d and bwz_bis_d and bwz_bis_d >= bwz_von_d:
        mb_bescheid = (akt_bescheid or {}).get("monatsbetraege") or {}
        cur = date(bwz_von_d.year, bwz_von_d.month, 1)
        end_m = date(bwz_bis_d.year, bwz_bis_d.month, 1)
        idx = 0
        while cur <= end_m and idx < 24:
            ym = f"{cur.year:04d}-{cur.month:02d}"
            bescheid_val = float(mb_bescheid.get(ym, bewilligt_ist))
            ausz_val = sum(
                float(z.get("betrag") or 0) for z in zahlungen
                if z.get("art") in ("Auszahlung", "Nachzahlung") and str(z.get("bezahltAm") or z.get("faelligAm") or "").startswith(ym)
            )
            monatsmatrix.append({
                "monat": ym,
                "anspruchSoll": anspruch_berechnet,
                "bescheidIst": round(bescheid_val, 2),
                "ausgezahlt": round(ausz_val, 2),
                "differenzSollBescheid": round(anspruch_berechnet - bescheid_val, 2),
            })
            cur = add_months(cur, 1)
            idx += 1

    pruefhinweise: list[str] = []
    if kdu_luecke > 0.5:
        if in_karenz:
            pruefhinweise.append(f"KdU-Kürzung trotz laufender 12-Monats-Karenzzeit (§ 22 Abs. 1 S. 2 SGB II bis {_iso_de(karenz_bis)}): {kdu_luecke:.2f} €/Monat fehlen!")
        else:
            pruefhinweise.append(f"KdU-Lücke erkannt: Tatsächliche Unterkunftskosten liegen {kdu_luecke:.2f} €/Monat über den anerkannten KdU (Kostensenkungsaufforderung & schlüssiges Konzept prüfen!).")
    if kdu_cfg.get("warmwasserDezentral") and sum_mb == 0:
        pruefhinweise.append("Dezentrale Warmwassererzeugung (Durchlauferhitzer/Boiler) erkannt, aber 0,00 € Mehrbedarf erfasst – Anspruch nach § 21 Abs. 7 SGB II (ca. 12,95 €/Monat bei RBS 1) prüfen!")
    if differenz_monat > 1.0 and bewilligt_ist > 0:
        pruefhinweise.append(f"Berechneter Anspruch ({anspruch_berechnet:.2f} €) liegt um {differenz_monat:.2f} €/Monat über dem Bescheidbetrag ({bewilligt_ist:.2f} €) – Widerspruch (§ 84 SGG) bzw. Überprüfungsantrag (§ 44 SGB X) prüfen!")
    if wba_warnung:
        pruefhinweise.append(f"Weiterbewilligungsantrag (WBA) zeitnah stellen: Aktueller BWZ endet in {tage_bis_bwz_ende} Tagen ({_iso_de(bwz_bis_d.isoformat() if bwz_bis_d else '')}).")
    if aufrechnung_warnung:
        pruefhinweise.append(aufrechnung_warnung)
    pruefhinweise.extend(p41a_hinweise)

    return {
        "akteId": akte.get("id"),
        "rechtsgebiet": akte.get("rechtsgebiet") or "SGB II",
        "personenZeilen": personen_zeilen,
        "summeRegelbedarf": round(sum_rb, 2),
        "summeMehrbedarfe": round(sum_mb, 2),
        "kdu": {
            "kaltmiete": round(kalt, 2),
            "nebenkosten": round(nk, 2),
            "bruttokaltmiete": bruttokalt,
            "heizkosten": round(heiz, 2),
            "tatsaechlichGesamt": kdu_tatsaechlich,
            "anerkanntGesamt": round(anerkannt_kdu, 2),
            "angemessenBruttokalt": angemessen_bk,
            "kduLueckeMonat": kdu_luecke,
            "inKarenzzeit": in_karenz,
            "karenzzeitBis": karenz_bis,
            "warmwasserDezentral": bool(kdu_cfg.get("warmwasserDezentral")),
            "mietstufe": str(kdu_cfg.get("mietstufe") or ""),
        },
        "gesamtbedarfSoll": gesamtbedarf_soll,
        "anrechenbaresEinkommenGesamt": round(sum_eink_anrechenbar, 2),
        "anspruchBerechnetMonat": anspruch_berechnet,
        "bescheidBewilligtMonat": round(bewilligt_ist, 2),
        "differenzMonat": differenz_monat,
        "tageBisBwzEnde": tage_bis_bwz_ende,
        "wbaWarnung": wba_warnung,
        "maxAufrechnung10Prozent": max_aufr_10,
        "maxAufrechnung5Prozent": max_aufr_5,
        "laufendeAufrechnungenMonat": round(sum_aufr, 2),
        "monatsmatrix": monatsmatrix,
        "pruefhinweise": pruefhinweise,
    }


def untaetigkeit_mustertext(akte: dict[str, Any], art: str = "sachstand") -> tuple[str, str]:
    return sozialrecht_musterschreiben(art="klage_88" if art == "klage" else "sachstand_88", akte=akte)


def sozialrecht_musterschreiben(
    art: str,
    akte: dict[str, Any],
    bescheid: dict[str, Any] | None = None,
    zusatz: dict[str, Any] | None = None,
) -> tuple[str, str]:
    """Erzeugt 6 rechtssichere Musterschreiben für Leistungsbezieher (PROSOZ/COLIBRI/A2LL-Gegenprüfung)."""
    az = akte.get("aktenzeichen") or (akte.get("fachdaten") or {}).get("bgNummer") or akte.get("aktenNr") or "–"
    leistung = akte.get("leistungsart") or "Leistungen zur Sicherung des Lebensunterhalts"
    rg = akte.get("rechtsgebiet") or "SGB II"
    antrag_de = _iso_de(str(akte.get("antragAm") or ""))
    b_datum = _iso_de(str((bescheid or {}).get("bescheiddatum") or ""))
    b_titel = str((bescheid or {}).get("titel") or f"Bescheid vom {b_datum}")
    extra = zusatz or {}

    if art == "widerspruch":
        betreff = f"Widerspruch gemäß § 84 SGG gegen {b_titel} sowie Antrag auf Akteneinsicht (§ 25 SGB X) – Az.: {az}"
        text = (
            f"Sehr geehrte Damen und Herren,\n\n"
            f"gegen Ihren {b_titel} (Aktenzeichen / BG-Nr.: {az}) lege ich hiermit form- und fristgerecht\n\n"
            f"    W I D E R S P R U C H\n\n"
            f"ein.\n\n"
            f"Begründung:\n"
            f"{extra.get('begruendung') or 'Nach erster Prüfung weist die Bedarfs-, KdU- bzw. Einkommensberechnung rechtliche und rechnerische Unstimmigkeiten auf. Die ausführliche Einzelbegründung folgt nach Einsicht in den vollständigen Berechnungsbogen.'}\n\n"
            f"Zur sachgerechten Begründung beantrage ich zugleich gemäß § 25 SGB X die Übersendung des vollständigen Berechnungsbogens sowie der entscheidungserheblichen Aktenbestandteile in Kopie.\n\n"
            f"Bitte bestätigen Sie mir den fristgerechten Eingang dieses Widerspruchs schriftlich.\n\n"
            f"Mit freundlichen Grüßen"
        )
        return betreff, text

    if art == "ueberpruefung_44":
        betreff = f"Überprüfungsantrag gemäß § 44 SGB X (i.V.m. § 40 Abs. 1 {rg}) – Az.: {az}"
        text = (
            f"Sehr geehrte Damen und Herren,\n\n"
            f"hiermit beantrage ich gemäß § 44 Abs. 1 SGB X die Überprüfung des {b_titel} (Aktenzeichen / BG-Nr.: {az}) sowie sämtlicher Änderungs- und Folgebescheide für den betroffenen Bewilligungszeitraum.\n\n"
            f"Bei Erlass des Verwaltungsaktes wurde das Recht unrichtig angewandt bzw. von einem unvollständigen Sachverhalt ausgegangen:\n"
            f"{extra.get('begruendung') or '- Unzutreffende Berücksichtigung der tatsächlichen Unterkunfts-/Heizkosten (§ 22 SGB II) bzw. nicht ausgeschöpfte Freibeträge (§ 11b / § 21 SGB II).'}\n\n"
            f"Ich beantrage die Rücknahme des rechtswidrigen Bescheides, die Neuberechnung sowie die Nachzahlung der zu wenig erbrachten Leistungen zuzüglich Verzinsung gemäß § 44 SGB I.\n\n"
            f"Mit freundlichen Grüßen"
        )
        return betreff, text

    if art == "eilantrag_86b":
        betreff = f"Antrag auf einstweiligen Rechtsschutz gemäß § 86b Abs. 2 SGG – {leistung} (Az.: {az})"
        text = (
            f"An das zuständige Sozialgericht\n\n"
            f"In dem Rechtsstreit gegen {akte.get('behoerde') or 'den Leistungsträger'} (Az.: {az})\n\n"
            f"beantrage ich im Wege der einstweiligen Anordnung gemäß § 86b Abs. 2 SGG, den Antragsgegner vorläufig zu verpflichten, mir ab sofort die gesetzlichen Leistungen nach {rg} in ungekürzter Höhe auszuzahlen.\n\n"
            f"Anordnungsanspruch und Anordnungsgrund (akute Existenzgefährdung / Unterdeckung des menschenwürdigen Existenzminimums) liegen vor, da laufende Kosten für Unterkunft und Lebensunterhalt derzeit nicht gedeckt sind.\n\n"
            f"Mit freundlichen Grüßen"
        )
        return betreff, text

    if art == "kdu_nebenkosten":
        betreff = f"Antrag auf Übernahme der Betriebskosten-/Heizkostennachzahlung gemäß § 22 Abs. 1 SGB II – Az.: {az}"
        betrag_str = f"{parse_euro(extra.get('betrag')):.2f} €" if parse_euro(extra.get("betrag")) else "lt. beigefügter Abrechnung"
        text = (
            f"Sehr geehrte Damen und Herren,\n\n"
            f"hiermit beantrage ich die Übernahme der fälligen Nachforderung aus der beigefügten Betriebskosten-/Heizkostenabrechnung in Höhe von {betrag_str} als tatsächlichen Bedarf für Unterkunft und Heizung im Monat der Fälligkeit gemäß § 22 Abs. 1 Satz 1 SGB II (Aktenzeichen / BG-Nr.: {az}).\n\n"
            f"Die Abrechnung sowie der Nachweis der Fälligkeit liegen als Anlage bei. Ich bitte um zeitnahe Bescheidung und Anweisung vor Eintritt des Zahlungsziels.\n\n"
            f"Mit freundlichen Grüßen"
        )
        return betreff, text

    if art == "vaem_anhoerung":
        betreff = f"Veränderungsmitteilung (§ 60 SGB I) / Stellungnahme gemäß § 24 SGB X – Az.: {az}"
        text = (
            f"Sehr geehrte Damen und Herren,\n\n"
            f"unter Bezugnahme auf mein Aktenzeichen {az} teile ich fristgerecht folgenden leistungserheblichen Sachverhalt mit bzw. nehme wie folgt Stellung:\n\n"
            f"{extra.get('begruendung') or '[Sachverhalt / Nachweise hier ergänzen]'}\n\n"
            f"Die entsprechenden Belege sind diesem Schreiben als Anlage beigefügt. Ich bitte um Eingangsbestätigung und Berücksichtigung bei der Leistungsberechnung.\n\n"
            f"Mit freundlichen Grüßen"
        )
        return betreff, text

    if art == "klage_88":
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
        return betreff, text

    # Default: sachstand_88
    betreff = f"Sachstandsanfrage mit Fristsetzung (§ 88 SGG) – {leistung} (Az.: {az})"
    text = (
        f"Sehr geehrte Damen und Herren,\n\n"
        f"bezugnehmend auf meinen Antrag auf {leistung} vom {antrag_de} (Aktenzeichen: {az}) bitte ich höflich um Mitteilung des aktuellen Bearbeitungsstandes.\n\n"
        f"Sofern mir bis zum Ablauf von 14 Tagen ab Zugang dieses Schreibens kein Bescheid bzw. keine nachvollziehbare Begründung der Verzögerung vorliegt, "
        f"behalte ich mir die Erhebung einer Untätigkeitsklage gemäß § 88 SGG ausdrücklich vor.\n\n"
        f"Mit freundlichen Grüßen"
    )
    return betreff, text


# ---------------------------------------------------------------------------
# Steuerakten nach AO / EStG (Anlagen, § 33 Abs. 3 Zumutbarkeit, § 35a, AO-Briefe)
# ---------------------------------------------------------------------------
EST_ANLAGEN_KATALOG: list[str] = [
    "Anlage N – Einnahmen (Brutto / LSt)",
    "Anlage N – Werbungskosten",
    "Anlage Vorsorgeaufwand",
    "Anlage Sonderausgaben",
    "Anlage Außergewöhnliche Belastungen (§ 33 EStG)",
    "Anlage Haushaltsnahe Aufwendungen (§ 35a EStG)",
    "Anlage Kind",
    "Anlage V (Vermietung & Verpachtung)",
    "Anlage KAP (Kapitalerträge)",
    "Progressionsvorbehalt (§ 32b EStG)",
]


def pendler_homeoffice_rechner(
    arbeitstage: int,
    entfernung_km: float,
    homeoffice_tage: int,
) -> dict[str, float]:
    """Berechnet Entfernungspauschale (0,30 € km 1–20, 0,38 € ab km 21) + Homeoffice-Pauschale (6 €/Tag, max. 1.260 €)."""
    tage = max(0, int(arbeitstage or 0))
    km = max(0.0, float(entfernung_km or 0.0))
    km_bis20 = min(km, 20.0)
    km_ab21 = max(0.0, km - 20.0)
    pendler = round(tage * (km_bis20 * 0.30 + km_ab21 * 0.38), 2)
    ho_t = max(0, int(homeoffice_tage or 0))
    ho = round(min(1260.0, ho_t * 6.0), 2)
    return {
        "arbeitstage": float(tage),
        "entfernungKm": km,
        "entfernungspauschale": pendler,
        "homeofficeTage": float(ho_t),
        "homeofficePauschale": ho,
        "summeWerbungskosten": round(pendler + ho, 2),
    }


def zumutbare_belastung_33_estg(
    gesamtbetrag_einkuenfte: float,
    zusammenveranlagung: bool = False,
    kinder_anzahl: int = 0,
) -> float:
    """Stufenberechnung der zumutbaren Belastung nach § 33 Abs. 3 EStG (BFH-Stufenmethode!)."""
    gde = max(0.0, float(gesamtbetrag_einkuenfte or 0.0))
    if gde <= 0:
        return 0.0
    k = max(0, int(kinder_anzahl or 0))
    if k == 0:
        s1, s2, s3 = (0.04, 0.05, 0.06) if zusammenveranlagung else (0.05, 0.06, 0.07)
    elif k <= 2:
        s1, s2, s3 = (0.02, 0.03, 0.04)
    else:
        s1, s2, s3 = (0.01, 0.01, 0.02)

    t1 = min(gde, 15340.0) * s1
    t2 = max(0.0, min(gde, 51130.0) - 15340.0) * s2
    t3 = max(0.0, gde - 51130.0) * s3
    return round(t1 + t2 + t3, 2)


def est_auswertung(akte: dict[str, Any], vorgaenge: list[dict[str, Any]], today: date | None = None) -> dict[str, Any]:
    """Aggregiert alle Steuer-Vorgänge eines VZ nach ESt-Anlagen, prüft Pauschbeträge, § 33 & § 35a sowie Bescheid-Fristen."""
    heute = today or date.today()
    fach = akte.get("fachdaten") or {}
    zusammen = str(fach.get("veranlagungsart") or "Einzelveranlagung").startswith("Zusammen")
    kinder = int(parse_euro(fach.get("kinderAnzahl")) or 0)

    anlagen_summen: dict[str, float] = {k: 0.0 for k in EST_ANLAGEN_KATALOG}
    belege_cnt = 0
    slips_cnt = 0
    steps_open = 0
    lst_einbehalten = 0.0
    brutto_lohn = 0.0

    for v in vorgaenge:
        typ = str(v.get("typ") or "")
        bereich = str(v.get("bereich") or "")
        betrag = float(v.get("betrag") or 0.0)
        det = v.get("details") if isinstance(v.get("details"), dict) else {}
        if "TaxSlip" in typ or "ELSTER" in typ:
            slips_cnt += 1
        elif "TaxStep" in typ or "Verfahrensschritt" in typ:
            if str(v.get("status") or "") not in ("Erledigt", "Geprüft", "Übernommen"):
                steps_open += 1
            continue
        else:
            belege_cnt += 1

        b_low = bereich.lower()
        if "einnahmen" in b_low or "brutto" in b_low:
            anlagen_summen["Anlage N – Einnahmen (Brutto / LSt)"] += betrag
            brutto_lohn += betrag
            lst_einbehalten += parse_euro(det.get("lohnsteuer")) or 0.0
        elif "anlage n" in b_low or "werbungskosten" in b_low or "homeoffice" in b_low or "pendler" in b_low:
            anlagen_summen["Anlage N – Werbungskosten"] += betrag
        elif "vorsorge" in b_low:
            anlagen_summen["Anlage Vorsorgeaufwand"] += betrag
        elif "sonderausgaben" in b_low or "spende" in b_low or "kirchensteuer" in b_low or "betreuung" in b_low:
            anlagen_summen["Anlage Sonderausgaben"] += betrag
        elif "33" in b_low or "belastung" in b_low or "krankheit" in b_low or "gesundheit" in b_low:
            anlagen_summen["Anlage Außergewöhnliche Belastungen (§ 33 EStG)"] += betrag
        elif "35a" in b_low or "haushaltsnah" in b_low or "handwerker" in b_low:
            anlagen_summen["Anlage Haushaltsnahe Aufwendungen (§ 35a EStG)"] += betrag
        elif "kind" in b_low:
            anlagen_summen["Anlage Kind"] += betrag
        elif "anlage v" in b_low or "vermietung" in b_low:
            anlagen_summen["Anlage V (Vermietung & Verpachtung)"] += betrag
        elif "kap" in b_low or "kapital" in b_low:
            anlagen_summen["Anlage KAP (Kapitalerträge)"] += betrag
        elif "32b" in b_low or "progression" in b_low or "lohnersatz" in b_low:
            anlagen_summen["Progressionsvorbehalt (§ 32b EStG)"] += betrag
        else:
            anlagen_summen["Anlage N – Werbungskosten"] += betrag

    wk_erfasst = round(anlagen_summen["Anlage N – Werbungskosten"], 2)
    an_pausch = 1230.0
    wk_ansatz = max(wk_erfasst, an_pausch) if (brutto_lohn > 0 or wk_erfasst > 0) else 0.0
    gde = max(0.0, round(brutto_lohn - wk_ansatz, 2))

    agb_brutto = round(anlagen_summen["Anlage Außergewöhnliche Belastungen (§ 33 EStG)"], 2)
    zumutbar = zumutbare_belastung_33_estg(gde or (parse_euro(fach.get("geschaetztesBrutto")) or 0.0), zusammen, kinder)
    agb_abzugsfaehig = round(max(0.0, agb_brutto - zumutbar), 2)

    p35a_aufwand = round(anlagen_summen["Anlage Haushaltsnahe Aufwendungen (§ 35a EStG)"], 2)
    p35a_steuererm = round(min(4000.0, p35a_aufwand * 0.20), 2)

    # Einspruchsfrist nach § 355 AO i.V.m. § 122 Abs. 2 AO (+4 Tage Bekanntgabefiktion)
    bescheid_d = _parse_d(akte.get("bescheidAm"))
    einspruchsfrist = ""
    tage_bis_einspruch = None
    if bescheid_d:
        fr = frist_berechnen(bescheid_d, rechtsgebiet="AO", bekanntgabe_fiktion=True, monate=1, fiktion_tage=4)
        einspruchsfrist = fr["fristEnde"]
        fe_d = _parse_d(einspruchsfrist)
        if fe_d:
            tage_bis_einspruch = (fe_d - heute).days

    # Erklärungs- vs. Bescheid-Abweichung
    erwartet_erstattung = parse_euro(fach.get("erwartetesErgebnis"))
    ist_ergebnis = akte.get("ergebnisBetrag")
    bescheid_diff = None
    if erwartet_erstattung is not None and ist_ergebnis is not None:
        bescheid_diff = round(float(ist_ergebnis) - float(erwartet_erstattung), 2)

    abweichungen_liste = list(fach.get("bescheidAbweichungen") or [])

    return {
        "vz": akte.get("vz"),
        "veranlagungsart": "Zusammenveranlagung (§ 26b EStG)" if zusammen else "Einzelveranlagung (§ 26a EStG)",
        "kinderAnzahl": kinder,
        "belegeAnzahl": belege_cnt,
        "elsterBelegeAnzahl": slips_cnt,
        "offenePruefschritte": steps_open,
        "anlagenSummen": {k: round(v, 2) for k, v in anlagen_summen.items()},
        "bruttoArbeitslohn": round(brutto_lohn, 2),
        "einbehalteneLohnsteuer": round(lst_einbehalten, 2),
        "werbungskostenErfasst": wk_erfasst,
        "arbeitnehmerPauschbetrag": an_pausch,
        "werbungskostenAnsatz": round(wk_ansatz, 2),
        "werbungskostenUeberPauschbetrag": wk_erfasst > an_pausch,
        "agbErfasst": agb_brutto,
        "zumutbareBelastung": zumutbar,
        "agbAbzugsfaehig": agb_abzugsfaehig,
        "paragraph35aAufwand": p35a_aufwand,
        "paragraph35aSteuerermaessigung": p35a_steuererm,
        "einspruchsfristAm": einspruchsfrist,
        "tageBisEinspruchsfrist": tage_bis_einspruch,
        "vorbehaltNachpruefung164": bool(fach.get("vorbehalt164")),
        "vorlaeufig165": bool(fach.get("vorlaeufig165")),
        "erwartetesErgebnis": erwartet_erstattung,
        "festgesetztesErgebnis": ist_ergebnis,
        "bescheidDifferenz": bescheid_diff,
        "bescheidAbweichungen": abweichungen_liste,
    }


def ao_musterschreiben(art: str, akte: dict[str, Any], abweichungen_text: str = "") -> tuple[str, str]:
    """Erzeugt AO-Musterschreiben für das Finanzamt (§ 109, § 172, § 355, § 361 AO, § 37 EStG)."""
    vz = akte.get("vz") or "–"
    stnr = akte.get("steuernummer") or akte.get("aktenNr") or "–"
    steuerart = akte.get("steuerart") or "Einkommensteuer"
    b_am = _iso_de(str(akte.get("bescheidAm") or ""))

    if art == "fristverlaengerung_109":
        betreff = f"Antrag auf Fristverlängerung gemäß § 109 AO – {steuerart} {vz} (St.-Nr.: {stnr})"
        text = (
            f"Sehr geehrte Damen und Herren,\n\n"
            f"für die Abgabe der {steuerart}erklärung für den Veranlagungszeitraum {vz} (Steuernummer: {stnr}) beantrage ich gemäß § 109 Abs. 1 AO höflich eine Fristverlängerung um zwei Monate.\n\n"
            f"Begründung: Einzelne steuerrelevante Jahresbescheinigungen / Nebenkostenabrechnungen Dritter liegen mir trotz Anforderung noch nicht vollständig vor.\n\n"
            f"Sofern ich keine gegenteilige Nachricht erhalte, gehe ich von der stillschweigenden Gewährung der Fristverlängerung aus.\n\n"
            f"Mit freundlichen Grüßen"
        )
        return betreff, text

    if art == "schlichte_aenderung_172":
        betreff = f"Antrag auf schlichte Änderung gemäß § 172 Abs. 1 Satz 1 Nr. 2a AO – {steuerart}bescheid {vz} vom {b_am} (St.-Nr.: {stnr})"
        text = (
            f"Sehr geehrte Damen und Herren,\n\n"
            f"hiermit beantrage ich innerhalb der Rechtsbehelfsfrist gemäß § 172 Abs. 1 Satz 1 Nr. 2a AO die punktuelle Änderung des {steuerart}bescheides {vz} vom {b_am} (Steuernummer: {stnr}) in folgenden Punkten:\n\n"
            f"{abweichungen_text or '- Berücksichtigung nachgereichter Werbungskosten / Sonderausgaben / Steuerermäßigungen nach § 35a EStG.'}\n\n"
            f"Die zugehörigen Nachweise liegen diesem Schreiben bei. Einer Vollprüfung im Einspruchsverfahren bedarf es bei antragsgemäßer Änderung nicht.\n\n"
            f"Mit freundlichen Grüßen"
        )
        return betreff, text

    if art == "adv_361":
        betreff = f"Einspruch (§ 355 AO) verbunden mit Antrag auf Aussetzung der Vollziehung gemäß § 361 AO – {steuerart} {vz} (St.-Nr.: {stnr})"
        text = (
            f"Sehr geehrte Damen und Herren,\n\n"
            f"gegen den {steuerart}bescheid {vz} vom {b_am} (Steuernummer: {stnr}) lege ich fristgemäß Einspruch ein und beantrage zugleich gemäß § 361 Abs. 2 AO die Aussetzung der Vollziehung hinsichtlich des streitbefangenen Nachzahlungsbetrages.\n\n"
            f"Begründung der ernstlichen Zweifel an der Rechtmäßigkeit:\n"
            f"{abweichungen_text or '- Abweichung von den erklärten Besteuerungsgrundlagen.'}\n\n"
            f"Bitte bestätigen Sie die Aussetzung der Vollziehung vor dem Fälligkeitstermin schriftlich.\n\n"
            f"Mit freundlichen Grüßen"
        )
        return betreff, text

    if art == "vorauszahlung_37":
        betreff = f"Antrag auf Herabsetzung / Anpassung der Einkommensteuer-Vorauszahlungen gemäß § 37 Abs. 3 EStG (St.-Nr.: {stnr})"
        text = (
            f"Sehr geehrte Damen und Herren,\n\n"
            f"aufgrund geänderter Einkommens- bzw. Abzugsverhältnisse beantrage ich gemäß § 37 Abs. 3 Satz 3 EStG die Anpassung der laufenden Einkommensteuer-Vorauszahlungen unter der Steuernummer {stnr}.\n\n"
            f"Erläuterung & aktuelle Einkommensprognose:\n"
            f"{abweichungen_text or '[Aktuelle Einkommensänderung hier eintragen]'}\n\n"
            f"Mit freundlichen Grüßen"
        )
        return betreff, text

    # Default: einspruch_355
    betreff = f"Einspruch gemäß § 355 AO gegen den {steuerart}bescheid {vz} vom {b_am} (St.-Nr.: {stnr})"
    text = (
        f"Sehr geehrte Damen und Herren,\n\n"
        f"gegen den {steuerart}bescheid für {vz} vom {b_am} (Steuernummer: {stnr}) lege ich hiermit form- und fristgerecht\n\n"
        f"    E I N S P R U C H\n\n"
        f"ein.\n\n"
        f"Begründung:\n"
        f"{abweichungen_text or 'Im Bescheid wurden erklärte Aufwendungen nicht bzw. nicht in voller Höhe berücksichtigt.'}\n\n"
        f"Ich bitte um Überprüfung und Erlass eines entsprechend geänderten Bescheides.\n\n"
        f"Mit freundlichen Grüßen"
    )
    return betreff, text

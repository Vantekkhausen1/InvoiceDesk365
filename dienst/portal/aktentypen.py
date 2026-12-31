"""Kategoriebasierte Aktentypen, Zusatzfelder und verlustfreie Speicherung für Archiv-/Vertragsakten."""
from __future__ import annotations

import json
import re
from typing import Any

MARKER = "[AKTEN-DATEN]: "
READABLE_HEADER = "--- Zusatzdaten ---"


def _f(key: str, label: str, ftype: str = "text", *, placeholder: str = "",
       options: list[str] | None = None, required: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {"key": key, "label": label, "type": ftype}
    if placeholder:
        out["placeholder"] = placeholder
    if options:
        out["options"] = options
    if required:
        out["required"] = True
    return out


# Jede Archiv-Kategorie hat passende Aktentypen (Vertrag ODER Sachakte) + allgemeinen Typ.
AKTEN_TYPEN: list[dict[str, Any]] = [
    # ---- Steuer
    {
        "id": "Steuerakte (VZ)",
        "label": "Steuerakte (Veranlagungszeitraum)",
        "kategorie": "Steuer",
        "isVertrag": False,
        "requiresVz": True,
        "partnerLabel": "Finanzamt",
        "nummerLabel": "Steuernummer",
        "unterordner": ["01_Erklaerung", "02_Bescheide", "03_Belege", "04_Einspruch_Schriftverkehr"],
        "statusOptions": ["In Vorbereitung", "Abgegeben", "Bescheid erhalten", "Einspruch offen", "Abgeschlossen"],
        "extraFields": [
            _f("vz", "Veranlagungszeitraum (VZ)", "text", placeholder="z. B. 2025", required=True),
            _f("steuerart", "Steuerart", "select", options=["Einkommensteuer", "Lohnsteuer", "Umsatzsteuer", "Gewerbesteuer", "Feststellung", "Sonstige"]),
            _f("steuerId", "Steuer-ID", "text", placeholder="11-stellig"),
            _f("abgabefrist", "Abgabefrist", "date"),
            _f("abgegebenAm", "Abgegeben am", "date"),
            _f("bescheiddatum", "Bescheiddatum", "date"),
            _f("steuerErgebnis", "Ergebnis", "select", options=["Offen", "Erstattung", "Nachzahlung", "Nullfestsetzung"]),
            _f("steuerBetrag", "Erstattung / Nachzahlung (€)", "number", placeholder="z. B. 420,50"),
            _f("einspruchsfrist", "Einspruchsfrist", "date"),
        ],
    },
    {
        "id": "Grundsteuer / Objekt",
        "label": "Grundsteuer- / Objektakte",
        "kategorie": "Steuer",
        "isVertrag": False,
        "requiresVz": False,
        "partnerLabel": "Finanzamt / Gemeinde",
        "nummerLabel": "Aktenzeichen / Einheitswertnr.",
        "unterordner": ["01_Erklaerung", "02_Bescheide", "03_Belege", "04_Schriftverkehr"],
        "statusOptions": ["Aktiv", "Einspruch offen", "Abgeschlossen"],
        "extraFields": [
            _f("objekt", "Grundstück / Objekt", "text"),
            _f("gemarkung", "Gemarkung / Flurstück", "text"),
            _f("hebesatz", "Hebesatz (%)", "text"),
            _f("jahresbetrag", "Grundsteuer / Jahr (€)", "number"),
            _f("bescheiddatum", "Bescheiddatum", "date"),
        ],
    },
    # ---- Wohnen
    {
        "id": "Mietvertrag",
        "label": "Mietvertrag",
        "kategorie": "Wohnen",
        "isVertrag": True,
        "requiresVz": False,
        "partnerLabel": "Vermieter / Hausverwaltung",
        "nummerLabel": "Mietvertrags- / Objektnummer",
        "unterordner": ["01_Vertrag", "02_Schriftverkehr", "03_Abrechnungen", "04_Kuendigung"],
        "statusOptions": ["Aktiv", "In Kündigung", "Gekündigt", "Ausgelaufen", "Entwurf"],
        "extraFields": [
            _f("objektAnschrift", "Mietobjekt (Anschrift / Etage)", "text"),
            _f("wohnflaeche", "Wohnfläche (m²)", "number", placeholder="z. B. 78"),
            _f("kaltmiete", "Kaltmiete (€)", "number"),
            _f("nebenkosten", "Nebenkosten-Vorauszahlung (€)", "number"),
            _f("heizkosten", "Heizkosten-Vorauszahlung (€)", "number"),
            _f("warmmiete", "Warmmiete gesamt (€)", "number"),
            _f("kaution", "Kaution (€)", "number"),
            _f("kautionHinterlegt", "Kaution angelegt / hinterlegt bei", "text"),
            _f("uebergabeprotokoll", "Übergabeprotokoll vorhanden", "checkbox"),
        ],
    },
    {
        "id": "Strom / Gas / Energie",
        "label": "Energievertrag (Strom / Gas / Wärme)",
        "kategorie": "Wohnen",
        "isVertrag": True,
        "requiresVz": False,
        "partnerLabel": "Energieversorger",
        "nummerLabel": "Vertrags- / Vertragskontonr.",
        "unterordner": ["01_Vertrag", "02_Schriftverkehr", "03_Abrechnungen", "04_Kuendigung"],
        "statusOptions": ["Aktiv", "In Kündigung", "Gekündigt", "Ausgelaufen", "Entwurf"],
        "extraFields": [
            _f("sparte", "Sparte", "select", options=["Strom", "Gas", "Fernwärme", "Wasser", "Sonstige"]),
            _f("zaehlernummer", "Zählernummer", "text"),
            _f("maloId", "Marktlokations-ID (MaLo)", "text"),
            _f("tarifname", "Tarifname", "text"),
            _f("arbeitspreis", "Arbeitspreis (ct/kWh)", "text"),
            _f("grundpreis", "Grundpreis (€/Monat)", "number"),
            _f("abschlag", "Monatl. Abschlag (€)", "number"),
            _f("jahresverbrauch", "Geschätzter Verbrauch (kWh/Jahr)", "number"),
            _f("preisgarantieBis", "Preisgarantie bis", "date"),
        ],
    },
    {
        "id": "Internet / Mobilfunk",
        "label": "Internet / Festnetz / Mobilfunk",
        "kategorie": "Wohnen",
        "isVertrag": True,
        "requiresVz": False,
        "partnerLabel": "Provider / Anbieter",
        "nummerLabel": "Vertrags- / Kundennummer",
        "unterordner": ["01_Vertrag", "02_Schriftverkehr", "03_Abrechnungen", "04_Kuendigung"],
        "statusOptions": ["Aktiv", "In Kündigung", "Gekündigt", "Ausgelaufen", "Pausiert", "Entwurf"],
        "extraFields": [
            _f("rufnummer", "Rufnummer / Anschluss", "text"),
            _f("tarifname", "Tarifname", "text"),
            _f("bandbreite", "Bandbreite / Datenvolumen", "text", placeholder="z. B. 100 Mbit/s / 30 GB"),
            _f("hardware", "Router / Gerät", "select", options=["Eigentum", "Miete", "Keins"]),
            _f("kennwortHinweis", "Hinweis Kundenkennwort", "text", placeholder="kein Klartext-Passwort!"),
        ],
    },
    {
        "id": "Immobilien- / Nebenkostenakte",
        "label": "Nebenkosten- / Wohnungsakte (ohne Vertrag)",
        "kategorie": "Wohnen",
        "isVertrag": False,
        "requiresVz": False,
        "partnerLabel": "Vermieter / Hausverwaltung",
        "nummerLabel": "Objekt- / Abrechnungsnr.",
        "unterordner": ["01_Abrechnungen", "02_Belege", "03_Schriftverkehr"],
        "statusOptions": ["Aktiv", "In Prüfung", "Abgeschlossen"],
        "extraFields": [
            _f("objektAnschrift", "Objekt / Wohnung", "text"),
            _f("abrechnungszeitraum", "Abrechnungszeitraum", "text", placeholder="z. B. 2025"),
            _f("widerspruchsfrist", "Prüffrist / Widerspruchsfrist", "date"),
        ],
    },
    # ---- Einkommen
    {
        "id": "Arbeitsvertrag",
        "label": "Arbeitsvertrag",
        "kategorie": "Einkommen",
        "isVertrag": True,
        "requiresVz": False,
        "partnerLabel": "Arbeitgeber",
        "nummerLabel": "Personalnummer",
        "unterordner": ["01_Vertrag", "02_Lohnabrechnungen", "03_Bescheinigungen", "04_Schriftverkehr"],
        "statusOptions": ["Aktiv", "Befristet", "In Kündigung", "Gekündigt", "Beendet"],
        "extraFields": [
            _f("position", "Position / Tätigkeit", "text"),
            _f("beschaeftigungsart", "Beschäftigungsart", "select", options=["Vollzeit", "Teilzeit", "Befristet", "Ausbildung", "Werkstudent"]),
            _f("wochenstunden", "Wochenstunden", "number", placeholder="z. B. 40"),
            _f("bruttoMonat", "Bruttogehalt / Monat (€)", "number"),
            _f("nettoMonat", "Nettogehalt ca. / Monat (€)", "number"),
            _f("steuerklasse", "Steuerklasse", "select", options=["I", "II", "III", "IV", "V", "VI"]),
            _f("urlaubstage", "Urlaubstage / Jahr", "number"),
            _f("probezeitBis", "Probezeit bis", "date"),
        ],
    },
    {
        "id": "Nebenjob / Minijob",
        "label": "Nebenjob / Minijob",
        "kategorie": "Einkommen",
        "isVertrag": True,
        "requiresVz": False,
        "partnerLabel": "Arbeitgeber",
        "nummerLabel": "Personalnummer",
        "unterordner": ["01_Vertrag", "02_Lohnabrechnungen", "03_Bescheinigungen", "04_Schriftverkehr"],
        "statusOptions": ["Aktiv", "In Kündigung", "Beendet"],
        "extraFields": [
            _f("position", "Tätigkeit", "text"),
            _f("stundenlohn", "Stundenlohn (€)", "number"),
            _f("wochenstunden", "Stunden / Woche", "number"),
            _f("rvBefreiung", "Rentenversicherungsbefreiung beantragt", "checkbox"),
        ],
    },
    {
        "id": "Selbstständigkeit / Gewerbeakte",
        "label": "Selbstständigkeit / Gewerbeakte",
        "kategorie": "Einkommen",
        "isVertrag": False,
        "requiresVz": False,
        "partnerLabel": "Amt / Steuerberater / Auftraggeber",
        "nummerLabel": "Steuer- / Gewerbenr.",
        "unterordner": ["01_Anmeldung", "02_Einnahmen_Ausgaben", "03_Rechnungen", "04_Schriftverkehr"],
        "statusOptions": ["Aktiv", "Ruhend", "Abgemeldet"],
        "extraFields": [
            _f("gewerbeart", "Tätigkeit / Branche", "text"),
            _f("kleinunternehmer", "Kleinunternehmerregelung (§ 19 UStG)", "checkbox"),
            _f("gruendungsdatum", "Gründungsdatum", "date"),
        ],
    },
    # ---- Familie
    {
        "id": "Betreuungsvertrag / Kita",
        "label": "Betreuungsvertrag (Kita / Hort / Tagespflege)",
        "kategorie": "Familie",
        "isVertrag": True,
        "requiresVz": False,
        "partnerLabel": "Einrichtung / Träger",
        "nummerLabel": "Vertrags- / Buchungsnr.",
        "unterordner": ["01_Vertrag", "02_Schriftverkehr", "03_Abrechnungen", "04_Kuendigung"],
        "statusOptions": ["Aktiv", "In Kündigung", "Gekündigt", "Beendet", "Entwurf"],
        "extraFields": [
            _f("kindName", "Name des Kindes", "text"),
            _f("betreuungsumfang", "Betreuungsumfang (Std./Tag)", "text", placeholder="z. B. 8 Std. / Ganztag"),
            _f("gruppe", "Gruppe / Einrichtung", "text"),
            _f("elternbeitrag", "Elternbeitrag / Monat (€)", "number"),
            _f("essensgeld", "Essensgeld / Monat (€)", "number"),
            _f("kostenuebernahme", "Kostenübernahme Jugendamt beantragt", "checkbox"),
        ],
    },
    {
        "id": "Schul- / Bildungsakte",
        "label": "Schul- / Bildungsakte",
        "kategorie": "Familie",
        "isVertrag": False,
        "requiresVz": False,
        "partnerLabel": "Schule / Bildungsträger",
        "nummerLabel": "Schüler- / Aktenzeichen",
        "unterordner": ["01_Bescheinigungen", "02_Zeugnisse", "03_BuT_Foerderung", "04_Schriftverkehr"],
        "statusOptions": ["Aktiv", "Abgeschlossen"],
        "extraFields": [
            _f("kindName", "Name des Kindes", "text"),
            _f("klasse", "Klasse / Schuljahr", "text", placeholder="z. B. 3a · 2026/27"),
            _f("ansprechpartner", "Klassenleitung / Kontakt", "text"),
        ],
    },
    {
        "id": "Kind / Personenakte",
        "label": "Kind- / Personenakte",
        "kategorie": "Familie",
        "isVertrag": False,
        "requiresVz": False,
        "partnerLabel": "Familienkasse / Behörde",
        "nummerLabel": "Kindergeld- / Identitätsnr.",
        "unterordner": ["01_Urkunden", "02_Kindergeld_Unterhalt", "03_Gesundheit_Impfungen", "04_Schriftverkehr"],
        "statusOptions": ["Aktiv", "Archiviert"],
        "extraFields": [
            _f("personName", "Vor- & Nachname", "text"),
            _f("geburtsdatum", "Geburtsdatum", "date"),
            _f("kindergeldNr", "Kindergeldnummer", "text"),
            _f("steuerId", "Steuer-ID", "text"),
        ],
    },
    {
        "id": "Unterhaltsakte",
        "label": "Unterhalts- / Jugendamtsakte",
        "kategorie": "Familie",
        "isVertrag": False,
        "requiresVz": False,
        "partnerLabel": "Jugendamt / Unterhaltspflichtiger",
        "nummerLabel": "Aktenzeichen / Titel-Nr.",
        "unterordner": ["01_Titel_Bescheide", "02_Berechnungen", "03_Nachweise", "04_Schriftverkehr"],
        "statusOptions": ["Aktiv", "In Prüfung", "Abgeschlossen"],
        "extraFields": [
            _f("kindName", "Name des Kindes", "text"),
            _f("monatsbetrag", "Monatlicher Betrag (€)", "number"),
            _f("titelVorhanden", "Unterhaltstitel vorhanden", "checkbox"),
        ],
    },
    # ---- Finanzen
    {
        "id": "Bank / Kredit / Depot",
        "label": "Bankkonto / Kredit / Depot",
        "kategorie": "Finanzen",
        "isVertrag": True,
        "requiresVz": False,
        "partnerLabel": "Bank / Kreditinstitut",
        "nummerLabel": "Konto- / Darlehensnummer",
        "unterordner": ["01_Vertrag_Konto", "02_Auszuege_Abrechnungen", "03_Schriftverkehr", "04_Kuendigung"],
        "statusOptions": ["Aktiv", "In Kündigung", "Gekündigt", "Getilgt", "Pausiert"],
        "extraFields": [
            _f("produktart", "Produktart", "select", options=["Girokonto", "Tagesgeld/Festgeld", "Ratenkredit", "Dispo", "Depot", "Bausparvertrag"]),
            _f("iban", "IBAN (Referenz)", "text"),
            _f("bic", "BIC", "text"),
            _f("zinssatz", "Soll-/Guthabenzins (%)", "text"),
            _f("restschuld", "Restschuld / Saldo (€)", "number"),
            _f("sondertilgung", "Sondertilgung möglich", "text"),
            _f("kontofuehrung", "Kontoführungsgebühr (€/Monat)", "number"),
        ],
    },
    {
        "id": "Ratenzahlung / Vereinbarung",
        "label": "Ratenzahlung / Zahlungsvereinbarung",
        "kategorie": "Finanzen",
        "isVertrag": True,
        "requiresVz": False,
        "partnerLabel": "Gläubiger / Inkasso",
        "nummerLabel": "Aktenzeichen / Rechnungsnr.",
        "unterordner": ["01_Vereinbarung", "02_Zahlungsnachweise", "03_Schriftverkehr"],
        "statusOptions": ["Aktiv", "Pausiert", "Erledigt"],
        "extraFields": [
            _f("gesamtforderung", "Gesamtforderung (€)", "number"),
            _f("restbetrag", "Offener Restbetrag (€)", "number"),
            _f("rateMonat", "Monatsrate (€)", "number"),
            _f("faelligTag", "Fällig am Tag des Monats", "text", placeholder="z. B. 15."),
        ],
    },
    {
        "id": "Forderung / Mahnungsakte",
        "label": "Forderungs- / Mahnungsakte",
        "kategorie": "Finanzen",
        "isVertrag": False,
        "requiresVz": False,
        "partnerLabel": "Gläubiger / Behörde",
        "nummerLabel": "Aktenzeichen / Rechnungsnr.",
        "unterordner": ["01_Forderung_Mahnung", "02_Zahlungsnachweise", "03_Schriftverkehr"],
        "statusOptions": ["Offen", "In Klärung", "Ratenzahlung", "Bezahlt", "Widersprochen"],
        "extraFields": [
            _f("betrag", "Forderungsbetrag (€)", "number"),
            _f("zahlungsfrist", "Zahlungsfrist", "date"),
            _f("mahnstufe", "Mahnstufe", "select", options=["Rechnung", "1. Mahnung", "2. Mahnung", "Letzte Mahnung", "Inkasso", "Mahnbescheid"]),
        ],
    },
    # ---- Versicherungen
    {
        "id": "Versicherung",
        "label": "Versicherungsvertrag / Police",
        "kategorie": "Versicherungen",
        "isVertrag": True,
        "requiresVz": False,
        "partnerLabel": "Versicherer / Makler",
        "nummerLabel": "Policennummer",
        "unterordner": ["01_Police_Vertrag", "02_Beitragsrechnungen", "03_Schriftverkehr", "04_Kuendigung"],
        "statusOptions": ["Aktiv", "In Kündigung", "Gekündigt", "Beitragsfrei", "Ausgelaufen"],
        "extraFields": [
            _f("versicherungszweig", "Versicherungszweig", "select", options=["Haftpflicht", "Hausrat", "Krankenversicherung", "Kfz", "Rechtsschutz", "Leben / BU", "Unfall", "Zahnzusatz", "Tier", "Sonstige"]),
            _f("deckungssumme", "Deckungssumme (€)", "text", placeholder="z. B. 10 Mio. €"),
            _f("selbstbeteiligung", "Selbstbeteiligung (€)", "number"),
            _f("versicherteObjekte", "Versicherte Person / Objekt / Kennzeichen", "text"),
            _f("schadenshotline", "Schadenshotline", "text"),
        ],
    },
    {
        "id": "Schadensakte",
        "label": "Schadens- / Leistungsfallakte",
        "kategorie": "Versicherungen",
        "isVertrag": False,
        "requiresVz": False,
        "partnerLabel": "Versicherer / Gegnerische Versicherung",
        "nummerLabel": "Schadennummer",
        "unterordner": ["01_Meldung", "02_Fotos_Nachweise", "03_Gutachten_Kostenvoranschlag", "04_Schriftverkehr"],
        "statusOptions": ["Gemeldet", "In Prüfung", "Reguliert", "Abgelehnt"],
        "extraFields": [
            _f("schadendatum", "Schadendatum", "date"),
            _f("schadenhoehe", "Geschätzte Schadenhöhe (€)", "number"),
            _f("policennr", "Zugehörige Policennummer", "text"),
        ],
    },
    # ---- Ausweise
    {
        "id": "Ausweis- / Dokumentenakte",
        "label": "Ausweis- / Urkundenakte",
        "kategorie": "Ausweise",
        "isVertrag": False,
        "requiresVz": False,
        "partnerLabel": "Ausstellungsbehörde",
        "nummerLabel": "Dokumentnummer",
        "unterordner": ["01_Kopien_Scans", "02_Antraege", "03_Schriftverkehr"],
        "statusOptions": ["Gültig", "Läuft bald ab", "Abgelaufen", "Beantragt"],
        "extraFields": [
            _f("dokumenttyp", "Dokumenttyp", "select", options=["Personalausweis", "Reisepass", "Führerschein", "Aufenthaltstitel", "Geburtsurkunde", "Meldebescheinigung", "Schwerbehindertenausweis", "Impfpass", "Sonstiges"]),
            _f("inhaber", "Inhaber/in", "text"),
            _f("ausgestelltAm", "Ausgestellt am", "date"),
            _f("gueltigBis", "Gültig bis", "date"),
            _f("erinnerungTage", "Erinnerung vorher (Tage)", "number", placeholder="z. B. 90"),
        ],
    },
    # ---- Sonstiges (inkl. allgemeine Verträge & Universal-Fallback)
    {
        "id": "Abonnement / Mitgliedschaft",
        "label": "Abonnement / Mitgliedschaft",
        "kategorie": "Sonstiges",
        "isVertrag": True,
        "requiresVz": False,
        "partnerLabel": "Anbieter / Verein",
        "nummerLabel": "Mitglieds- / Vertragsnr.",
        "unterordner": ["01_Vertrag", "02_Schriftverkehr", "03_Abrechnungen", "04_Kuendigung"],
        "statusOptions": ["Aktiv", "In Kündigung", "Gekündigt", "Pausiert", "Ausgelaufen"],
        "extraFields": [
            _f("tarif", "Tarif / Stufe", "text"),
            _f("loginHinweis", "Zugang / Konto-Hinweis", "text", placeholder="kein Passwort!"),
        ],
    },
    {
        "id": "Kauf- / Garantievertrag",
        "label": "Kauf- / Garantie- / Geräteakte",
        "kategorie": "Sonstiges",
        "isVertrag": True,
        "requiresVz": False,
        "partnerLabel": "Händler / Hersteller",
        "nummerLabel": "Rechnungs- / Bestellnummer",
        "unterordner": ["01_Kaufbeleg_Vertrag", "02_Garantie_Anleitung", "03_Service_Schriftverkehr"],
        "statusOptions": ["Aktiv (Garantie)", "Abgelaufen", "Reklamiert"],
        "extraFields": [
            _f("produkt", "Gerät / Artikel", "text"),
            _f("seriennummer", "Seriennummer", "text"),
            _f("kaufdatum", "Kaufdatum", "date"),
            _f("kaufpreis", "Kaufpreis (€)", "number"),
            _f("garantieBis", "Garantie / Gewährleistung bis", "date"),
        ],
    },
    # ---- Universal-Fallback für jede Kategorie
    {
        "id": "Allgemeine Akte",
        "label": "Allgemeine Akte (universal)",
        "kategorie": "*",
        "isVertrag": False,
        "requiresVz": False,
        "partnerLabel": "Stelle / Kontakt / Partner",
        "nummerLabel": "Aktenzeichen / Referenz",
        "unterordner": ["01_Unterlagen", "02_Schriftverkehr", "03_Nachweise"],
        "statusOptions": ["Aktiv", "In Bearbeitung", "Ruhend", "Abgeschlossen"],
        "extraFields": [
            _f("bezug", "Thema / Bezug", "text"),
            _f("wichtigeFrist", "Wichtige Frist / Termin", "date"),
        ],
    },
]


def typ_by_id(typ_id: str | None) -> dict[str, Any]:
    t = (typ_id or "").strip()
    for item in AKTEN_TYPEN:
        if item["id"].lower() == t.lower():
            return item
    return AKTEN_TYPEN[-1]  # Allgemeine Akte als sicherer Fallback


def typen_fuer_kategorie(kategorie: str) -> list[dict[str, Any]]:
    kat = (kategorie or "").strip()
    exact = [t for t in AKTEN_TYPEN if t["kategorie"] == kat]
    fallback = [t for t in AKTEN_TYPEN if t["kategorie"] == "*"]
    return exact + fallback


def ordner_fuer_akte(kategorie: str, titel: str, typ_id: str | None, zusatzdaten: dict[str, Any], safe_fn) -> str:
    """Berechnet den passenden Archiv-Ordnerpfad je Kategorie/Aktentyp (ohne unnötige Jahreszahl)."""
    t = typ_by_id(typ_id)
    kat = (kategorie or "Sonstiges").strip("/")
    if t.get("requiresVz") or (kat == "Steuer" and zusatzdaten.get("vz")):
        m = re.search(r"(20\d{2})", str(zusatzdaten.get("vz") or ""))
        if m:
            return f"Archiv/Steuer/VZ {m.group(1)}"
    return f"Archiv/{kat}/{safe_fn(titel, 60) or 'Akte'}"


def decode_notizen(raw: Any) -> tuple[str, dict[str, Any]]:
    """Trennt Freitext-Notizen und strukturierte Zusatzdaten aus NotizenVertrag."""
    text = str(raw or "")
    if MARKER in text:
        head, tail = text.split(MARKER, 1)
        json_line = tail.splitlines()[0].strip()
        try:
            data = json.loads(json_line)
            if not isinstance(data, dict):
                data = {}
        except ValueError:
            data = {}
        if READABLE_HEADER in head:
            head = head.split(READABLE_HEADER, 1)[0]
        return head.strip(), data
    return text.strip(), {}


def encode_notizen(plain: str, zusatzdaten: dict[str, Any], typ_id: str | None = None) -> str | None:
    """Speichert Freitext + lesbare Zusatzdaten-Übersicht + JSON-Marker für verlustfreies Reload."""
    clean_plain = (plain or "").strip()
    clean_data = {k: v for k, v in (zusatzdaten or {}).items() if v not in (None, "", False)}
    if not clean_data:
        return clean_plain or None
    t = typ_by_id(typ_id)
    label_map = {f["key"]: f["label"] for f in t.get("extraFields", [])}
    lines = []
    for k, v in clean_data.items():
        if k.startswith("_"):
            continue
        lbl = label_map.get(k, k)
        val = "Ja" if v is True else str(v)
        lines.append(f"{lbl}: {val}")
    head = f"{READABLE_HEADER}\n" + "\n".join(lines) + "\n" if lines else ""
    block = f"{head}{MARKER}{json.dumps(clean_data, ensure_ascii=False)}"
    return f"{clean_plain}\n\n{block}" if clean_plain else block


def zusatzdaten_lesbar(zusatzdaten: dict[str, Any], typ_id: str | None) -> list[tuple[str, str]]:
    """Liefert [(Label, Wert)] in definierter Reihenfolge für Detailansicht & PDF-Berichte."""
    if not zusatzdaten:
        return []
    t = typ_by_id(typ_id)
    out: list[tuple[str, str]] = []
    seen = set()
    for f in t.get("extraFields", []):
        k = f["key"]
        v = zusatzdaten.get(k)
        if v not in (None, "", False):
            out.append((f["label"], "Ja" if v is True else str(v)))
            seen.add(k)
    for k, v in zusatzdaten.items():
        if k not in seen and not k.startswith("_") and v not in (None, "", False):
            out.append((k, "Ja" if v is True else str(v)))
    return out


def sp_safe_vertragsart(typ_id: str, allowed: set[str] | None) -> str | None:
    """Mappt neue Aktentypen auf erlaubte SharePoint-Choices, falls noch nicht aktualisiert."""
    if allowed is None or typ_id in allowed:
        return typ_id
    if "Sonstiger Vertrag" in allowed:
        return "Sonstiger Vertrag"
    return None


_STATUS_FALLBACK_MAP: dict[str, str] = {
    "In Vorbereitung": "Entwurf",
    "Beantragt": "Entwurf",
    "Entwurf": "Entwurf",
    "In Kündigung": "In Kündigung",
    "Gekündigt": "Gekündigt",
    "Ruhend": "Pausiert",
    "Pausiert": "Pausiert",
    "Abgeschlossen": "Ausgelaufen",
    "Beendet": "Ausgelaufen",
    "Erledigt": "Ausgelaufen",
    "Bezahlt": "Ausgelaufen",
    "Reguliert": "Ausgelaufen",
    "Getilgt": "Ausgelaufen",
    "Abgemeldet": "Ausgelaufen",
    "Abgelaufen": "Ausgelaufen",
    "Archiviert": "Ausgelaufen",
    "Abgelehnt": "Ausgelaufen",
    "Ausgelaufen": "Ausgelaufen",
}


def sp_safe_vertragsstatus(status: str, allowed: set[str] | None) -> str | None:
    """Mappt kategoriespezifische Statuswerte auf erlaubte SharePoint-Choices, falls nötig."""
    if allowed is None or status in allowed:
        return status
    mapped = _STATUS_FALLBACK_MAP.get(status, "Aktiv")
    if mapped in allowed:
        return mapped
    return "Aktiv" if "Aktiv" in allowed else None


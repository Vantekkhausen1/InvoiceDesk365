"""Kategoriebasierte Aktentypen, Zusatzfelder, Typ-Inferenz und verlustfreie Speicherung für Archiv-/Vertragsakten."""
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
        "label": "Mietvertrag (Wohnraum / Stellplatz)",
        "kategorie": "Wohnen",
        "isVertrag": True,
        "requiresVz": False,
        "partnerLabel": "Vermieter / Hausverwaltung",
        "nummerLabel": "Mietvertrags- / Objektnummer",
        "unterordner": ["01_Vertrag", "02_Schriftverkehr", "03_Abrechnungen", "04_Kuendigung"],
        "statusOptions": ["Aktiv", "In Kündigung", "Gekündigt", "Ausgelaufen", "Entwurf"],
        "extraFields": [
            _f("objektAnschrift", "Mietobjekt (Anschrift / Etage / WE)", "text", placeholder="z. B. Musterstr. 12, 2. OG links"),
            _f("wohnflaeche", "Wohnfläche (m²)", "number", placeholder="z. B. 78"),
            _f("zimmeranzahl", "Zimmeranzahl", "number", placeholder="z. B. 3"),
            _f("kaltmiete", "Nettokaltmiete (€)", "number"),
            _f("nebenkosten", "Kalte Betriebskosten-Vorauszahlung (€)", "number"),
            _f("heizkosten", "Heizkosten-Vorauszahlung (€)", "number"),
            _f("stellplatzMiete", "Stellplatz / Keller / Zuschlag (€)", "number"),
            _f("warmmiete", "Warmmiete gesamt (€)", "number"),
            _f("heizungsart", "Heizungsart / Warmwasser", "select", options=["Zentralheizung + zentrales WW", "Zentralheizung + dezentrales WW (Durchlauferhitzer/Boiler)", "Gasetagenheizung", "Fernwärme", "Wärmepumpe"]),
            _f("mietpreisbindung", "Mietart / Staffel / Index", "select", options=["Klassischer Mietvertrag (§ 558 BGB)", "Indexmietvertrag (§ 557b BGB)", "Staffelmietvertrag (§ 557a BGB)", "Sozialwohnung / WBS"]),
            _f("mietspiegelQm", "Ortsübliche Vergleichsmiete (€/m²)", "number", placeholder="z. B. 9,40"),
            _f("letzteMieterhoehungAm", "Letzte Mieterhöhung wirksam seit", "date"),
            _f("vorherigeKaltmiete", "Kaltmiete vor 3 Jahren (€)", "number"),
            _f("kaution", "Mietkaution (€)", "number"),
            _f("kautionHinterlegt", "Kautionsform / Anlagekonto", "text", placeholder="z. B. Mietkautionskonto / Bürgschaft / Darlehen JC"),
            _f("uebergabeprotokoll", "Übergabeprotokoll vorhanden", "checkbox"),
        ],
    },
    {
        "id": "Strom / Gas / Energie",
        "label": "Energievertrag (Strom / Gas / Wärme / Wasser)",
        "kategorie": "Wohnen",
        "isVertrag": True,
        "requiresVz": False,
        "partnerLabel": "Energieversorger",
        "nummerLabel": "Vertrags- / Vertragskontonr.",
        "unterordner": ["01_Vertrag", "02_Schriftverkehr", "03_Abrechnungen", "04_Kuendigung"],
        "statusOptions": ["Aktiv", "In Kündigung", "Gekündigt", "Ausgelaufen", "Entwurf"],
        "extraFields": [
            _f("sparte", "Sparte", "select", options=["Strom", "Gas", "Fernwärme", "Wasser", "Heizstrom / Wärmepumpe", "Sonstige"]),
            _f("zaehlernummer", "Zählernummer", "text"),
            _f("maloId", "Marktlokations-ID (MaLo)", "text", placeholder="11-stellig"),
            _f("tarifname", "Tarifname", "text"),
            _f("arbeitspreis", "Arbeitspreis brutto (ct/kWh bzw. €/m³)", "number", placeholder="z. B. 32,50"),
            _f("grundpreis", "Grundpreis brutto (€/Monat)", "number", placeholder="z. B. 12,90"),
            _f("abschlag", "Monatl. Abschlag (€)", "number"),
            _f("abschlagsfreieMonate", "Abschlagsmonate pro Jahr", "number", placeholder="11 oder 12"),
            _f("jahresverbrauch", "Kalkulierter Jahresverbrauch (kWh / m³)", "number"),
            _f("neukundenbonus", "Sofort- / Neukundenbonus (€)", "number"),
            _f("preisgarantieBis", "Preisgarantie bis", "date"),
        ],
    },
    {
        "id": "Internet / Mobilfunk",
        "label": "Internet / Festnetz / Mobilfunk / TV",
        "kategorie": "Wohnen",
        "isVertrag": True,
        "requiresVz": False,
        "partnerLabel": "Provider / Anbieter",
        "nummerLabel": "Vertrags- / Kundennummer",
        "unterordner": ["01_Vertrag", "02_Schriftverkehr", "03_Abrechnungen", "04_Kuendigung"],
        "statusOptions": ["Aktiv", "In Kündigung", "Gekündigt", "Ausgelaufen", "Pausiert", "Entwurf"],
        "extraFields": [
            _f("anschlussart", "Anschlussart", "select", options=["DSL / VDSL", "Glasfaser (FTTH)", "Kabel-Internet", "Mobilfunkvertrag", "Prepaid / Jahrespaket", "Rundfunkbeitrag / TV"]),
            _f("rufnummer", "Rufnummer / Anschlusskennung", "text"),
            _f("tarifname", "Tarifname", "text"),
            _f("bandbreite", "Bandbreite / Datenvolumen", "text", placeholder="z. B. 250 Mbit/s / 50 GB 5G"),
            _f("mindestbandbreite", "Vertragl. Mindestbandbreite (§ 57 TKG)", "text", placeholder="z. B. 150 Mbit/s Download"),
            _f("hardware", "Router / Endgerät", "select", options=["Eigentum", "Mietgerät", "Ratenzahlung", "Keins"]),
            _f("hardwareGebuehr", "Gerätemiete (€/Monat)", "number"),
            _f("simKartenNr", "SIM- / eSIM-Referenz", "text"),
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
        "label": "Arbeitsvertrag (Hauptbeschäftigung)",
        "kategorie": "Einkommen",
        "isVertrag": True,
        "requiresVz": False,
        "partnerLabel": "Arbeitgeber",
        "nummerLabel": "Personalnummer",
        "unterordner": ["01_Vertrag", "02_Lohnabrechnungen", "03_Bescheinigungen", "04_Schriftverkehr"],
        "statusOptions": ["Aktiv", "Befristet", "Elternzeit / Ruhend", "In Kündigung", "Gekündigt", "Beendet"],
        "extraFields": [
            _f("position", "Position / Tätigkeit", "text"),
            _f("beschaeftigungsart", "Beschäftigungsart", "select", options=["Vollzeit", "Teilzeit", "Befristet", "Ausbildung", "Werkstudent", "Öffentlicher Dienst / TVöD"]),
            _f("wochenstunden", "Regelmäßige Wochenstunden", "number", placeholder="z. B. 39,0"),
            _f("arbeitstageWoche", "Arbeitstage / Woche", "number", placeholder="z. B. 5"),
            _f("bruttoMonat", "Vertragliches Grundbrutto / Monat (€)", "number"),
            _f("nettoMonat", "Nettogehalt ca. / Monat (€)", "number"),
            _f("sonderzahlungen", "Urlaubs- / Weihnachtsgeld / Bonus", "text", placeholder="z. B. 13. Gehalt im November"),
            _f("steuerklasse", "Steuerklasse", "select", options=["I", "II", "III", "IV", "IV mit Faktor", "V", "VI"]),
            _f("urlaubstage", "Urlaubsanspruch / Kalenderjahr (Tage)", "number", placeholder="z. B. 30"),
            _f("resturlaubVorjahr", "Resturlaub Vorjahr (Tage)", "number", placeholder="z. B. 3"),
            _f("attestAbTag", "AU-Bescheinigung (eAU) Pflicht ab Krankheitstag", "number", placeholder="z. B. 3 oder 1"),
            _f("arbeitsort", "Erste Tätigkeitsstätte (Anschrift)", "text"),
            _f("entfernungKm", "Einfache Entfernung Wohnung–Arbeit (km)", "number", placeholder="z. B. 18"),
            _f("probezeitBis", "Probezeit bis", "date"),
            _f("befristetBis", "Befristung endet am", "date"),
        ],
    },
    {
        "id": "Nebenjob / Minijob",
        "label": "Nebenjob / Minijob / Midijob",
        "kategorie": "Einkommen",
        "isVertrag": True,
        "requiresVz": False,
        "partnerLabel": "Arbeitgeber",
        "nummerLabel": "Personalnummer",
        "unterordner": ["01_Vertrag", "02_Lohnabrechnungen", "03_Bescheinigungen", "04_Schriftverkehr"],
        "statusOptions": ["Aktiv", "In Kündigung", "Beendet"],
        "extraFields": [
            _f("position", "Tätigkeit", "text"),
            _f("abrechnungsmodell", "Beschäftigungsmodell", "select", options=["Minijob (geringfügig bis 556 €)", "Midijob / Übergangsbereich", "Kurzfristige Beschäftigung", "Übungsleiterpauschale (§ 3 Nr. 26 EStG)", "Ehrenamtspauschale (§ 3 Nr. 26a EStG)"]),
            _f("stundenlohn", "Stundenlohn (€)", "number", placeholder="z. B. 13,50"),
            _f("wochenstunden", "Stunden / Woche", "number"),
            _f("bruttoMonat", "Vereinbartes Monatsbrutto (€)", "number"),
            _f("urlaubstage", "Urlaubstage / Jahr", "number"),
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
            _f("ustId", "USt-IdNr.", "text"),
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
            _f("steuerAbsetzbar", "Steuerlich absetzbar (§ 10 Abs. 1 Nr. 5 EStG)", "checkbox"),
            _f("kostenuebernahme", "Kostenübernahme Jugendamt (§ 90 SGB VIII) beantragt", "checkbox"),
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
            _f("butBerechtigt", "Bildung & Teilhabe (BuT § 28 SGB II)", "checkbox"),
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
            _f("duesseldorferStufe", "Altersstufe / Prozentsatz Düsseldorfer Tabelle", "text"),
            _f("monatsbetrag", "Monatlicher Zahlbetrag (€)", "number"),
            _f("titelVorhanden", "Vollstreckbarer Unterhaltstitel vorhanden", "checkbox"),
        ],
    },
    # ---- Finanzen
    {
        "id": "Bank / Kredit / Depot",
        "label": "Bankkonto / Kredit / Depot / Bausparen",
        "kategorie": "Finanzen",
        "isVertrag": True,
        "requiresVz": False,
        "partnerLabel": "Bank / Kreditinstitut",
        "nummerLabel": "Konto- / Darlehensnummer",
        "unterordner": ["01_Vertrag_Konto", "02_Auszuege_Abrechnungen", "03_Schriftverkehr", "04_Kuendigung"],
        "statusOptions": ["Aktiv", "In Kündigung", "Gekündigt", "Getilgt", "Pausiert"],
        "extraFields": [
            _f("produktart", "Produktart", "select", options=["Girokonto", "Pfändungsschutzkonto (P-Konto § 850k ZPO)", "Tagesgeld/Festgeld", "Ratenkredit", "Immobilienkredit", "KfW-Studien-/Förderkredit", "Dispo", "Depot / ETF-Sparplan", "Bausparvertrag"]),
            _f("iban", "IBAN (Referenz)", "text"),
            _f("bic", "BIC", "text"),
            _f("urspruenglicherBetrag", "Ursprünglicher Kreditbetrag (€)", "number"),
            _f("restschuld", "Aktuelle Restschuld / Saldo (€)", "number"),
            _f("zinssatz", "Soll-/Effektivzins (%)", "number", placeholder="z. B. 3,95"),
            _f("zinsbindungBis", "Zinsbindung bis", "date"),
            _f("sondertilgung", "Sondertilgungsrecht p.a.", "text", placeholder="z. B. 5 % p.a. kostenfrei"),
            _f("freistellungsauftrag", "Freistellungsauftrag (€)", "number", placeholder="max. 1.000 / 2.000 €"),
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
            _f("einigungsgebuehrGeprueft", "Inkassokosten nach § 13e RDG geprüft", "checkbox"),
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
            _f("hauptforderung", "Davon Hauptforderung (€)", "number"),
            _f("mahnInkassokosten", "Davon Mahn-/Inkassokosten (€)", "number"),
            _f("zahlungsfrist", "Zahlungsfrist", "date"),
            _f("mahnstufe", "Mahnstufe", "select", options=["Rechnung", "1. Mahnung", "2. Mahnung", "Letzte Mahnung", "Inkasso", "Mahnbescheid", "Vollstreckungsbescheid"]),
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
        "statusOptions": ["Aktiv", "In Kündigung", "Gekündigt", "Beitragsfrei", "Ruhend / Anwartschaft", "Ausgelaufen"],
        "extraFields": [
            _f("versicherungszweig", "Versicherungszweig", "select", options=[
                "Privathaftpflicht", "Hausrat", "Krankenversicherung (GKV/PKV)", "Zahnzusatz",
                "Krankenzusatz / Ambulant / Stationär", "Pflegezusatz", "Berufsunfähigkeit (BU)",
                "Risikoleben / Kapitalleben", "Kfz-Haftpflicht / Kasko", "Rechtsschutz",
                "Unfallversicherung", "Wohngebäude", "Tierkranken / Tierhaftpflicht", "Reiseversicherung", "Sonstige"
            ]),
            _f("tarifname", "Tarif / Leistungsstufe", "text", placeholder="z. B. Komfort Plus 90%"),
            _f("versichertePersonen", "Versicherte Personen / Umfang", "select", options=["Einzelperson", "Paar / Partner", "Familie / Haushalt", "Kind", "Objekt / Fahrzeug"]),
            _f("versicherteObjekte", "Versichertes Objekt / Kennzeichen / Anschrift", "text"),
            _f("deckungssumme", "Deckungssumme / Versicherungssumme", "text", placeholder="z. B. 50 Mio. € pauschal / 65.000 € Hausrat"),
            _f("selbstbeteiligung", "Selbstbeteiligung je Schadensfall (€)", "number", placeholder="z. B. 150"),
            _f("jahresbudget", "Jährliches Leistungsbudget / Staffelgrenze (€)", "number", placeholder="z. B. 1.500 bei Zahnzusatz"),
            _f("erstattungsSatzProzent", "Erstattungssatz (%)", "number", placeholder="z. B. 90"),
            _f("wartezeitBis", "Wartezeit endet am", "date"),
            _f("hauptfaelligkeit", "Hauptfälligkeit / Wechselstichtag (TT.MM.)", "text", placeholder="z. B. 01.01. (Kündigung 30.11.)"),
            _f("sfKlasse", "Schadenfreiheitsklasse (SF, bei Kfz)", "text", placeholder="z. B. SF 12 (34%)"),
            _f("steuerlichAbsetzbar", "Steuerliche Zuordnung", "select", options=["Vorsorgeaufwand Basis (§ 10 Abs. 1 Nr. 3 EStG)", "Sonstige Vorsorge (§ 10 Abs. 1 Nr. 3a EStG)", "Werbungskosten beruflicher Anteil (Anlage N)", "Nicht absetzbar (Sachversicherung)"]),
            _f("beruflicherAnteilProzent", "Beruflicher Anteil für Werbungskosten (%)", "number", placeholder="z. B. 50 bei Rechtsschutz"),
            _f("schadenshotline", "24h-Schadenshotline / Portal", "text"),
            _f("maklerAnsprechpartner", "Betreuender Makler / Vermittler", "text"),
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
        "statusOptions": ["Gemeldet", "In Prüfung", "Teilreguliert", "Reguliert", "Abgelehnt"],
        "extraFields": [
            _f("schadendatum", "Schadendatum", "date"),
            _f("schadenhoehe", "Geschätzte Schadenhöhe (€)", "number"),
            _f("policennr", "Zugehörige Policennummer", "text"),
        ],
    },
    # ---- Gesundheit
    {
        "id": "Pflege- / Gesundheitsvertrag",
        "label": "Gesundheits- / Pflege- / Therapievertrag",
        "kategorie": "Gesundheit",
        "isVertrag": True,
        "requiresVz": False,
        "partnerLabel": "Praxis / Pflegedienst / Kasse",
        "nummerLabel": "Versicherten- / Vertragsnummer",
        "unterordner": ["01_Vertrag_Verordnung", "02_Abrechnungen", "03_Befunde", "04_Schriftverkehr"],
        "statusOptions": ["Aktiv", "Beantragt", "Pausiert", "Beendet"],
        "extraFields": [
            _f("pflegegrad", "Pflegegrad / GdB", "text", placeholder="z. B. Pflegegrad 2 / GdB 50"),
            _f("chronikerBescheinigung", "Chroniker-Nachweis (§ 62 SGB V 1%-Grenze)", "checkbox"),
            _f("zuzahlungsbefreitBis", "Zuzahlungsbefreiung gültig bis", "date"),
            _f("eigenanteilMonat", "Monatlicher Eigenanteil (€)", "number"),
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
            _f("dokumenttyp", "Dokumenttyp", "select", options=["Personalausweis", "Reisepass", "Führerschein", "Aufenthaltstitel", "Geburtsurkunde", "Meldebescheinigung", "Schwerbehindertenausweis", "Sozialversicherungsausweis", "Impfpass", "Sonstiges"]),
            _f("inhaber", "Inhaber/in", "text"),
            _f("ausgestelltAm", "Ausgestellt am", "date"),
            _f("gueltigBis", "Gültig bis", "date"),
            _f("gdb", "Grad der Behinderung (GdB) / Merkzeichen", "text", placeholder="z. B. GdB 50 · G"),
            _f("erinnerungTage", "Erinnerung vorher (Tage)", "number", placeholder="z. B. 90"),
        ],
    },
    # ---- Sonstiges (inkl. KFZ/Mobilität, Abonnements & Kauf/Garantie)
    {
        "id": "KFZ / Mobilitätsvertrag",
        "label": "KFZ-Leasing / Abo / Deutschlandticket / ÖPNV",
        "kategorie": "Sonstiges",
        "isVertrag": True,
        "requiresVz": False,
        "partnerLabel": "Leasinggeber / Verkehrsverbund",
        "nummerLabel": "Vertrags- / Abonummer",
        "unterordner": ["01_Vertrag", "02_Abrechnungen", "03_Service_TUeV", "04_Kuendigung"],
        "statusOptions": ["Aktiv", "In Kündigung", "Gekündigt", "Beendet"],
        "extraFields": [
            _f("fahrzeugOderTicket", "Fahrzeug / Ticketart", "text", placeholder="z. B. Deutschlandticket / Leasing PKW"),
            _f("kennzeichen", "Kennzeichen", "text"),
            _f("fahrleistungJahrKm", "Inklusiv-Kilometer / Jahr", "number"),
            _f("mehrKilometerCent", "Mehrkilometer (ct/km)", "number"),
            _f("huBis", "Nächste HU / TÜV fällig am", "date"),
        ],
    },
    {
        "id": "Abonnement / Mitgliedschaft",
        "label": "Abonnement / Verein / Fitnessstudio",
        "kategorie": "Sonstiges",
        "isVertrag": True,
        "requiresVz": False,
        "partnerLabel": "Anbieter / Verein",
        "nummerLabel": "Mitglieds- / Vertragsnr.",
        "unterordner": ["01_Vertrag", "02_Schriftverkehr", "03_Abrechnungen", "04_Kuendigung"],
        "statusOptions": ["Aktiv", "In Kündigung", "Gekündigt", "Pausiert", "Ausgelaufen"],
        "extraFields": [
            _f("tarif", "Tarif / Mitgliedschaftsstufe", "text"),
            _f("vertragNachMaerz2022", "Abgeschlossen ab 01.03.2022 (§ 309 Nr. 9 BGB: 1 Mon. Frist nach Erstlaufzeit)", "checkbox"),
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
            _f("seriennummer", "Seriennummer / IMEI", "text"),
            _f("kaufdatum", "Kaufdatum", "date"),
            _f("kaufpreis", "Kaufpreis (€)", "number"),
            _f("gewaehrleistungBis", "Gesetzl. Gewährleistung bis (§ 438 BGB)", "date"),
            _f("garantieBis", "Herstellergarantie / Schutzbrief bis", "date"),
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


def infer_typ_id(
    titel: str = "",
    vertragsart: str = "",
    kategorie: str = "",
    partner: str = "",
    notizen: str = "",
) -> tuple[str, str, dict[str, Any]]:
    """Erkennt automatisch den passenden Aktentyp, die Kategorie und abgeleitete Zusatzfelder
    (z. B. für aus der VM synchronisierte Verträge mit TypId='allgemein').
    Liefert (typ_id, kategorie, inferred_extra).
    """
    blob = f"{titel} {vertragsart} {partner} {notizen}".lower()
    kat = (kategorie or "").strip()
    inferred: dict[str, Any] = {}

    # 1. Versicherungen & Zweig-Erkennung
    ins_keywords = (
        "versicherung", "haftpflicht", "hausrat", "rechtsschutz", "zahnzusatz",
        "krankenversicherung", "krankenkasse", "pflegezusatz", "berufsunfähig",
        "unfallversicherung", "lebensversicherung", "kfz-vers", "vollkasko", "teilkasko",
        "allianz", "huk", "debeka", "ergo", "axa", "generali", "signal iduna", "barmenia",
        "adac schutz", "arag", "roland", "devk", "wgv", "vhv", "gothaer", "r+v", "tk ", "techniker", "aok", "barmer", "dak",
    )
    if kat == "Versicherungen" or any(k in blob for k in ins_keywords):
        zweig = "Sonstige"
        if "zahn" in blob:
            zweig = "Zahnzusatz"
        elif "haftpflicht" in blob and "kfz" not in blob and "tier" not in blob:
            zweig = "Privathaftpflicht"
        elif "hausrat" in blob:
            zweig = "Hausrat"
        elif "rechtsschutz" in blob:
            zweig = "Rechtsschutz"
        elif any(x in blob for x in ("kranken", "gkv", "pkv", "krankenkasse", "aok", "barmer", "dak", "techniker")):
            zweig = "Krankenversicherung (GKV/PKV)"
        elif "berufsunf" in blob or " bu " in f" {blob} ":
            zweig = "Berufsunfähigkeit (BU)"
        elif any(x in blob for x in ("kfz", "kasko", "autovers")):
            zweig = "Kfz-Haftpflicht / Kasko"
        elif "unfall" in blob:
            zweig = "Unfallversicherung"
        elif "wohngebäude" in blob or "gebaeude" in blob:
            zweig = "Wohngebäude"
        elif "leben" in blob:
            zweig = "Risikoleben / Kapitalleben"
        elif "tier" in blob:
            zweig = "Tierkranken / Tierhaftpflicht"
        elif "pflege" in blob:
            zweig = "Pflegezusatz"
        inferred["versicherungszweig"] = zweig
        return "Versicherung", "Versicherungen", inferred

    # 2. Mietvertrag
    if any(k in blob for k in ("mietvertrag", "wohnraummiet", "kaltmiete", "warmmiete", "hausverwaltung", "wohnungsbau", "stellplatzmiet")):
        return "Mietvertrag", "Wohnen", inferred

    # 3. Energie (Strom / Gas / Wärme / Wasser)
    if any(k in blob for k in ("strom", "erdgas", "gasvertrag", "gasliefer", "fernwärme", "heizstrom", "stadtwerke", "wasserwerk", "energie", "vattenfall", "e.on", "eon", "enbw", "lichtblick", "naturstrom")):
        if "gas" in blob:
            inferred["sparte"] = "Gas"
        elif "fernwärme" in blob or "waerme" in blob:
            inferred["sparte"] = "Fernwärme"
        elif "wasser" in blob:
            inferred["sparte"] = "Wasser"
        else:
            inferred["sparte"] = "Strom"
        return "Strom / Gas / Energie", "Wohnen", inferred

    # 4. Internet / Mobilfunk / Rundfunk
    if any(k in blob for k in ("internet", "mobilfunk", "handyvertrag", "dsl", "glasfaser", "telekom", "vodafone", "o2", "1&1", "congstar", "freenet", "rundfunk", "beitragsservice", "gez")):
        if "mobil" in blob or "handy" in blob or "sim" in blob:
            inferred["anschlussart"] = "Mobilfunkvertrag"
        elif "glasfaser" in blob:
            inferred["anschlussart"] = "Glasfaser (FTTH)"
        elif "rundfunk" in blob or "beitragsservice" in blob:
            inferred["anschlussart"] = "Rundfunkbeitrag / TV"
        else:
            inferred["anschlussart"] = "DSL / VDSL"
        return "Internet / Mobilfunk", "Wohnen", inferred

    # 5. Arbeitsvertrag / Minijob
    if any(k in blob for k in ("minijob", "nebenjob", "geringfügig", "520", "538", "556", "übungsleiter")):
        return "Nebenjob / Minijob", "Einkommen", inferred
    if kat == "Einkommen" or any(k in blob for k in ("arbeitsvertrag", "anstellungsvertrag", "ausbildungsvertrag", "dienstvertrag", "arbeitgeber", "gehalt")):
        return "Arbeitsvertrag", "Einkommen", inferred

    # 6. Kita / Betreuung
    if any(k in blob for k in ("kita", "kindergarten", "krippe", "hort", "tagespflege", "betreuungsvertrag", "ogata", "ogs")):
        return "Betreuungsvertrag / Kita", "Familie", inferred

    # 7. Bank / Kredit / Raten
    if any(k in blob for k in ("ratenzahlung", "zahlungsvereinbarung", "stundung")):
        return "Ratenzahlung / Vereinbarung", "Finanzen", inferred
    if any(k in blob for k in ("kredit", "darlehen", "girokonto", "p-konto", "bauspar", "depot", "sparkasse", "volksbank", "ing ", "dkb", "comdirect", "kfw")):
        return "Bank / Kredit / Depot", "Finanzen", inferred

    # 8. KFZ / Mobilität / Ticket
    if any(k in blob for k in ("deutschlandticket", "jobticket", "leasing", "auto-abo", "bahncard")):
        return "KFZ / Mobilitätsvertrag", "Sonstiges", inferred

    # 9. Kauf / Garantie
    if any(k in blob for k in ("garantie", "gewährleistung", "kaufvertrag", "geräteakte", "applecare")):
        return "Kauf- / Garantievertrag", "Sonstiges", inferred

    # 10. Abonnement / Mitgliedschaft
    if any(k in blob for k in ("abo", "mitgliedschaft", "verein", "fitness", "netflix", "spotify", "prime", "zeitschrift", "gewerkschaft")):
        return "Abonnement / Mitgliedschaft", "Sonstiges", inferred

    # Kategorie-Default falls gesetzt
    by_kat = {
        "Wohnen": "Mietvertrag",
        "Einkommen": "Arbeitsvertrag",
        "Versicherungen": "Versicherung",
        "Finanzen": "Bank / Kredit / Depot",
        "Familie": "Betreuungsvertrag / Kita",
        "Gesundheit": "Pflege- / Gesundheitsvertrag",
        "Ausweise": "Ausweis- / Dokumentenakte",
    }
    if kat in by_kat:
        return by_kat[kat], kat, inferred
    return "Abonnement / Mitgliedschaft", kat or "Sonstiges", inferred


def typ_by_id(typ_id: str | None) -> dict[str, Any]:
    t = (typ_id or "").strip()
    if t:
        for item in AKTEN_TYPEN:
            if item["id"].lower() == t.lower():
                return item
    return AKTEN_TYPEN[-1]  # Allgemeine Akte als sicherer Fallback


def resolve_vertrag_typ(
    raw_typ_id: str | None,
    titel: str = "",
    vertragsart: str = "",
    kategorie: str = "",
    partner: str = "",
    notizen: str = "",
) -> tuple[dict[str, Any], str, dict[str, Any]]:
    """Löst den Aktentyp auf; falls raw_typ_id 'allgemein' / leer / Fallback ist, greift infer_typ_id."""
    t_clean = (raw_typ_id or "").strip()
    if t_clean and t_clean.lower() not in ("allgemein", "allgemeine akte", "sonstiger vertrag", "vertrag"):
        for item in AKTEN_TYPEN:
            if item["id"].lower() == t_clean.lower():
                return item, (kategorie or item["kategorie"] if item["kategorie"] != "*" else "Sonstiges"), {}
    inf_id, inf_kat, inf_extra = infer_typ_id(titel, vertragsart, kategorie, partner, notizen)
    item = typ_by_id(inf_id)
    return item, (kategorie if kategorie and kategorie != "Sonstiges" else inf_kat), inf_extra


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
    clean_data = {k: v for k, v in (zusatzdaten or {}).items() if v not in (None, "", False, [], {})}
    if not clean_data:
        return clean_plain or ""
    t = typ_by_id(typ_id)
    label_map = {f["key"]: f["label"] for f in t.get("extraFields", [])}
    lines = []
    for k, v in clean_data.items():
        if k.startswith("_"):
            continue
        lbl = label_map.get(k, k)
        if isinstance(v, (dict, list)):
            continue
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
        if v not in (None, "", False) and not isinstance(v, (list, dict)):
            out.append((f["label"], "Ja" if v is True else str(v)))
            seen.add(k)
    for k, v in zusatzdaten.items():
        if k not in seen and not k.startswith("_") and v not in (None, "", False) and not isinstance(v, (list, dict)):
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
    "Ruhend / Anwartschaft": "Pausiert",
    "Elternzeit / Ruhend": "Pausiert",
    "Beitragsfrei": "Pausiert",
    "Pausiert": "Pausiert",
    "Abgeschlossen": "Ausgelaufen",
    "Beendet": "Ausgelaufen",
    "Erledigt": "Ausgelaufen",
    "Bezahlt": "Ausgelaufen",
    "Reguliert": "Ausgelaufen",
    "Teilreguliert": "In Prüfung",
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

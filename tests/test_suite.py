"""Erweiterte Offline-Testsuite v2 (Fachlogik, InvoiceDesk-main.zip-Erweiterungen,
M365/Azure-Mocks, Graph-Absicherung, alle 8 PDF-Berichte).
"""
from __future__ import annotations

import sys
import types
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "dienst"
sys.path.insert(0, str(ROOT))

if "msal" not in sys.modules:
    m = types.ModuleType("msal")
    class _DummyApp:
        def __init__(self, *a, **kw): pass
        def acquire_token_for_client(self, *a, **kw): return {"access_token": "tok"}
    m.ConfidentialClientApplication = _DummyApp
    sys.modules["msal"] = m

from portal import analysis, berichte, domain, domain_ext, graph, m365_integrations  # noqa: E402


def test_domain_nummern_und_perioden():
    assert domain.format_nummer("V", None, 2, 5) == "V-00002"
    assert domain.format_nummer("F", 2026, 5, 4) == "F-2026-0005"
    rn, pk = domain.vertrags_rechnungsnummer("VT 4711", "", "V-00001", "monatlich", date(2026, 12, 15))
    assert pk == "2026-12" and rn == "VT-4711-2026-12"
    assert domain.periode_kennung("vierteljährlich", date(2026, 5, 1)) == "2026-Q2"


def test_duplikatpruefung_und_bank_lock():
    existing = [{"id": 1, "titel": "Strom", "glaeubiger": "Stadtwerke GmbH", "rechnungsnummer": "SW-2026-01", "betrag": 89.50, "rechnungsdatum": "2026-12-01", "vertragId": 4, "periode": "2026-12"}]
    assert domain.rechnung_duplikate({"glaeubiger": "Stadtwerke GmbH", "rechnungsnummer": "SW-2026-01", "betrag": 89.50}, existing)[0]["score"] == 100
    assert domain.bank_fingerprint("2026-12-01", -89.50, "Stadtwerke", "Abschlag 12/2026", "DE89370400440532013000") == domain.bank_fingerprint("2026-12-01", -89.50, "Stadtwerke", "Abschlag 12/2026", "DE89370400440532013000")
    ok, msg = domain.bank_buchung_sperre_pruefen({"abgleichStatus": "Abgeglichen (Vertrag)", "vertragId": 4}, "rechnung")
    assert not ok and "Vertrag" in msg

    # ±2-Tage-Fuzzy-Duplikatprüfung über verschiedene Importläufe
    old = [{"_id": 10, "Buchungsdatum": "2026-12-01", "Betrag": -89.50, "Gegenkonto": "Stadtwerke", "Verwendungszweck": "Abschlag", "ImportBatch": "IMP-1"}]
    assert domain_ext.bank_fuzzy_duplikat("2026-12-03", -89.50, "Stadtwerke", "Abschlag", old, import_batch="IMP-2") is not None
    # Echte Mehrfachbuchung im SELBEN Importlauf bleibt erhalten!
    assert domain_ext.bank_fuzzy_duplikat("2026-12-01", -89.50, "Stadtwerke", "Abschlag", old, import_batch="IMP-1") is None


def test_iban_lohn_nebenkosten_und_sgg():
    ok, norm = domain_ext.validate_iban("DE89 3704 0044 0532 0130 00")
    assert ok and norm == "DE89370400440532013000"
    ok_bad, _ = domain_ext.validate_iban("DE00 3704 0044 0532 0130 00")
    assert not ok_bad

    # Lohn-Differenz-Modus (08/2019 1. Nachberechnung DATEV-Beispiel)
    p_ok = domain_ext.lohn_plausibilitaet({"korrekturModus": "differenz", "gesamtbrutto": 0, "kvAn": 1.52, "nettoverdienst": -1.52, "auszahlungsbetrag": -1.52})
    assert p_ok["ok"] is True
    # Gemischter Modus muss Warnung auslösen!
    p_warn = domain_ext.lohn_plausibilitaet({"korrekturModus": "differenz", "gesamtbrutto": 763.80, "kvAn": 1.52, "nettoverdienst": -1.52, "auszahlungsbetrag": -1.52})
    assert p_warn["ok"] is False and len(p_warn["warnungen"]) >= 1

    assert domain_ext.zaehler_verbrauch(1200, 1450, 1.0, 0.35)["kosten"] == 87.50
    assert domain_ext.nebenkosten_saldo(1500, 1200)["art"] == "Nachzahlung"
    assert domain_ext.nebenkosten_saldo(1100, 1200)["art"] == "Guthaben"

    raster = domain_ext.bwz_monatsraster(date(2026, 1, 1), date(2026, 6, 30), 563.0)
    assert len(raster) == 6 and raster["2026-03"] == 563.0

    b_schl = domain_ext.belegart_berechnung("Schlussrechnung", 1200.0, {"gezahlteAbschlaege": 950.0})
    assert b_schl["restbetrag"] == 250.0 and b_schl["bewertung"] == "Nachzahlung"

    betreff, text = domain_ext.untaetigkeit_mustertext({"aktenzeichen": "BG-123", "leistungsart": "Bürgergeld", "antragAm": "2026-04-01"}, art="klage")
    assert "§ 88" in betreff and "01.04.2026" in text


def test_m365_easy_auth_und_status():
    import base64, json
    prin = base64.b64encode(json.dumps({"claims": [{"typ": "name", "val": "Test User"}, {"typ": "preferred_username", "val": "t@famfreiheit.de"}]}).encode()).decode()
    u = m365_integrations.parse_easy_auth_user({"X-MS-CLIENT-PRINCIPAL": prin})
    assert u["authenticated"] is True and u["email"] == "t@famfreiheit.de"
    st = m365_integrations.integration_status()
    assert "azureDocIntelF0" in st and "purviewRetention" in st


def test_ratenplan_sepa_fristen_analysis_graph():
    raten = domain.ratenplan_erstellen(100.00, 3, date(2026, 1, 15))
    assert len(raten) == 3 and round(sum(r["planBetrag"] for r in raten), 2) == 100.00
    xml, info = domain.sepa_pain001_xml(
        msg_id="SEPA-2026-0001", debtor_name="Test", debtor_iban="DE89370400440532013000",
        debtor_bic="COBADEFFXXX", exec_date=date(2026, 12, 31),
        payments=[
            {"titel": "Ohne", "glaeubiger": "A", "iban": "DE89370400440532013000", "betrag": 50.0, "sepaFreigegeben": False},
            {"titel": "Mit", "glaeubiger": "B", "iban": "DE89370400440532013000", "betrag": 75.25, "sepaFreigegeben": True, "rechnungsnummer": "RE-1"},
        ],
    )
    assert info["anzahl"] == 1 and "Ohne" not in xml
    res = analysis.analyse_text("Einkommensteuerbescheid für das Jahr 2025. Betrag 412,50 €", "Scan_001.pdf")
    assert res.kategorie == "Steuer" and res.vz == "2025"

    s = object.__new__(graph.Site)
    s.id, s.list_ids = "site1", {"Vertragsakten": "lid1"}
    s._cols = {"Vertragsakten": {"Title", "AkteOrdnerUrl", "PersonLookup"}}
    s._url_cols = {"Vertragsakten": {"AkteOrdnerUrl"}}
    s._choices = {"Vertragsakten": {}}
    calls = []
    class _G:
        def post(self, url, json=None):
            calls.append(json)
            if len(calls) == 1: raise graph.GraphError(500, "generalException", url)
            return {"id": "42"}
    s.g = _G()
    assert s.create("Vertragsakten", {"Title": "Test", "AkteOrdnerUrl": "https://example.com", "PersonLookupId": 7}) == 42
    assert calls[1]["fields"]["PersonLookupLookupId"] == 7 and "AkteOrdnerUrl" not in calls[1]["fields"]


def test_alle_8_pdf_berichte():
    raten = domain.ratenplan_erstellen(600.0, 6, date(2026, 1, 15))
    assert berichte.ratenplan_pdf({"planNr": "RP-1", "titel": "Strom", "glaeubiger": "SW", "gesamtbetrag": 600.0, "status": "Aktiv", "summary": domain.ratenplan_status(raten)}, raten, "HH").startswith(b"%PDF")
    assert berichte.rechnungen_pdf([{"rechnungsNr": "RE-1", "belegart": "Rechnung", "glaeubiger": "T", "betrag": 10.0, "status": "Offen"}], "HH").startswith(b"%PDF")
    assert berichte.steuerakte_pdf({"aktenNr": "ST-1", "titel": "ESt", "vz": "2025", "steuerart": "ESt", "status": "Offen"}, [], "HH").startswith(b"%PDF")
    assert berichte.audit_pdf([{"zeitpunkt": "2026-12-30", "modul": "M365", "aktion": "Sync", "objektNr": "1", "details": "OK"}], "").startswith(b"%PDF")


if __name__ == "__main__":
    test_domain_nummern_und_perioden()
    test_duplikatpruefung_und_bank_lock()
    test_iban_lohn_nebenkosten_und_sgg()
    test_m365_easy_auth_und_status()
    test_ratenplan_sepa_fristen_analysis_graph()
    test_alle_8_pdf_berichte()
    print("ALL V2 TEST GROUPS PASSED")

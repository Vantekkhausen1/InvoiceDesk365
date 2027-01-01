"""Erweiterte Offline-Testsuite v3 (360°-CRUD, Vertragstyp-Inferenz & Fachanalyse,
29-Felder-Lohn, Versicherungen-Cockpit, § 556 BGB / BetrKV / § 35a Nebenkosten,
§ 62 SGB V Gesundheit, PROSOZ/COLIBRI/A2LL Fallakten, AO/EStG Steuerakten + Auto-Import).
"""
from __future__ import annotations

import asyncio
import json
import sys
import types
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "dienst"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

if "msal" not in sys.modules:
    m = types.ModuleType("msal")
    class _DummyApp:
        def __init__(self, *a, **kw): pass
        def acquire_token_for_client(self, *a, **kw): return {"access_token": "tok"}
    m.ConfidentialClientApplication = _DummyApp
    sys.modules["msal"] = m

if "fastapi" not in sys.modules:
    fa = types.ModuleType("fastapi")
    class _HTTPException(Exception):
        def __init__(self, status_code: int = 400, detail: str = ""):
            super().__init__(detail)
            self.status_code = status_code
            self.detail = detail
    class _Router:
        def __init__(self, *a, **kw): pass
        def _dec(self, *a, **kw): return lambda fn: fn
        get = post = patch = delete = middleware = _dec
        def include_router(self, *a, **kw): pass
        def mount(self, *a, **kw): pass
    class _ParamPlaceholder:
        def __init__(self, default=None): self.default = default
    fa.APIRouter = _Router
    fa.FastAPI = _Router
    fa.HTTPException = _HTTPException
    fa.Query = lambda default=None, **kw: _ParamPlaceholder(default)
    fa.Form = lambda default=None, **kw: default
    fa.File = lambda default=None, **kw: default
    fa.Request = object
    fa.UploadFile = object
    fa_resp = types.ModuleType("fastapi.responses")
    class _Resp:
        def __init__(self, content=b"", **kw): self.content = content
    fa_resp.FileResponse = fa_resp.HTMLResponse = fa_resp.Response = _Resp
    fa_stat = types.ModuleType("fastapi.staticfiles")
    fa_stat.StaticFiles = lambda **kw: None
    sys.modules["fastapi"] = fa
    sys.modules["fastapi.responses"] = fa_resp
    sys.modules["fastapi.staticfiles"] = fa_stat

from fake_site import FakeSite  # noqa: E402
from portal import aktentypen, analysis, berichte, domain, domain_ext, graph, m365_integrations, routes_ext, web  # noqa: E402


def test_domain_nummern_und_perioden():
    assert domain.format_nummer("V", None, 2, 5) == "V-00002"
    assert domain.format_nummer("F", 2026, 5, 4) == "F-2026-0005"
    rn, pk = domain.vertrags_rechnungsnummer("VT 4711", "", "V-00001", "monatlich", date(2026, 12, 15))
    assert pk == "2026-12" and rn == "VT-4711-2026-12"
    assert domain.periode_kennung("vierteljährlich", date(2026, 5, 1)) == "2026-Q2"


def test_duplikatpruefung_und_bank_lock():
    existing = [{"id": 1, "titel": "Strom", "glaeubiger": "Stadtwerke GmbH", "rechnungsnummer": "SW-2026-01", "betrag": 89.50, "rechnungsdatum": "2026-12-01", "vertragId": 4, "periode": "2026-12"}]
    assert domain.rechnung_duplikate({"glaeubiger": "Stadtwerke GmbH", "rechnungsnummer": "SW-2026-01", "betrag": 89.50}, existing)[0]["score"] == 100
    ok, msg = domain.bank_buchung_sperre_pruefen({"abgleichStatus": "Abgeglichen (Vertrag)", "vertragId": 4}, "rechnung")
    assert not ok and "Vertrag" in msg
    old = [{"_id": 10, "Buchungsdatum": "2026-12-01", "Betrag": -89.50, "Gegenkonto": "Stadtwerke", "Verwendungszweck": "Abschlag", "ImportBatch": "IMP-1"}]
    assert domain_ext.bank_fuzzy_duplikat("2026-12-03", -89.50, "Stadtwerke", "Abschlag", old, import_batch="IMP-2") is not None
    assert domain_ext.bank_fuzzy_duplikat("2026-12-01", -89.50, "Stadtwerke", "Abschlag", old, import_batch="IMP-1") is None


def test_vertragstyp_inferenz_und_fachanalyse():
    # Bestehender VM-Sync-Vertrag mit TypId="allgemein" wird sauber als Zahnzusatz-Versicherung erkannt
    typ, kat, extra = aktentypen.resolve_vertrag_typ("allgemein", titel="Zahnzusatzversicherung Komfort", partner="Allianz")
    assert typ["id"] == "Versicherung" and kat == "Versicherungen" and extra["versicherungszweig"] == "Zahnzusatz"

    typ_m, kat_m, _ = aktentypen.resolve_vertrag_typ("allgemein", titel="Wohnraummietvertrag Hauptstr. 4")
    assert typ_m["id"] == "Mietvertrag" and kat_m == "Wohnen"

    typ_e, _, extra_e = aktentypen.resolve_vertrag_typ("allgemein", titel="Erdgas Grundversorgung", partner="Stadtwerke")
    assert typ_e["id"] == "Strom / Gas / Energie" and extra_e["sparte"] == "Gas"

    # Mietvertrag-Fachanalyse (§ 558 BGB + § 551 BGB)
    mv = {
        "id": 1, "typId": "Mietvertrag", "titel": "Wohnung", "betrag": 890, "intervall": "monatlich",
        "beginn": "2023-01-01", "kuendigungsfristMonate": 3,
        "zusatzdaten": {"kaltmiete": 620, "nebenkosten": 150, "heizkosten": 120, "wohnflaeche": 62, "vorherigeKaltmiete": 580, "kaution": 2000},
    }
    fa = domain_ext.vertrag_fachanalyse(mv, today=date(2027, 1, 1))
    assert fa["spezifisch"]["quadratmeterpreisKalt"] == 10.0
    assert fa["spezifisch"]["bruttokaltmiete"] == 770.0
    assert fa["spezifisch"]["kautionUeberhoeht"] is True  # 2000 > 3 * 620 = 1860!


def test_nebenkosten_556_betrkv_und_gesundheit_62():
    nk = {
        "zeitraumVon": "2024-01-01", "zeitraumBis": "2024-12-31", "wohnflaeche": 65,
        "gesamtkosten": 2100.0, "vorauszahlungen": 1800.0, "ergebnis": 300.0,
        "fachdaten": {"zugangAm": "2026-02-10"},  # Nach dem 31.12.2025 -> verfristet!
        "positionen": [
            {"bezeichnung": "Heizung", "anteil": 1200, "anteil35a": 80, "umlagefaehig": True},
            {"bezeichnung": "Hausverwaltungskosten", "anteil": 250, "anteil35a": 0, "umlagefaehig": True},
            {"bezeichnung": "Treppenhausreinigung", "anteil": 650, "anteil35a": 650, "umlagefaehig": True},
        ],
    }
    pr = domain_ext.nebenkosten_pruefung(nk, vertrag={"zusatzdaten": {"wohnflaeche": 62}}, today=date(2027, 1, 1))
    assert pr["verfristet"] is True
    assert pr["summeNichtUmlagefaehig"] == 250.0
    assert pr["paragraph35aSumme"] == 730.0 and pr["paragraph35aSteuerabzug"] == 146.0

    # § 62 SGB V Belastungsgrenze Chroniker (1%)
    bg = domain_ext.gesundheit_belastungsgrenze(
        [{"datum": "2026-05-10", "kosten": 0, "zuzahlung": 280.0, "fachdaten": {}}],
        jahresbrutto=30000.0, chronisch=True, verheiratet=True, kinder_anzahl=1, jahr="2026",
    )
    # 30000 - 6741 - 9600 = 13659 -> 1% = 136.59 € -> Zuzahlung 280 € überschreitet Grenze!
    assert bg["belastungsgrenze"] == 136.59 and bg["befreiungMoeglich"] is True
    assert bg["erstattungsanspruchKasse"] == 143.41


def test_prosoz_a2ll_fallakte_und_freibetrag():
    # § 11b SGB II Freibetrag bei 900 € Brutto / 740 € Netto ohne Kind:
    # 100 Grund + 20%*(520-100)=84 + 30%*(900-520)=114 => 298 € Freibetrag -> 442 € anrechenbar
    fb = domain_ext.sgb2_freibetrag_rechner(900.0, 740.0, hat_minderjaehriges_kind=False)
    assert fb["freibetragGesamt"] == 298.0 and fb["anrechenbaresEinkommen"] == 442.0

    mb = domain_ext.sgb2_mehrbedarf_rechner(563.0, warmwasser_dezentral=True, alleinerziehend_prozent=12)
    assert mb["summeMehrbedarfe"] > 80.0

    akte = {
        "id": 1, "rechtsgebiet": "SGB II", "bwzVon": "2026-07-01", "bwzBis": "2027-01-31", "betragMonat": 950.0,
        "fachdaten": {"kdu": {"kaltmiete": 520, "nebenkosten": 130, "heizkosten": 110, "anerkanntGesamt": 680, "warmwasserDezentral": True}},
    }
    bogen = domain_ext.fallakte_berechnungsbogen(akte, [], [{"betragMonat": 950.0, "bwzVon": "2026-07-01", "bwzBis": "2027-01-31", "vorlaeufig": True, "titel": "Vorl. Bescheid"}], [], today=date(2027, 1, 1))
    assert bogen["kdu"]["kduLueckeMonat"] == 80.0
    assert bogen["wbaWarnung"] is True
    assert len(bogen["pruefhinweise"]) >= 3


def test_ao_estg_auswertung_und_endpunkte():
    # § 33 Abs. 3 EStG Stufen-Zumutbarkeit (Einzel, 0 Kinder, GdE 40.000 €):
    # 15340 * 5% (767.00) + (40000 - 15340) * 6% (1479.60) = 2246.60 €
    zb = domain_ext.zumutbare_belastung_33_estg(40000.0, zusammenveranlagung=False, kinder_anzahl=0)
    assert zb == 2246.60

    # End-to-End Integration mit FakeSite über web.py & routes_ext.py
    fake = FakeSite()
    web._SITE_HOLDER["site"] = fake
    web._invalidate()

    # 1. Person, Arbeitsvertrag, Versicherungspolice, Mietvertrag, Lohn, Abwesenheit, Gesundheit, NK & Steuerakte anlegen
    pid = fake.create("Personen_Haushalte", {"Title": "Max Testperson", "Rolle": "Hauptperson", "Aktiv": True})
    vid_arb = fake.create("Vertragsakten", {
        "Title": "Arbeitsvertrag IT GmbH", "AktenNr": "V-0001", "Kategorie": "Einkommen", "TypId": "Arbeitsvertrag",
        "Partner": "IT GmbH", "Status": "Aktiv", "Betrag": 3500.0, "PersonLookupId": pid,
        "Notizen": aktentypen.encode_notizen("", {"bruttoMonat": 3500, "urlaubstage": 30, "entfernungKm": 22}, "Arbeitsvertrag"),
    })
    vid_ins = fake.create("Vertragsakten", {
        "Title": "Privathaftpflicht Komfort", "AktenNr": "V-0002", "Kategorie": "Versicherungen", "TypId": "allgemein",
        "Partner": "HUK-COBURG", "Status": "Aktiv", "Betrag": 7.50, "Intervall": "monatlich", "PersonLookupId": pid,
    })
    vid_miet = fake.create("Vertragsakten", {
        "Title": "Mietvertrag Hauptwohnung", "AktenNr": "V-0003", "Kategorie": "Wohnen", "TypId": "Mietvertrag",
        "Partner": "Wohnbau AG", "Status": "Aktiv", "Betrag": 850.0, "Intervall": "monatlich", "PersonLookupId": pid,
        "Notizen": aktentypen.encode_notizen("", {"kaltmiete": 580, "nebenkosten": 150, "heizkosten": 120, "wohnflaeche": 68}, "Mietvertrag"),
    })

    # Lohn ohne explizites vertragId -> muss automatisch mit Arbeitsvertrag V-0001 verknüpft werden!
    fake.create("Lohnabrechnungen", {
        "Title": "Lohn 2026-06", "Monat": "2026-06", "Arbeitgeber": "IT GmbH",
        "Gesamtbrutto": 3500.0, "Lohnsteuer": 480.0, "KvAn": 290.0, "PvAn": 60.0, "RvAn": 325.0, "AvAn": 45.0,
        "Nettoverdienst": 2300.0, "Auszahlungsbetrag": 2300.0, "PersonLookupId": pid,
        "Notizen": domain_ext.encode_fach_notizen("", {"grundgehalt": 3500.0, "steuerklasse": "I"}),
    })
    fake.create("Abwesenheiten", {
        "Title": "Homeoffice Juni", "Art": "Homeoffice", "Status": "Genommen", "Von": "2026-06-01T12:00:00Z", "Bis": "2026-06-30T12:00:00Z", "Tage": 12, "PersonLookupId": pid,
    })
    fake.create("Gesundheit", {
        "Title": "Zahnbehandlung", "Art": "Zahnarztrechnung", "Datum": "2026-04-12T12:00:00Z", "Kosten": 600.0, "Zuzahlung": 0.0,
        "PersonLookupId": pid, "Notizen": domain_ext.encode_fach_notizen("", {"erstattetZusatz": 420.0, "steuerRelevant": True}),
    })
    fake.create("Nebenkostenabrechnungen", {
        "Title": "BK 2026", "ZeitraumVon": "2026-01-01T12:00:00Z", "ZeitraumBis": "2026-12-31T12:00:00Z",
        "Gesamtkosten": 1950.0, "Vorauszahlungen": 1800.0, "Ergebnis": 150.0, "PersonLookupId": pid,
        "PositionenJson": json.dumps([{"bezeichnung": "Schornsteinfeger & Hauswart", "anteil": 320, "anteil35a": 280, "umlagefaehig": True}]),
    })
    sid = fake.create("Steuerakten", {
        "Title": "ESt VZ 2026", "AktenNr": "ST-0001", "VZ": "2026", "Steuerart": "Einkommensteuer",
        "Finanzamt": "FA Musterstadt", "Steuernummer": "12/345/67890", "Status": "In Vorbereitung", "PersonLookupId": pid,
    })
    lid = fake.create("Leistungsakten", {
        "Title": "Wohngeld / Aufstockung", "AktenNr": "F-2026-0001", "Rechtsgebiet": "SGB II", "Leistungsart": "Bürgergeld",
        "Behoerde": "Jobcenter", "Aktenzeichen": "BG-9988", "Status": "Bewilligt", "BetragMonat": 420.0, "PersonLookupId": pid,
    })
    web._invalidate()

    # Prüfe Lohn-Auto-Verknüpfung & 29-Felder-Serialisierung
    lohn_list = routes_ext.api_lohn_list(person_id=pid)
    assert len(lohn_list) == 1 and lohn_list[0]["vertragId"] == vid_arb and lohn_list[0]["steuerklasse"] == "I"

    # Prüfe Versicherungs-Cockpit (inkl. Typ-Inferenz von vid_ins!)
    ins_cockpit = routes_ext.api_versicherungen_cockpit(person_id=pid)
    assert ins_cockpit["kpis"]["aktivePolicen"] == 1
    assert any(m["saeule"] == "Privathaftpflicht" and m["abgedeckt"] for m in ins_cockpit["bedarfsmatrix"])

    # Prüfe Vertrags-Fachanalyse für Arbeitsvertrag & Mietvertrag
    fa_arb = routes_ext.api_vertrag_fachanalyse(vid_arb)
    assert fa_arb["analyse"]["spezifisch"]["ytdBrutto"] == 3500.0
    assert fa_arb["analyse"]["spezifisch"]["homeofficeTage"] == 12
    fa_miet = routes_ext.api_vertrag_fachanalyse(vid_miet)
    assert fa_miet["analyse"]["spezifisch"]["verknuepfteNebenkosten"] == 1

    # Prüfe Fallakten-Arbeitsplatz
    la_wp = routes_ext.api_leistung_arbeitsplatz(lid)
    assert la_wp["berechnungsbogen"]["kdu"]["bruttokaltmiete"] == 730.0  # automatisch aus einzigem Mietvertrag übernommen!

    # Prüfe 1-Klick Steuer-Auto-Import & ESt-Auswertung
    imp = routes_ext.api_steuer_auto_import(sid)
    assert imp["created"] >= 5
    # Idempotenz prüfen: zweiter Aufruf aktualisiert nur, legt keine Duplikate an!
    imp2 = routes_ext.api_steuer_auto_import(sid)
    assert imp2["created"] == 0 and imp2["updated"] == imp["created"]

    st_wp = routes_ext.api_steuer_arbeitsplatz(sid)
    assert st_wp["auswertung"]["bruttoArbeitslohn"] == 3500.0
    assert st_wp["auswertung"]["agbErfasst"] == 180.0  # 600 - 420 erstattet = 180 Eigenanteil!
    assert st_wp["auswertung"]["paragraph35aAufwand"] == 280.0

    # Prüfe DELETE-Endpunkt
    routes_ext.api_lohn_delete(lohn_list[0]["id"])
    assert len(routes_ext.api_lohn_list(person_id=pid)) == 0


def test_m365_und_pdf_berichte():
    import base64
    prin = base64.b64encode(json.dumps({"claims": [{"typ": "name", "val": "Test User"}, {"typ": "preferred_username", "val": "t@famfreiheit.de"}]}).encode()).decode()
    u = m365_integrations.parse_easy_auth_user({"X-MS-CLIENT-PRINCIPAL": prin})
    assert u["authenticated"] is True
    raten = domain.ratenplan_erstellen(600.0, 6, date(2026, 1, 15))
    assert berichte.ratenplan_pdf({"planNr": "RP-1", "titel": "Strom", "glaeubiger": "SW", "gesamtbetrag": 600.0, "status": "Aktiv", "summary": domain.ratenplan_status(raten)}, raten, "HH").startswith(b"%PDF")
    assert berichte.rechnungen_pdf([{"rechnungsNr": "RE-1", "belegart": "Rechnung", "glaeubiger": "T", "betrag": 10.0, "status": "Offen"}], "HH").startswith(b"%PDF")


def test_eakte_endpunkte_und_paginierung():
    import asyncio
    fake = FakeSite()
    web._SITE_HOLDER["site"] = fake
    pid = fake.create("Personen_Haushalte", {"Title": "Erika Akte", "Typ": "Person", "Rolle": "Hauptperson", "Aktiv": True})
    vid = fake.create("Vertragsakten", {
        "Title": "Mietvertrag Hauptstr. 5", "AktenNr": "V-00099", "TypId": "Mietvertrag",
        "Status": "Aktiv", "Betrag": 850.0, "PersonLookupId": pid,
    })
    web._invalidate()

    class _DummyUpload:
        def __init__(self, filename: str, data: bytes):
            self.filename = filename
            self._data = data
        async def read(self):
            return self._data

    class _DummyReq:
        def __init__(self, payload: dict):
            self._payload = payload
        async def json(self):
            return self._payload

    up_res = asyncio.run(routes_ext.api_eakte_upload(
        "vertraege", vid,
        files=[
            _DummyUpload("Mietvertrag_Original.pdf", b"%PDF-1.4 demo 1"),
            _DummyUpload("Uebergabeprotokoll_Wohnung.pdf", b"%PDF-1.4 demo 2"),
        ],
        register="01 Hauptvertrag & Nachträge",
        dokumentart="Originalvertrag",
        datum="2026-05-01",
        notiz="Unterschriebenes Exemplar",
    ))
    assert up_res["ok"] is True and len(up_res["uploaded"]) == 2
    # Dateinamen dürfen niemals umbenannt werden!
    assert up_res["uploaded"][0]["name"] == "Mietvertrag_Original.pdf"

    vm_res = asyncio.run(routes_ext.api_eakte_vermerk(
        "vertraege", vid,
        _DummyReq({"titel": "Telefonat Hausverwaltung", "kanal": "Telefonnotiz", "inhalt": "Kautionssparbuch bestätigt."}),
    ))
    assert vm_res["ok"] is True and vm_res["svNr"].startswith("AV-")

    det = routes_ext.api_eakte_detail("vertraege", vid)
    assert len(det["blaetter"]) == 2
    assert {b["blattNr"] for b in det["blaetter"]} == {"Bl. 001", "Bl. 002"}
    assert len(det["vermerke"]) == 1 and "Kautionssparbuch" in det["vermerke"][0]["inhalt"]

    baum = routes_ext.api_eakte_baum(person_id=pid)
    assert baum["gesamtAkten"] >= 1 and baum["gesamtBlaetter"] == 2

    routes_ext.api_eakte_datei_delete(up_res["uploaded"][0]["driveItemId"])
    det2 = routes_ext.api_eakte_detail("vertraege", vid)
    assert len(det2["blaetter"]) == 1 and det2["blaetter"][0]["blattNr"] == "Bl. 001"


if __name__ == "__main__":
    test_domain_nummern_und_perioden()
    test_duplikatpruefung_und_bank_lock()
    test_vertragstyp_inferenz_und_fachanalyse()
    test_nebenkosten_556_betrkv_und_gesundheit_62()
    test_prosoz_a2ll_fallakte_und_freibetrag()
    test_ao_estg_auswertung_und_endpunkte()
    test_m365_und_pdf_berichte()
    test_eakte_endpunkte_und_paginierung()
    print("ALL V4 TEST GROUPS PASSED")


"""Erweiterungs-Router für alle zusätzlichen InvoiceDesk-/Leistungsakten-Module
(aus InvoiceDesk-main.zip: 70 + 40 Modelle) sowie M365 Business Premium & Azure Free Tier.
"""
from __future__ import annotations

import json
import os
from datetime import date, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request

from . import domain, domain_ext, m365_integrations
from .graph import gdate

router = APIRouter()


def _deps():
    """Vermeidet zyklische Importe beim Laden von web.py."""
    from . import web
    return web


def _json_load(raw: Any, fallback: Any):
    if isinstance(raw, (list, dict)):
        return raw
    try:
        return json.loads(str(raw or ""))
    except ValueError:
        return fallback


def _match_p(row: dict, person_id: int, w) -> bool:
    return True if not person_id else w._lid(row, "Person") == person_id


# ---------------------------------------------------------------------------
# Auth (Entra ID Easy Auth), M365-Status & Globale Datensuche (Strg+K)
# ---------------------------------------------------------------------------
@router.get("/api/auth/me")
def api_auth_me(request: Request):
    return m365_integrations.parse_easy_auth_user(dict(request.headers))


@router.get("/api/m365/status")
def api_m365_status():
    return m365_integrations.integration_status()


@router.post("/api/m365/mail-import")
def api_m365_mail_import():
    w = _deps()
    mb = os.environ.get("M365_MAILBOX", "").strip()
    if not mb:
        raise HTTPException(status_code=400, detail="M365_MAILBOX ist nicht konfiguriert.")
    try:
        res = m365_integrations.import_outlook_attachments(w.get_site(), mb)
        w._invalidate("Ablage")
        w._audit("Outlook-Import", "M365", "Posteingang", mb, f"{res['importedFiles']} Anhang/Anhänge übernommen")
        return res
    except Exception as exc:  # noqa: BLE001
        w._handle_graph_err(exc, "Outlook-Mailimport fehlgeschlagen")


@router.post("/api/m365/kalender-sync")
def api_m365_kalender_sync(person_id: int = Query(0, alias="personId")):
    w = _deps()
    mb = os.environ.get("M365_MAILBOX", "").strip()
    if not mb:
        raise HTTPException(status_code=400, detail="M365_MAILBOX ist nicht konfiguriert.")
    try:
        pmap = w._person_map()
        fristen = [w._ser_frist(r, pmap) for r in w._items("Fristen_Aufgaben") if _match_p(r, person_id, w)]
        res = m365_integrations.sync_outlook_calendar(w.get_site(), mb, fristen)
        w._audit("Kalender-Sync", "M365", "Outlook", res["calendar"], f"{res['createdEvents']} Termin(e) angelegt")
        return res
    except Exception as exc:  # noqa: BLE001
        w._handle_graph_err(exc, "Outlook-Kalender-Sync fehlgeschlagen")


@router.post("/api/m365/todo-sync")
def api_m365_todo_sync(person_id: int = Query(0, alias="personId")):
    w = _deps()
    mb = os.environ.get("M365_MAILBOX", "").strip()
    if not mb:
        raise HTTPException(status_code=400, detail="M365_MAILBOX ist nicht konfiguriert.")
    try:
        pmap = w._person_map()
        fristen = [w._ser_frist(r, pmap) for r in w._items("Fristen_Aufgaben") if _match_p(r, person_id, w)]
        res = m365_integrations.sync_microsoft_todo(w.get_site(), mb, fristen)
        w._audit("ToDo-Sync", "M365", "Microsoft To Do", res["todoList"], f"{res['createdTasks']} Aufgabe(n) angelegt")
        return res
    except Exception as exc:  # noqa: BLE001
        w._handle_graph_err(exc, "Microsoft-To-Do-Sync fehlgeschlagen")


@router.post("/api/m365/teams-notify")
async def api_m365_teams_notify(request: Request):
    w = _deps()
    body = await request.json()
    ok = m365_integrations.send_teams_alert(
        str(body.get("title") or "InvoiceDesk & Leistungsakten – Hinweis"),
        [(str(k), str(v)) for k, v in (body.get("facts") or [])],
        str(body.get("summary") or ""),
    )
    if not ok:
        raise HTTPException(status_code=400, detail="TEAMS_WEBHOOK_URL nicht konfiguriert oder Versand fehlgeschlagen.")
    w._audit("Teams-Alert", "M365", "Teams", "Webhook", str(body.get("title") or ""))
    return {"ok": True}


@router.post("/api/iban/validate")
async def api_iban_validate(request: Request):
    body = await request.json()
    ok, res = domain_ext.validate_iban(str(body.get("iban") or ""))
    return {"valid": ok, "normalized": res if ok else "", "message": "" if ok else res}


@router.post("/api/bescheide/monatsraster")
async def api_bescheide_monatsraster(request: Request):
    body = await request.json()
    von = date.fromisoformat(str(body["bwzVon"])[:10])
    bis = date.fromisoformat(str(body["bwzBis"])[:10])
    betrag = domain.parse_euro(body.get("betragMonat")) or 0.0
    return domain_ext.bwz_monatsraster(von, bis, betrag)


@router.post("/api/leistungen/{akte_id}/untaetigkeit-entwurf")
def api_untaetigkeit_entwurf(akte_id: int, art: str = Query("sachstand")):
    w = _deps()
    pmap, bmap = w._person_map(), w._beteiligte_map()
    row = next((r for r in w._items("Leistungsakten") if r["_id"] == akte_id), None)
    if not row:
        raise HTTPException(status_code=404, detail="Leistungsakte nicht gefunden.")
    akte = w._ser_leistung(row, pmap, bmap)
    betreff, text = domain_ext.untaetigkeit_mustertext(akte, art=art)
    return {"betreff": betreff, "text": text, "empfaenger": akte["behoerde"], "aktenzeichen": akte["aktenzeichen"]}


@router.get("/api/suche")
def api_globale_suche(q: str = Query(""), person_id: int = Query(0, alias="personId")):
    """Globale Datensuche für Strg+K über alle Kern- & Zusatzregister."""
    ql = q.strip().lower()
    if len(ql) < 2:
        return []
    w = _deps()
    hits: list[dict[str, Any]] = []

    def _scan(list_name: str, route: str, label: str, id_fields: tuple[str, ...]):
        for r in w._items(list_name):
            if person_id and not _match_p(r, person_id, w):
                continue
            blob = " ".join(str(r.get(f) or "") for f in ("Title", *id_fields)).lower()
            if ql in blob:
                nr = next((str(r.get(f) or "") for f in id_fields if r.get(f)), "")
                hits.append({
                    "id": f"{list_name}-{r['_id']}",
                    "modul": label,
                    "route": route,
                    "titel": str(r.get("Title") or nr),
                    "hint": nr,
                })
                if len(hits) >= 40:
                    return

    _scan("Rechnungen", "rechnungen", "Rechnung", ("RechnungsNr", "Glaeubiger", "Rechnungsnummer"))
    _scan("Vertragsakten", "vertraege", "Vertragsakte", ("AktenNr", "Partner", "Vertragsnummer"))
    _scan("Leistungsakten", "leistungen", "Leistungsakte", ("AktenNr", "Behoerde", "Aktenzeichen"))
    _scan("Steuerakten", "steuer", "Steuerakte", ("AktenNr", "VZ", "Steuernummer"))
    _scan("Beteiligte_Kontakte", "beteiligte", "Kontakt", ("Art", "Kundennummer", "Aktenzeichen"))
    _scan("Lohnabrechnungen", "lohn", "Lohn", ("Monat", "Arbeitgeber"))
    _scan("Kredite", "kredite", "Kredit", ("Vertragsnummer", "Glaeubiger"))
    _scan("Inventar", "inventar", "Inventar", ("InventarNr", "Seriennummer", "Standort"))
    return hits[:30]


# ---------------------------------------------------------------------------
# Lohnabrechnungen & Nachberechnungen (DATEV-Modi + Plausibilitätsprüfung)
# ---------------------------------------------------------------------------
@router.get("/api/lohn")
def api_lohn_list(person_id: int = Query(0, alias="personId")):
    w = _deps()
    rows = []
    for r in w._items("Lohnabrechnungen"):
        if not _match_p(r, person_id, w):
            continue
        item = {
            "id": r["_id"], "titel": str(r.get("Title") or ""), "monat": str(r.get("Monat") or ""),
            "art": str(r.get("Art") or "Erst-Abrechnung"), "korrekturModus": str(r.get("KorrekturModus") or "normal"),
            "arbeitgeber": str(r.get("Arbeitgeber") or ""), "ausgezahltAm": w._iso_date(r.get("AusgezahltAm")),
            "gesamtbrutto": w._num(r.get("Gesamtbrutto")) or 0.0, "steuerbrutto": w._num(r.get("Steuerbrutto")) or 0.0,
            "svBrutto": w._num(r.get("SvBrutto")) or 0.0, "lohnsteuer": w._num(r.get("Lohnsteuer")) or 0.0,
            "soli": w._num(r.get("Soli")) or 0.0, "kirchensteuer": w._num(r.get("Kirchensteuer")) or 0.0,
            "kvAn": w._num(r.get("KvAn")) or 0.0, "pvAn": w._num(r.get("PvAn")) or 0.0,
            "rvAn": w._num(r.get("RvAn")) or 0.0, "avAn": w._num(r.get("AvAn")) or 0.0,
            "nettoverdienst": w._num(r.get("Nettoverdienst")) or 0.0,
            "sonstigeAbzuege": w._num(r.get("SonstigeAbzuege")) or 0.0,
            "auszahlungsbetrag": w._num(r.get("Auszahlungsbetrag")) or 0.0,
            "gleitzeitSaldo": w._num(r.get("GleitzeitSaldo")) or 0.0,
            "vertragId": w._lid(r, "Vertrag"), "personId": w._lid(r, "Person"),
            "notizen": str(r.get("Notizen") or ""),
        }
        item["plausibilitaet"] = domain_ext.lohn_plausibilitaet(item)
        rows.append(item)
    rows.sort(key=lambda x: x["monat"], reverse=True)
    return rows


@router.post("/api/lohn/pruefen")
async def api_lohn_pruefen(request: Request):
    return domain_ext.lohn_plausibilitaet(await request.json())


@router.post("/api/lohn")
async def api_lohn_create(request: Request):
    w = _deps()
    body = await request.json()
    plaus = domain_ext.lohn_plausibilitaet(body)
    fields: dict[str, Any] = {
        "Title": str(body.get("titel") or f"Lohn {body.get('monat') or ''}")[:250],
        "Monat": str(body.get("monat") or "")[:7],
        "Art": str(body.get("art") or "Erst-Abrechnung"),
        "KorrekturModus": str(body.get("korrekturModus") or "normal"),
        "Arbeitgeber": str(body.get("arbeitgeber") or ""),
        "AusgezahltAm": w._gdate_str(body.get("ausgezahltAm")),
        "Notizen": str(body.get("notizen") or ""),
    }
    for k, col in {
        "gesamtbrutto": "Gesamtbrutto", "steuerbrutto": "Steuerbrutto", "svBrutto": "SvBrutto",
        "lohnsteuer": "Lohnsteuer", "soli": "Soli", "kirchensteuer": "Kirchensteuer",
        "kvAn": "KvAn", "pvAn": "PvAn", "rvAn": "RvAn", "avAn": "AvAn",
        "nettoverdienst": "Nettoverdienst", "sonstigeAbzuege": "SonstigeAbzuege",
        "auszahlungsbetrag": "Auszahlungsbetrag", "gleitzeitSaldo": "GleitzeitSaldo",
    }.items():
        fields[col] = domain.parse_euro(body.get(k)) or 0.0
    if body.get("personId"):
        fields["PersonLookupId"] = int(body["personId"])
    if body.get("vertragId"):
        fields["VertragLookupId"] = int(body["vertragId"])
    nid = w.get_site().create("Lohnabrechnungen", fields)
    w._invalidate("Lohnabrechnungen")
    w._audit("Angelegt", "InvoiceDesk", "Lohnabrechnung", fields["Monat"], fields["Title"])
    return {"id": nid, "plausibilitaet": plaus}


# ---------------------------------------------------------------------------
# Generische Helfer für weitere erfasste Fachregister (CRUD mit Personenfilter)
# ---------------------------------------------------------------------------
def _register_simple(path: str, sp_list: str, modul: str, extra_map: dict[str, str], date_keys: set[str] = set(), num_keys: set[str] = set(), json_keys: set[str] = set()):
    @router.get(f"/api/{path}")
    def _list(person_id: int = Query(0, alias="personId")):
        w = _deps()
        out = []
        for r in w._items(sp_list):
            if not _match_p(r, person_id, w):
                continue
            item: dict[str, Any] = {"id": r["_id"], "titel": str(r.get("Title") or ""), "personId": w._lid(r, "Person")}
            for jk, col in extra_map.items():
                if jk in date_keys:
                    item[jk] = w._iso_date(r.get(col))
                elif jk in num_keys:
                    item[jk] = w._num(r.get(col))
                elif jk in json_keys:
                    item[jk] = _json_load(r.get(col), [])
                else:
                    item[jk] = str(r.get(col) or "")
            out.append(item)
        return out

    @router.post(f"/api/{path}")
    async def _create(request: Request):
        w = _deps()
        body = await request.json()
        fields: dict[str, Any] = {"Title": str(body.get("titel") or modul)[:250]}
        for jk, col in extra_map.items():
            if jk not in body:
                continue
            if jk in date_keys:
                fields[col] = w._gdate_str(body[jk])
            elif jk in num_keys:
                fields[col] = domain.parse_euro(body[jk])
            elif jk in json_keys:
                fields[col] = json.dumps(body[jk] or [], ensure_ascii=False)
            else:
                fields[col] = str(body[jk] or "")
        if body.get("personId"):
            fields["PersonLookupId"] = int(body["personId"])
        if body.get("vertragId"):
            fields["VertragLookupId"] = int(body["vertragId"])
        if body.get("leistungsakteId"):
            fields["LeistungsakteLookupId"] = int(body["leistungsakteId"])
        if body.get("steuerakteId"):
            fields["SteuerakteLookupId"] = int(body["steuerakteId"])
        nid = w.get_site().create(sp_list, fields)
        w._invalidate(sp_list)
        w._audit("Angelegt", modul, sp_list, f"#{nid}", fields["Title"])
        return {"id": nid}


_register_simple("abwesenheiten", "Abwesenheiten", "InvoiceDesk", {
    "art": "Art", "status": "Status", "von": "Von", "bis": "Bis", "tage": "Tage", "attest": "Attest", "notizen": "Notizen",
}, date_keys={"von", "bis"}, num_keys={"tage"})

_register_simple("kredite", "Kredite", "InvoiceDesk", {
    "art": "Art", "glaeubiger": "Glaeubiger", "vertragsnummer": "Vertragsnummer", "urspruenglich": "Urspruenglich",
    "restschuld": "Restschuld", "zinssatz": "Zinssatz", "monatsrate": "Monatsrate", "beginn": "Beginn",
    "zinsbindungBis": "ZinsbindungBis", "status": "Status", "sondertilgungen": "SondertilgungenJson", "notizen": "Notizen",
}, date_keys={"beginn", "zinsbindungBis"}, num_keys={"urspruenglich", "restschuld", "zinssatz", "monatsrate"}, json_keys={"sondertilgungen"})

_register_simple("schaeden", "Versicherungen_Schaeden", "InvoiceDesk", {
    "schadensNr": "SchadensNr", "art": "Art", "status": "Status", "versicherer": "Versicherer", "aktenzeichen": "Aktenzeichen",
    "schadensdatum": "Schadensdatum", "eingereichtAm": "EingereichtAm", "gefordert": "Gefordert", "bewilligt": "Bewilligt",
    "ausgezahlt": "Ausgezahlt", "selbstbeteiligung": "Selbstbeteiligung", "notizen": "Notizen",
}, date_keys={"schadensdatum", "eingereichtAm"}, num_keys={"gefordert", "bewilligt", "ausgezahlt", "selbstbeteiligung"})

_register_simple("gesundheit", "Gesundheit", "InvoiceDesk", {
    "art": "Art", "arzt": "Arzt", "fachrichtung": "Fachrichtung", "datum": "Datum", "gueltigBis": "GueltigBis",
    "wiedervorlage": "Wiedervorlage", "diagnose": "Diagnose", "icd": "ICD", "kosten": "Kosten", "zuzahlung": "Zuzahlung", "notizen": "Notizen",
}, date_keys={"datum", "gueltigBis", "wiedervorlage"}, num_keys={"kosten", "zuzahlung"})

_register_simple("zaehler", "Zaehler", "InvoiceDesk", {
    "zaehlernummer": "Zaehlernummer", "medium": "Medium", "einheit": "Einheit", "raum": "Raum",
    "arbeitspreis": "Arbeitspreis", "grundpreisMonat": "GrundpreisMonat", "abschlag": "Abschlag",
    "ablesungen": "AblesungenJson", "notizen": "Notizen",
}, num_keys={"arbeitspreis", "grundpreisMonat", "abschlag"}, json_keys={"ablesungen"})

_register_simple("nebenkosten", "Nebenkostenabrechnungen", "InvoiceDesk", {
    "zeitraumVon": "ZeitraumVon", "zeitraumBis": "ZeitraumBis", "wohnflaeche": "Wohnflaeche",
    "gesamtkosten": "Gesamtkosten", "vorauszahlungen": "Vorauszahlungen", "ergebnis": "Ergebnis",
    "neuerAbschlag": "NeuerAbschlag", "status": "Status", "positionen": "PositionenJson", "notizen": "Notizen",
}, date_keys={"zeitraumVon", "zeitraumBis"}, num_keys={"wohnflaeche", "gesamtkosten", "vorauszahlungen", "ergebnis", "neuerAbschlag"}, json_keys={"positionen"})

_register_simple("inventar", "Inventar", "InvoiceDesk", {
    "inventarNr": "InventarNr", "kategorie": "Kategorie", "standort": "Standort", "hersteller": "Hersteller",
    "modell": "Modell", "seriennummer": "Seriennummer", "kaufdatum": "Kaufdatum", "kaufpreis": "Kaufpreis",
    "garantieBis": "GarantieBis", "wiederbeschaffung": "Wiederbeschaffung", "status": "Status", "notizen": "Notizen",
}, date_keys={"kaufdatum", "garantieBis"}, num_keys={"kaufpreis", "wiederbeschaffung"})

_register_simple("budgets", "Budgets_Kostenstellen", "InvoiceDesk", {
    "typ": "Typ", "jahr": "Jahr", "monat": "Monat", "kostenstelle": "Kostenstelle", "kategorie": "Kategorie",
    "sollBetrag": "SollBetrag", "istBetrag": "IstBetrag", "intervall": "Intervall", "notizen": "Notizen",
}, num_keys={"jahr", "monat", "sollBetrag", "istBetrag"})

_register_simple("bg-mitglieder", "BG_Mitglieder", "Leistungsakten", {
    "rolle": "Rolle", "geburtsdatum": "Geburtsdatum", "eintritt": "Eintritt", "austritt": "Austritt",
    "brutto": "Brutto", "netto": "Netto", "sonstEinkommen": "SonstEinkommen", "mehrbedarf": "Mehrbedarf",
    "kindergeld": "Kindergeld", "notizen": "Notizen",
}, date_keys={"geburtsdatum", "eintritt", "austritt"}, num_keys={"brutto", "netto", "sonstEinkommen", "mehrbedarf"})

_register_simple("checkliste", "Checkliste_Mitwirkung", "Leistungsakten", {
    "gruppe": "Gruppe", "pflicht": "Pflicht", "status": "Status", "eingereichtAm": "EingereichtAm", "notizen": "Notizen",
}, date_keys={"eingereichtAm"})

_register_simple("anhoerungen-sanktionen", "Anhoerungen_Sanktionen", "Leistungsakten", {
    "typ": "Typ", "status": "Status", "datum": "Datum", "fristBis": "FristBis", "prozent": "Prozent",
    "betrag": "Betrag", "notizen": "Notizen",
}, date_keys={"datum", "fristBis"}, num_keys={"prozent", "betrag"})

_register_simple("steuer-vorgaenge", "Steuer_Vorgaenge", "Steuerakten", {
    "typ": "Typ", "vz": "VZ", "bereich": "Bereich", "datum": "Datum", "betrag": "Betrag",
    "quelle": "Quelle", "status": "Status", "details": "DetailsJson", "notizen": "Notizen",
}, date_keys={"datum"}, num_keys={"betrag"}, json_keys={"details"})

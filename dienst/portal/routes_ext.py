"""Erweiterungs-Router für alle Fachmodule, 360°-Detail-/Bearbeitungs-/Lösch-Endpunkte,
Vertrags-Verknüpfung, Versicherungs-Cockpit, PROSOZ/COLIBRI/A2LL-Fallakten und AO/EStG-Steuerakten.
"""
from __future__ import annotations

import json
import os
import re
from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile

from . import aktentypen, domain, domain_ext, m365_integrations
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


def _norm_tok(s: Any) -> str:
    return re.sub(r"[^a-z0-9äöüß]+", " ", str(s or "").lower()).strip()


def _auto_match_vertrag(
    modul_key: str,
    item: dict[str, Any],
    vertraege: list[dict[str, Any]],
) -> tuple[int, str, str, bool]:
    """Ordnet einen Datensatz mit vertragId == 0 intelligent dem passenden Vertrag derselben Person/Haushalt zu."""
    explicit_id = int(item.get("vertragId") or 0)
    if explicit_id > 0:
        hit = next((v for v in vertraege if v["id"] == explicit_id), None)
        if hit:
            return hit["id"], hit["titel"], hit["aktenNr"], False
        return explicit_id, "", "", False

    pid = int(item.get("personId") or 0)
    cands = [v for v in vertraege if not pid or not v["personId"] or v["personId"] == pid] or vertraege
    if not cands:
        return 0, "", "", False

    if modul_key in ("lohn", "abwesenheiten"):
        ag = _norm_tok(item.get("arbeitgeber") or (item.get("fachdaten") or {}).get("arbeitgeber") or "")
        arb = [v for v in cands if v["typId"] in ("Arbeitsvertrag", "Nebenjob / Minijob") or v["kategorie"] == "Einkommen"]
        if ag:
            for v in arb:
                vp = _norm_tok(f"{v['partner']} {v['titel']}")
                if ag in vp or (v["partner"] and _norm_tok(v["partner"]) in ag):
                    return v["id"], v["titel"], v["aktenNr"], True
        aktiv_arb = [v for v in arb if v["status"] == "Aktiv"] or arb
        if len(aktiv_arb) == 1:
            v = aktiv_arb[0]
            return v["id"], v["titel"], v["aktenNr"], True

    elif modul_key == "schaeden":
        pol = _norm_tok(item.get("aktenzeichen") or (item.get("fachdaten") or {}).get("policenNr") or "")
        vers = _norm_tok(item.get("versicherer") or "")
        art = _norm_tok(item.get("art") or "")
        ins = [v for v in cands if v["typId"] == "Versicherung" or v["kategorie"] == "Versicherungen"]
        for v in ins:
            vnr = _norm_tok(v["vertragsnummer"])
            if pol and vnr and (pol == vnr or pol in vnr):
                return v["id"], v["titel"], v["aktenNr"], True
        for v in ins:
            vp = _norm_tok(f"{v['partner']} {v['titel']} {(v.get('zusatzdaten') or {}).get('versicherungszweig') or ''}")
            if vers and vers in vp:
                return v["id"], v["titel"], v["aktenNr"], True
            if art and any(tok in vp for tok in art.split() if len(tok) >= 4):
                return v["id"], v["titel"], v["aktenNr"], True

    elif modul_key == "gesundheit":
        ins = [
            v for v in cands
            if v["typId"] in ("Versicherung", "Pflege- / Gesundheitsvertrag")
            and any(k in _norm_tok(f"{v['titel']} {(v.get('zusatzdaten') or {}).get('versicherungszweig') or ''}") for k in ("kranken", "zahn", "pflege", "gesundheit"))
        ]
        blob = _norm_tok(f"{item.get('art') or ''} {item.get('fachrichtung') or ''} {item.get('titel') or ''}")
        if "zahn" in blob:
            z = next((v for v in ins if "zahn" in _norm_tok(f"{v['titel']} {(v.get('zusatzdaten') or {}).get('versicherungszweig') or ''}")), None)
            if z:
                return z["id"], z["titel"], z["aktenNr"], True
        if ins:
            v = ins[0]
            return v["id"], v["titel"], v["aktenNr"], True

    elif modul_key == "zaehler":
        znr = _norm_tok(item.get("zaehlernummer") or "")
        med = _norm_tok(item.get("medium") or "")
        for v in cands:
            v_znr = _norm_tok((v.get("zusatzdaten") or {}).get("zaehlernummer") or "")
            if znr and v_znr and znr == v_znr:
                return v["id"], v["titel"], v["aktenNr"], True
        en = [v for v in cands if v["typId"] == "Strom / Gas / Energie"]
        for v in en:
            sp = _norm_tok(f"{(v.get('zusatzdaten') or {}).get('sparte') or ''} {v['titel']}")
            if med and med[:4] in sp:
                return v["id"], v["titel"], v["aktenNr"], True
        if "wasser" in med or "wärme" in med or "heiz" in med:
            mv = next((v for v in cands if v["typId"] == "Mietvertrag"), None)
            if mv:
                return mv["id"], mv["titel"], mv["aktenNr"], True

    elif modul_key == "nebenkosten":
        mvs = [v for v in cands if v["typId"] == "Mietvertrag"]
        aktiv_mv = [v for v in mvs if v["status"] == "Aktiv"] or mvs
        if aktiv_mv:
            v = aktiv_mv[0]
            return v["id"], v["titel"], v["aktenNr"], True

    elif modul_key == "kredite":
        vnr = _norm_tok(item.get("vertragsnummer") or "")
        gl = _norm_tok(item.get("glaeubiger") or "")
        fin = [v for v in cands if v["typId"] in ("Bank / Kredit / Depot", "Ratenzahlung / Vereinbarung") or v["kategorie"] == "Finanzen"]
        for v in fin:
            if vnr and _norm_tok(v["vertragsnummer"]) == vnr:
                return v["id"], v["titel"], v["aktenNr"], True
            if gl and gl in _norm_tok(f"{v['partner']} {v['titel']}"):
                return v["id"], v["titel"], v["aktenNr"], True

    return 0, "", "", False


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
    _scan("Versicherungen_Schaeden", "schaeden", "Schadensfall", ("SchadensNr", "Versicherer", "Aktenzeichen"))
    _scan("Gesundheit", "gesundheit", "Gesundheit", ("Arzt", "Diagnose", "ICD"))
    _scan("Zaehler", "zaehler", "Zähler", ("Zaehlernummer", "Medium", "Raum"))
    _scan("Nebenkostenabrechnungen", "nebenkosten", "Nebenkosten", ("Status",))
    _scan("Kredite", "kredite", "Kredit", ("Vertragsnummer", "Glaeubiger"))
    _scan("Inventar", "inventar", "Inventar", ("InventarNr", "Seriennummer", "Standort"))
    return hits[:30]


# ---------------------------------------------------------------------------
# Vollständige PATCH / DELETE-Ergänzungen für Kernregister (aus web.py)
# ---------------------------------------------------------------------------
CORE_DELETE_MAP: dict[str, tuple[str, str]] = {
    "personen": ("Personen_Haushalte", "Stammdaten"),
    "beteiligte": ("Beteiligte_Kontakte", "Stammdaten"),
    "rechnungen": ("Rechnungen", "InvoiceDesk"),
    "ratenplaene": ("Ratenplaene", "InvoiceDesk"),
    "bank": ("Kontoumsaetze", "InvoiceDesk"),
    "vertraege": ("Vertragsakten", "InvoiceDesk"),
    "leistungen": ("Leistungsakten", "Leistungsakten"),
    "bescheide": ("Bescheide", "Leistungsakten"),
    "rechtsbehelfe": ("Rechtsbehelfe", "Leistungsakten"),
    "fristen": ("Fristen_Aufgaben", "Leistungsakten"),
    "zahlungen": ("Zahlungen_Forderungen", "Leistungsakten"),
    "steuer": ("Steuerakten", "Steuerakten"),
    "journal": ("Schriftverkehr_Journal", "Schriftverkehr"),
}


def _register_core_delete(res_path: str, sp_list: str, modul_lbl: str):
    @router.delete(f"/api/{res_path}/{{item_id}}")
    def _del(item_id: int):
        w = _deps()
        try:
            w.get_site().delete(sp_list, item_id)
            w._invalidate(sp_list)
            w._audit("Gelöscht", modul_lbl, sp_list, f"#{item_id}", f"{sp_list} #{item_id} gelöscht")
            return {"ok": True}
        except Exception as exc:  # noqa: BLE001
            w._handle_graph_err(exc, f"{sp_list} #{item_id} konnte nicht gelöscht werden")


for _rp, (_spl, _ml) in CORE_DELETE_MAP.items():
    _register_core_delete(_rp, _spl, _ml)


@router.patch("/api/ratenplaene/{item_id}")
async def api_ratenplaene_update(item_id: int, request: Request):
    w = _deps()
    body = await request.json()
    try:
        fields: dict[str, Any] = {}
        for k, col in {"titel": "Title", "glaeubiger": "Glaeubiger", "aktenzeichen": "Aktenzeichen", "status": "Status", "notizen": "Notizen"}.items():
            if k in body:
                fields[col] = body[k]
        for k, col in {"gesamtbetrag": "Gesamtbetrag", "rateBetrag": "RateBetrag"}.items():
            if k in body:
                fields[col] = w._num(body[k]) or 0.0
        if "ersteRateAm" in body:
            fields["ErsteRateAm"] = w._gdate_str(body["ersteRateAm"])
        if "personId" in body and body["personId"] is not None:
            fields["PersonLookupId"] = int(body["personId"] or 0) or None
        if "rechnungId" in body and body["rechnungId"] is not None:
            fields["RechnungLookupId"] = int(body["rechnungId"] or 0) or None
        w.get_site().update("Ratenplaene", item_id, fields)
        w._invalidate("Ratenplaene")
        return {"ok": True}
    except Exception as exc:  # noqa: BLE001
        w._handle_graph_err(exc, "Ratenplan konnte nicht aktualisiert werden")


@router.patch("/api/bescheide/{item_id}")
async def api_bescheide_update(item_id: int, request: Request):
    w = _deps()
    body = await request.json()
    try:
        cur = next((r for r in w._items("Bescheide", fresh=True) if r["_id"] == item_id), {})
        plain, fach = domain_ext.decode_fach_notizen(cur.get("Notizen"))
        fields: dict[str, Any] = {}
        for k, col in {"titel": "Title", "bescheidart": "Bescheidart", "status": "Status"}.items():
            if k in body:
                fields[col] = body[k]
        for k, col in {
            "bescheiddatum": "Bescheiddatum", "zugangAm": "ZugangAm",
            "bwzVon": "BwzVon", "bwzBis": "BwzBis", "rechtsbehelfsfristAm": "RechtsbehelfsfristAm",
        }.items():
            if k in body:
                fields[col] = w._gdate_str(body[k])
        if "betragMonat" in body:
            fields["BetragMonat"] = w._num(body["betragMonat"]) or 0.0
        if "vorlaeufig" in body:
            fields["Vorlaeufig"] = w._bool(body["vorlaeufig"])
        if "monatsbetraege" in body and isinstance(body["monatsbetraege"], dict):
            fields["MonatsbetraegeJson"] = json.dumps(body["monatsbetraege"], ensure_ascii=False)
        if "leistungsakteId" in body:
            lid = int(body["leistungsakteId"] or 0)
            if lid:
                fields["LeistungsakteLookupId"] = lid
            fach["leistungsakteId"] = lid
        if "personId" in body and body["personId"]:
            fields["PersonLookupId"] = int(body["personId"])
        if "notizen" in body:
            plain = str(body["notizen"] or "")
        if "fachdaten" in body and isinstance(body["fachdaten"], dict):
            fach.update(body["fachdaten"])
        if "notizen" in body or "fachdaten" in body or "leistungsakteId" in body:
            fields["Notizen"] = domain_ext.encode_fach_notizen(plain, fach)
        w.get_site().update("Bescheide", item_id, fields)
        w._invalidate("Bescheide")
        return {"ok": True}
    except Exception as exc:  # noqa: BLE001
        w._handle_graph_err(exc, "Bescheid konnte nicht aktualisiert werden")


@router.patch("/api/zahlungen/{item_id}")
async def api_zahlungen_update(item_id: int, request: Request):
    w = _deps()
    body = await request.json()
    try:
        fields: dict[str, Any] = {}
        for k, col in {"titel": "Title", "art": "Art", "status": "Status", "empfaenger": "Empfaenger", "aktenzeichen": "Aktenzeichen", "notizen": "Notizen"}.items():
            if k in body:
                fields[col] = body[k]
        if "betrag" in body:
            fields["Betrag"] = w._num(body["betrag"]) or 0.0
        if "faelligAm" in body:
            fields["FaelligAm"] = w._gdate_str(body["faelligAm"])
        if "bezahltAm" in body:
            fields["BezahltAm"] = w._gdate_str(body["bezahltAm"])
        if "iban" in body:
            fields["Iban"] = re.sub(r"\s+", "", str(body["iban"] or "")).upper()
        if "leistungsakteId" in body and body["leistungsakteId"]:
            fields["LeistungsakteLookupId"] = int(body["leistungsakteId"])
        if "personId" in body and body["personId"]:
            fields["PersonLookupId"] = int(body["personId"])
        w.get_site().update("Zahlungen_Forderungen", item_id, fields)
        w._invalidate("Zahlungen_Forderungen")
        return {"ok": True}
    except Exception as exc:  # noqa: BLE001
        w._handle_graph_err(exc, "Zahlung/Forderung konnte nicht aktualisiert werden")


@router.patch("/api/steuer/{item_id}")
async def api_steuer_update(item_id: int, request: Request):
    w = _deps()
    body = await request.json()
    try:
        cur = next((r for r in w._items("Steuerakten", fresh=True) if r["_id"] == item_id), {})
        plain, fach = domain_ext.decode_fach_notizen(cur.get("Notizen"))
        fields: dict[str, Any] = {}
        for k, col in {"titel": "Title", "vz": "VZ", "steuerart": "Steuerart", "finanzamt": "Finanzamt", "steuernummer": "Steuernummer", "status": "Status"}.items():
            if k in body:
                fields[col] = body[k]
        for k, col in {"abgabefristAm": "AbgabefristAm", "eingereichtAm": "EingereichtAm", "bescheidAm": "BescheidAm"}.items():
            if k in body:
                fields[col] = w._gdate_str(body[k])
        if "ergebnisBetrag" in body:
            fields["ErgebnisBetrag"] = w._num(body["ergebnisBetrag"])
        if "personId" in body and body["personId"]:
            fields["PersonLookupId"] = int(body["personId"])
        if "notizen" in body:
            plain = str(body["notizen"] or "")
        if "fachdaten" in body and isinstance(body["fachdaten"], dict):
            fach.update(body["fachdaten"])
        if "notizen" in body or "fachdaten" in body:
            fields["Notizen"] = domain_ext.encode_fach_notizen(plain, fach)
        w.get_site().update("Steuerakten", item_id, fields)
        w._invalidate("Steuerakten")
        return {"ok": True}
    except Exception as exc:  # noqa: BLE001
        w._handle_graph_err(exc, "Steuerakte konnte nicht aktualisiert werden")


@router.patch("/api/journal/{item_id}")
async def api_journal_update(item_id: int, request: Request):
    w = _deps()
    body = await request.json()
    try:
        fields: dict[str, Any] = {}
        for k, col in {
            "titel": "Title", "richtung": "Richtung", "kanal": "Kanal", "partner": "Partner",
            "empfaengerEmail": "EmpfaengerEmail", "empfaengerFax": "EmpfaengerFax",
            "aktenzeichen": "Aktenzeichen", "status": "Status", "inhalt": "Inhalt",
        }.items():
            if k in body:
                fields[col] = body[k]
        if "datum" in body:
            fields["Datum"] = w._gdate_str(body["datum"])
        w.get_site().update("Schriftverkehr_Journal", item_id, fields)
        w._invalidate("Schriftverkehr_Journal")
        return {"ok": True}
    except Exception as exc:  # noqa: BLE001
        w._handle_graph_err(exc, "Journaleintrag konnte nicht aktualisiert werden")


# ---------------------------------------------------------------------------
# Lohnabrechnungen & Nachberechnungen (alle 29 Felder + Arbeitsvertrag-Bezug)
# ---------------------------------------------------------------------------
LOHN_SP_NUM_MAP: dict[str, str] = {
    "gesamtbrutto": "Gesamtbrutto", "steuerbrutto": "Steuerbrutto", "svBrutto": "SvBrutto",
    "lohnsteuer": "Lohnsteuer", "soli": "Soli", "kirchensteuer": "Kirchensteuer",
    "kvAn": "KvAn", "pvAn": "PvAn", "rvAn": "RvAn", "avAn": "AvAn",
    "nettoverdienst": "Nettoverdienst", "sonstigeAbzuege": "SonstigeAbzuege",
    "auszahlungsbetrag": "Auszahlungsbetrag", "gleitzeitSaldo": "GleitzeitSaldo",
}


def _ser_lohn_row(r: dict, w, vertraege: list[dict]) -> dict[str, Any]:
    plain, fach = domain_ext.decode_fach_notizen(r.get("Notizen"))
    raw_vid = w._lid(r, "Vertrag") or int(fach.get("_vertragId") or 0)
    item: dict[str, Any] = {
        "id": r["_id"],
        "titel": str(r.get("Title") or ""),
        "monat": str(r.get("Monat") or ""),
        "art": str(r.get("Art") or "Erst-Abrechnung"),
        "korrekturModus": str(r.get("KorrekturModus") or "normal"),
        "arbeitgeber": str(r.get("Arbeitgeber") or ""),
        "ausgezahltAm": w._iso_date(r.get("AusgezahltAm")),
        "personId": w._lid(r, "Person"),
        "vertragId": raw_vid,
        "notizen": plain,
        "fachdaten": fach,
    }
    for jk, col in LOHN_SP_NUM_MAP.items():
        item[jk] = w._num(r.get(col)) or 0.0
    for ek in domain_ext.LOHN_EXTRA_KEYS:
        val = fach.get(ek)
        if ek in ("steuerklasse", "kirchensteuerMerkmal", "personalnummer"):
            item[ek] = str(val or "")
        else:
            item[ek] = domain.parse_euro(val) or 0.0
    vid, vtitel, vnr, auto_matched = _auto_match_vertrag("lohn", item, vertraege)
    item["vertragId"] = vid
    item["vertragTitel"] = vtitel
    item["vertragAktenNr"] = vnr
    item["vertragAutoMatched"] = auto_matched
    linked_v = next((v for v in vertraege if v["id"] == vid), None) if vid else None
    item["plausibilitaet"] = domain_ext.lohn_plausibilitaet(item, vertrag=linked_v)
    return item


@router.get("/api/lohn")
def api_lohn_list(person_id: int = Query(0, alias="personId"), vertrag_id: int = Query(0, alias="vertragId")):
    w = _deps()
    pid_f = person_id if isinstance(person_id, int) else 0
    vid_f = vertrag_id if isinstance(vertrag_id, int) else 0
    pmap, bmap = w._person_map(), w._beteiligte_map()
    vertraege = [w._ser_vertrag(v, pmap, bmap) for v in w._items("Vertragsakten")]
    rows = []
    for r in w._items("Lohnabrechnungen"):
        if not _match_p(r, pid_f, w):
            continue
        item = _ser_lohn_row(r, w, vertraege)
        if vid_f and item["vertragId"] != vid_f:
            continue
        rows.append(item)
    rows.sort(key=lambda x: x["monat"], reverse=True)
    return rows


@router.post("/api/lohn/pruefen")
async def api_lohn_pruefen(request: Request):
    w = _deps()
    body = await request.json()
    vid = int(body.get("vertragId") or 0)
    linked_v = None
    if vid:
        pmap, bmap = w._person_map(), w._beteiligte_map()
        vrow = next((v for v in w._items("Vertragsakten") if v["_id"] == vid), None)
        if vrow:
            linked_v = w._ser_vertrag(vrow, pmap, bmap)
    return domain_ext.lohn_plausibilitaet(body, vertrag=linked_v)


def _build_lohn_fields(body: dict[str, Any], w, cur_row: dict | None = None) -> dict[str, Any]:
    cur_plain, cur_fach = domain_ext.decode_fach_notizen((cur_row or {}).get("Notizen"))
    plain = str(body["notizen"]) if "notizen" in body else cur_plain
    fach = dict(cur_fach)
    if isinstance(body.get("fachdaten"), dict):
        fach.update(body["fachdaten"])
    for ek in domain_ext.LOHN_EXTRA_KEYS:
        if ek in body:
            if ek in ("steuerklasse", "kirchensteuerMerkmal", "personalnummer"):
                fach[ek] = str(body[ek] or "")
            else:
                v_num = domain.parse_euro(body[ek])
                if v_num is not None:
                    fach[ek] = v_num
    vid = int(body.get("vertragId") if "vertragId" in body else (fach.get("_vertragId") or 0))
    fach["_vertragId"] = vid or ""

    fields: dict[str, Any] = {}
    if cur_row is None or "titel" in body or "monat" in body:
        fields["Title"] = str(body.get("titel") or (cur_row or {}).get("Title") or f"Lohn {body.get('monat') or ''}")[:250]
    for k, col in {"monat": "Monat", "art": "Art", "korrekturModus": "KorrekturModus", "arbeitgeber": "Arbeitgeber"}.items():
        if cur_row is None or k in body:
            fields[col] = str(body.get(k) if k in body else ((cur_row or {}).get(col) or ("normal" if k == "korrekturModus" else ("Erst-Abrechnung" if k == "art" else ""))))
    if cur_row is None or "ausgezahltAm" in body:
        fields["AusgezahltAm"] = w._gdate_str(body.get("ausgezahltAm"))
    for k, col in LOHN_SP_NUM_MAP.items():
        if cur_row is None or k in body:
            fields[col] = domain.parse_euro(body.get(k)) or 0.0
    if "personId" in body and body["personId"]:
        fields["PersonLookupId"] = int(body["personId"])
    if vid:
        fields["VertragLookupId"] = vid
    fields["Notizen"] = domain_ext.encode_fach_notizen(plain, fach)
    return fields


@router.post("/api/lohn")
async def api_lohn_create(request: Request):
    w = _deps()
    body = await request.json()
    plaus = domain_ext.lohn_plausibilitaet(body)
    fields = _build_lohn_fields(body, w, cur_row=None)
    nid = w.get_site().create("Lohnabrechnungen", fields)
    w._invalidate("Lohnabrechnungen")
    w._audit("Angelegt", "InvoiceDesk", "Lohnabrechnung", str(fields.get("Monat") or ""), str(fields.get("Title") or ""))
    return {"id": nid, "plausibilitaet": plaus}


@router.patch("/api/lohn/{item_id}")
async def api_lohn_update(item_id: int, request: Request):
    w = _deps()
    body = await request.json()
    cur = next((r for r in w._items("Lohnabrechnungen", fresh=True) if r["_id"] == item_id), None)
    if not cur:
        raise HTTPException(status_code=404, detail="Lohnabrechnung nicht gefunden.")
    fields = _build_lohn_fields(body, w, cur_row=cur)
    w.get_site().update("Lohnabrechnungen", item_id, fields)
    w._invalidate("Lohnabrechnungen")
    return {"ok": True}


@router.delete("/api/lohn/{item_id}")
def api_lohn_delete(item_id: int):
    w = _deps()
    w.get_site().delete("Lohnabrechnungen", item_id)
    w._invalidate("Lohnabrechnungen")
    return {"ok": True}


# ---------------------------------------------------------------------------
# Ausgebaute Fachregister mit vollständigem CRUD (GET/POST/PATCH/DELETE),
# verlustfreien Fachdaten und automatischer Vertrags-/Akten-Verknüpfung
# ---------------------------------------------------------------------------
def _register_simple(
    path: str,
    sp_list: str,
    modul: str,
    extra_map: dict[str, str],
    date_keys: set[str] = set(),
    num_keys: set[str] = set(),
    json_keys: set[str] = set(),
    auto_vertrag_key: str = "",
):
    @router.get(f"/api/{path}")
    def _list(
        person_id: int = Query(0, alias="personId"),
        vertrag_id: int = Query(0, alias="vertragId"),
        leistungsakte_id: int = Query(0, alias="leistungsakteId"),
        steuerakte_id: int = Query(0, alias="steuerakteId"),
    ):
        w = _deps()
        pid_f = person_id if isinstance(person_id, int) else 0
        vid_f = vertrag_id if isinstance(vertrag_id, int) else 0
        lid_f = leistungsakte_id if isinstance(leistungsakte_id, int) else 0
        sid_f = steuerakte_id if isinstance(steuerakte_id, int) else 0
        vertraege: list[dict[str, Any]] = []
        if auto_vertrag_key:
            pmap, bmap = w._person_map(), w._beteiligte_map()
            vertraege = [w._ser_vertrag(v, pmap, bmap) for v in w._items("Vertragsakten")]

        out = []
        for r in w._items(sp_list):
            if not _match_p(r, pid_f, w):
                continue
            plain, fach = domain_ext.decode_fach_notizen(r.get("Notizen"))
            vid = w._lid(r, "Vertrag") or int(fach.get("_vertragId") or 0)
            rid = w._lid(r, "Rechnung") or int(fach.get("_rechnungId") or 0)
            lid = w._lid(r, "Leistungsakte") or int(fach.get("_leistungsakteId") or 0)
            sid = w._lid(r, "Steuerakte") or int(fach.get("_steuerakteId") or 0)
            item: dict[str, Any] = {
                "id": r["_id"],
                "titel": str(r.get("Title") or ""),
                "personId": w._lid(r, "Person"),
                "vertragId": vid,
                "rechnungId": rid,
                "leistungsakteId": lid,
                "steuerakteId": sid,
                "fachdaten": {k: v for k, v in fach.items() if not k.startswith("_")},
            }
            for jk, col in extra_map.items():
                if jk == "notizen":
                    item["notizen"] = plain
                elif jk in date_keys:
                    item[jk] = w._iso_date(r.get(col))
                elif jk in num_keys:
                    item[jk] = w._num(r.get(col))
                elif jk in json_keys:
                    fallback = {} if jk == "details" else []
                    item[jk] = _json_load(r.get(col), fallback)
                else:
                    item[jk] = str(r.get(col) or "")

            if auto_vertrag_key:
                m_vid, m_titel, m_nr, m_auto = _auto_match_vertrag(auto_vertrag_key, item, vertraege)
                item["vertragId"] = m_vid
                item["vertragTitel"] = m_titel
                item["vertragAktenNr"] = m_nr
                item["vertragAutoMatched"] = m_auto
                linked_v = next((v for v in vertraege if v["id"] == m_vid), None) if m_vid else None
                if auto_vertrag_key == "zaehler":
                    item["auswertung"] = domain_ext.zaehler_auswertung(item)
                elif auto_vertrag_key == "nebenkosten":
                    item["pruefung"] = domain_ext.nebenkosten_pruefung(item, vertrag=linked_v, today=w._today())

            if vid_f and item["vertragId"] != vid_f:
                continue
            if lid_f and item["leistungsakteId"] != lid_f:
                continue
            if sid_f and item["steuerakteId"] != sid_f:
                continue
            out.append(item)
        return out

    def _pack_fields(body: dict[str, Any], w, cur_row: dict | None = None) -> dict[str, Any]:
        cur_plain, cur_fach = domain_ext.decode_fach_notizen((cur_row or {}).get("Notizen"))
        plain = str(body["notizen"]) if "notizen" in body else cur_plain
        fach = dict(cur_fach)
        if isinstance(body.get("fachdaten"), dict):
            fach.update(body["fachdaten"])

        fields: dict[str, Any] = {}
        if cur_row is None or "titel" in body:
            fields["Title"] = str(body.get("titel") or (cur_row or {}).get("Title") or modul)[:250]

        for jk, col in extra_map.items():
            if jk == "notizen" or jk not in body:
                continue
            if jk in date_keys:
                fields[col] = w._gdate_str(body[jk])
            elif jk in num_keys:
                fields[col] = domain.parse_euro(body[jk])
            elif jk in json_keys:
                default_empty = {} if jk == "details" else []
                fields[col] = json.dumps(body[jk] if body[jk] is not None else default_empty, ensure_ascii=False)
            else:
                fields[col] = str(body[jk] or "")

        for lk_json, sp_lookup, f_key in (
            ("personId", "PersonLookupId", "_personId"),
            ("vertragId", "VertragLookupId", "_vertragId"),
            ("rechnungId", "RechnungLookupId", "_rechnungId"),
            ("leistungsakteId", "LeistungsakteLookupId", "_leistungsakteId"),
            ("steuerakteId", "SteuerakteLookupId", "_steuerakteId"),
        ):
            if lk_json in body:
                val = int(body.get(lk_json) or 0)
                if val > 0:
                    fields[sp_lookup] = val
                    if f_key != "_personId":
                        fach[f_key] = val
                elif f_key in fach:
                    fach.pop(f_key, None)

        if "Notizen" in extra_map.values() or cur_row is None or "notizen" in body or "fachdaten" in body or any(k in body for k in ("vertragId", "rechnungId", "leistungsakteId", "steuerakteId")):
            fields["Notizen"] = domain_ext.encode_fach_notizen(plain, fach)
        return fields

    @router.post(f"/api/{path}")
    async def _create(request: Request):
        w = _deps()
        body = await request.json()
        fields = _pack_fields(body, w, cur_row=None)
        nid = w.get_site().create(sp_list, fields)
        w._invalidate(sp_list)
        w._audit("Angelegt", modul, sp_list, f"#{nid}", str(fields.get("Title") or ""))
        return {"id": nid}

    @router.patch(f"/api/{path}/{{item_id}}")
    async def _update(item_id: int, request: Request):
        w = _deps()
        body = await request.json()
        cur = next((r for r in w._items(sp_list, fresh=True) if r["_id"] == item_id), None)
        if not cur:
            raise HTTPException(status_code=404, detail=f"Eintrag #{item_id} in {sp_list} nicht gefunden.")
        fields = _pack_fields(body, w, cur_row=cur)
        w.get_site().update(sp_list, item_id, fields)
        w._invalidate(sp_list)
        w._audit("Geändert", modul, sp_list, f"#{item_id}", str(fields.get("Title") or cur.get("Title") or ""))
        return {"ok": True}

    @router.delete(f"/api/{path}/{{item_id}}")
    def _delete(item_id: int):
        w = _deps()
        w.get_site().delete(sp_list, item_id)
        w._invalidate(sp_list)
        w._audit("Gelöscht", modul, sp_list, f"#{item_id}", "")
        return {"ok": True}


_register_simple("abwesenheiten", "Abwesenheiten", "InvoiceDesk", {
    "art": "Art", "status": "Status", "von": "Von", "bis": "Bis", "tage": "Tage", "attest": "Attest", "notizen": "Notizen",
}, date_keys={"von", "bis"}, num_keys={"tage"}, auto_vertrag_key="abwesenheiten")

_register_simple("kredite", "Kredite", "InvoiceDesk", {
    "art": "Art", "glaeubiger": "Glaeubiger", "vertragsnummer": "Vertragsnummer", "urspruenglich": "Urspruenglich",
    "restschuld": "Restschuld", "zinssatz": "Zinssatz", "monatsrate": "Monatsrate", "beginn": "Beginn",
    "zinsbindungBis": "ZinsbindungBis", "status": "Status", "sondertilgungen": "SondertilgungenJson", "notizen": "Notizen",
}, date_keys={"beginn", "zinsbindungBis"}, num_keys={"urspruenglich", "restschuld", "zinssatz", "monatsrate"}, json_keys={"sondertilgungen"}, auto_vertrag_key="kredite")

_register_simple("schaeden", "Versicherungen_Schaeden", "InvoiceDesk", {
    "schadensNr": "SchadensNr", "art": "Art", "status": "Status", "versicherer": "Versicherer", "aktenzeichen": "Aktenzeichen",
    "schadensdatum": "Schadensdatum", "eingereichtAm": "EingereichtAm", "gefordert": "Gefordert", "bewilligt": "Bewilligt",
    "ausgezahlt": "Ausgezahlt", "selbstbeteiligung": "Selbstbeteiligung", "notizen": "Notizen",
}, date_keys={"schadensdatum", "eingereichtAm"}, num_keys={"gefordert", "bewilligt", "ausgezahlt", "selbstbeteiligung"}, auto_vertrag_key="schaeden")

_register_simple("gesundheit", "Gesundheit", "InvoiceDesk", {
    "art": "Art", "arzt": "Arzt", "fachrichtung": "Fachrichtung", "datum": "Datum", "gueltigBis": "GueltigBis",
    "wiedervorlage": "Wiedervorlage", "diagnose": "Diagnose", "icd": "ICD", "kosten": "Kosten", "zuzahlung": "Zuzahlung", "notizen": "Notizen",
}, date_keys={"datum", "gueltigBis", "wiedervorlage"}, num_keys={"kosten", "zuzahlung"}, auto_vertrag_key="gesundheit")

_register_simple("zaehler", "Zaehler", "InvoiceDesk", {
    "zaehlernummer": "Zaehlernummer", "medium": "Medium", "einheit": "Einheit", "raum": "Raum",
    "arbeitspreis": "Arbeitspreis", "grundpreisMonat": "GrundpreisMonat", "abschlag": "Abschlag",
    "ablesungen": "AblesungenJson", "notizen": "Notizen",
}, num_keys={"arbeitspreis", "grundpreisMonat", "abschlag"}, json_keys={"ablesungen"}, auto_vertrag_key="zaehler")

_register_simple("nebenkosten", "Nebenkostenabrechnungen", "InvoiceDesk", {
    "zeitraumVon": "ZeitraumVon", "zeitraumBis": "ZeitraumBis", "wohnflaeche": "Wohnflaeche",
    "gesamtkosten": "Gesamtkosten", "vorauszahlungen": "Vorauszahlungen", "ergebnis": "Ergebnis",
    "neuerAbschlag": "NeuerAbschlag", "status": "Status", "positionen": "PositionenJson", "notizen": "Notizen",
}, date_keys={"zeitraumVon", "zeitraumBis"}, num_keys={"wohnflaeche", "gesamtkosten", "vorauszahlungen", "ergebnis", "neuerAbschlag"}, json_keys={"positionen"}, auto_vertrag_key="nebenkosten")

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


# ---------------------------------------------------------------------------
# Vertragsspezifische 360°-Fachanalyse & Vertragsnachträge
# ---------------------------------------------------------------------------
@router.get("/api/vertraege/{vertrag_id}/fachanalyse")
def api_vertrag_fachanalyse(vertrag_id: int):
    w = _deps()
    pmap, bmap = w._person_map(), w._beteiligte_map()
    all_v = [w._ser_vertrag(r, pmap, bmap) for r in w._items("Vertragsakten")]
    v = next((x for x in all_v if x["id"] == vertrag_id), None)
    if not v:
        raise HTTPException(status_code=404, detail="Vertragsakte nicht gefunden.")

    rechnungen = [w._ser_rechnung(r, pmap, bmap) for r in w._items("Rechnungen") if w._lid(r, "Vertrag") == vertrag_id]
    fristen = [w._ser_frist(r, pmap) for r in w._items("Fristen_Aufgaben") if w._lid(r, "Vertrag") == vertrag_id]
    journal = [w._ser_journal(r, pmap) for r in w._items("Schriftverkehr_Journal") if w._lid(r, "Vertrag") == vertrag_id]
    lohn_rows = api_lohn_list(person_id=0, vertrag_id=vertrag_id)
    abw_rows = [a for a in router_call_list("abwesenheiten", vertraege=all_v) if a["vertragId"] == vertrag_id]
    zaehler_rows = [z for z in router_call_list("zaehler", vertraege=all_v) if z["vertragId"] == vertrag_id]
    nk_rows = [n for n in router_call_list("nebenkosten", vertraege=all_v) if n["vertragId"] == vertrag_id]
    schaeden_rows = [s for s in router_call_list("schaeden", vertraege=all_v) if s["vertragId"] == vertrag_id]
    ges_rows = [g for g in router_call_list("gesundheit", vertraege=all_v) if g["vertragId"] == vertrag_id]
    kredit_rows = [k for k in router_call_list("kredite", vertraege=all_v) if k["vertragId"] == vertrag_id]

    analyse = domain_ext.vertrag_fachanalyse(
        v,
        lohn_rows=lohn_rows, abw_rows=abw_rows, zaehler_rows=zaehler_rows,
        nk_rows=nk_rows, schaeden_rows=schaeden_rows, gesundheit_rows=ges_rows,
        kredit_rows=kredit_rows, rechnungen_rows=rechnungen, today=w._today(),
    )
    return {
        "analyse": analyse,
        "verknuepft": {
            "rechnungen": rechnungen,
            "fristen": fristen,
            "journal": journal,
            "lohn": lohn_rows,
            "abwesenheiten": abw_rows,
            "zaehler": zaehler_rows,
            "nebenkosten": nk_rows,
            "schaeden": schaeden_rows,
            "gesundheit": ges_rows,
            "kredite": kredit_rows,
        },
    }


def router_call_list(kind: str, person_id: int = 0, vertraege: list[dict] | None = None) -> list[dict[str, Any]]:
    """Interner Schnellzugriff auf die erweiterten Fachlisten inkl. Auto-Matching."""
    w = _deps()
    if vertraege is None:
        pmap, bmap = w._person_map(), w._beteiligte_map()
        vertraege = [w._ser_vertrag(v, pmap, bmap) for v in w._items("Vertragsakten")]
    cfg_map = {
        "abwesenheiten": ("Abwesenheiten", {"art": "Art", "status": "Status", "von": "Von", "bis": "Bis", "tage": "Tage", "attest": "Attest"}, {"von", "bis"}, {"tage"}, set()),
        "zaehler": ("Zaehler", {"zaehlernummer": "Zaehlernummer", "medium": "Medium", "einheit": "Einheit", "raum": "Raum", "arbeitspreis": "Arbeitspreis", "grundpreisMonat": "GrundpreisMonat", "abschlag": "Abschlag", "ablesungen": "AblesungenJson"}, set(), {"arbeitspreis", "grundpreisMonat", "abschlag"}, {"ablesungen"}),
        "nebenkosten": ("Nebenkostenabrechnungen", {"zeitraumVon": "ZeitraumVon", "zeitraumBis": "ZeitraumBis", "wohnflaeche": "Wohnflaeche", "gesamtkosten": "Gesamtkosten", "vorauszahlungen": "Vorauszahlungen", "ergebnis": "Ergebnis", "neuerAbschlag": "NeuerAbschlag", "status": "Status", "positionen": "PositionenJson"}, {"zeitraumVon", "zeitraumBis"}, {"wohnflaeche", "gesamtkosten", "vorauszahlungen", "ergebnis", "neuerAbschlag"}, {"positionen"}),
        "schaeden": ("Versicherungen_Schaeden", {"schadensNr": "SchadensNr", "art": "Art", "status": "Status", "versicherer": "Versicherer", "aktenzeichen": "Aktenzeichen", "schadensdatum": "Schadensdatum", "eingereichtAm": "EingereichtAm", "gefordert": "Gefordert", "bewilligt": "Bewilligt", "ausgezahlt": "Ausgezahlt", "selbstbeteiligung": "Selbstbeteiligung"}, {"schadensdatum", "eingereichtAm"}, {"gefordert", "bewilligt", "ausgezahlt", "selbstbeteiligung"}, set()),
        "gesundheit": ("Gesundheit", {"art": "Art", "arzt": "Arzt", "fachrichtung": "Fachrichtung", "datum": "Datum", "gueltigBis": "GueltigBis", "wiedervorlage": "Wiedervorlage", "diagnose": "Diagnose", "icd": "ICD", "kosten": "Kosten", "zuzahlung": "Zuzahlung"}, {"datum", "gueltigBis", "wiedervorlage"}, {"kosten", "zuzahlung"}, set()),
        "kredite": ("Kredite", {"art": "Art", "glaeubiger": "Glaeubiger", "vertragsnummer": "Vertragsnummer", "urspruenglich": "Urspruenglich", "restschuld": "Restschuld", "zinssatz": "Zinssatz", "monatsrate": "Monatsrate", "beginn": "Beginn", "zinsbindungBis": "ZinsbindungBis", "status": "Status", "sondertilgungen": "SondertilgungenJson"}, {"beginn", "zinsbindungBis"}, {"urspruenglich", "restschuld", "zinssatz", "monatsrate"}, {"sondertilgungen"}),
    }
    sp_list, fmap, dkeys, nkeys, jkeys = cfg_map[kind]
    out = []
    for r in w._items(sp_list):
        if person_id and not _match_p(r, person_id, w):
            continue
        plain, fach = domain_ext.decode_fach_notizen(r.get("Notizen"))
        vid = w._lid(r, "Vertrag") or int(fach.get("_vertragId") or 0)
        it: dict[str, Any] = {
            "id": r["_id"], "titel": str(r.get("Title") or ""), "personId": w._lid(r, "Person"),
            "vertragId": vid, "notizen": plain, "fachdaten": {k: v for k, v in fach.items() if not k.startswith("_")},
        }
        for jk, col in fmap.items():
            if jk in dkeys:
                it[jk] = w._iso_date(r.get(col))
            elif jk in nkeys:
                it[jk] = w._num(r.get(col))
            elif jk in jkeys:
                it[jk] = _json_load(r.get(col), [])
            else:
                it[jk] = str(r.get(col) or "")
        m_vid, m_titel, m_nr, m_auto = _auto_match_vertrag(kind, it, vertraege)
        it["vertragId"] = m_vid
        it["vertragTitel"] = m_titel
        it["vertragAktenNr"] = m_nr
        it["vertragAutoMatched"] = m_auto
        out.append(it)
    return out


@router.post("/api/vertraege/{vertrag_id}/nachtrag")
async def api_vertrag_nachtrag(vertrag_id: int, request: Request):
    """Dokumentiert eine Vertragsänderung (z. B. Beitragserhöhung, Tarifwechsel, Mieterhöhung) in der Vertragshistorie."""
    w = _deps()
    body = await request.json()
    cur = next((r for r in w._items("Vertragsakten", fresh=True) if r["_id"] == vertrag_id), None)
    if not cur:
        raise HTTPException(status_code=404, detail="Vertragsakte nicht gefunden.")
    plain, zusatz = aktentypen.decode_notizen(cur.get("Notizen"))
    hist = list(zusatz.get("_historie") or []) if isinstance(zusatz.get("_historie"), list) else []
    alter_betrag = w._num(cur.get("Betrag")) or 0.0
    neuer_betrag = domain.parse_euro(body.get("neuerBetrag"))
    entry = {
        "datum": str(body.get("datum") or w._today().isoformat())[:10],
        "art": str(body.get("art") or "Tarif- / Beitragsanpassung"),
        "beschreibung": str(body.get("beschreibung") or ""),
        "alterBetrag": alter_betrag,
        "neuerBetrag": neuer_betrag if neuer_betrag is not None else alter_betrag,
    }
    hist.insert(0, entry)
    zusatz["_historie"] = hist
    fields: dict[str, Any] = {"Notizen": aktentypen.encode_notizen(plain, zusatz, str(cur.get("TypId") or "allgemein"))}
    if neuer_betrag is not None:
        fields["Betrag"] = neuer_betrag
    w.get_site().update("Vertragsakten", vertrag_id, fields)
    w._invalidate("Vertragsakten")
    w._audit("Vertragsnachtrag", "InvoiceDesk", "Vertragsakte", str(cur.get("AktenNr") or vertrag_id), f"{entry['art']}: {alter_betrag:.2f} € -> {entry['neuerBetrag']:.2f} €")
    return {"ok": True, "historie": hist}


# ---------------------------------------------------------------------------
# Versicherungen-Cockpit & Bedarfs-/Deckungsmatrix + Abwesenheiten-Konto + Gesundheit § 62
# ---------------------------------------------------------------------------
@router.get("/api/versicherungen/cockpit")
def api_versicherungen_cockpit(person_id: int = Query(0, alias="personId")):
    w = _deps()
    pid_f = person_id if isinstance(person_id, int) else 0
    pmap, bmap = w._person_map(), w._beteiligte_map()
    all_v = [w._ser_vertrag(r, pmap, bmap) for r in w._items("Vertragsakten") if _match_p(r, pid_f, w)]
    policen = [v for v in all_v if v["typId"] == "Versicherung" or v["kategorie"] == "Versicherungen"]
    schaeden = router_call_list("schaeden", person_id=pid_f, vertraege=all_v)
    gesundheit = router_call_list("gesundheit", person_id=pid_f, vertraege=all_v)

    enriched = []
    praemie_jahr_sum = 0.0
    praemie_monat_sum = 0.0
    for p in policen:
        p_sch = [s for s in schaeden if s["vertragId"] == p["id"]]
        p_ges = [g for g in gesundheit if g["vertragId"] == p["id"]]
        fa = domain_ext.vertrag_fachanalyse(p, schaeden_rows=p_sch, gesundheit_rows=p_ges, today=w._today())
        if p["status"] == "Aktiv":
            praemie_jahr_sum += fa["kostenJahr"]
            praemie_monat_sum += fa["kostenMonat"]
        enriched.append({**p, "fachanalyse": fa, "schaedenAnzahl": len(p_sch)})

    # 8-Säulen-Versicherungs-Bedarfsmatrix
    bedarfs_saeulen = [
        ("Privathaftpflicht", "Existenzschutz (Pflicht-Empfehlung)", ("haftpflicht",)),
        ("Krankenversicherung (GKV/PKV)", "Gesetzliche Pflichtversicherung", ("kranken", "gkv", "pkv")),
        ("Berufsunfähigkeit / Einkommensschutz", "Arbeitskraftabsicherung", ("berufsunf", "bu", "erwerbsunfähig")),
        ("Hausratversicherung", "Sachwerte & Einbruch/Feuer/Wasser", ("hausrat",)),
        ("Zahn- / Krankenzusatz", "Zahnersatz, Brille & Heilpraktiker", ("zahn", "krankenzusatz")),
        ("Rechtsschutzversicherung", "Arbeits-, Miet-, Sozial- & Verkehrsrecht", ("rechtsschutz",)),
        ("Kfz-Haftpflicht / Kasko", "Pflicht bei eigenem Kraftfahrzeug", ("kfz", "kasko")),
        ("Unfall- / Pflege- / Risikoleben", "Hinterbliebenen- & Invaliditätsschutz", ("unfall", "pflege", "leben", "wohngebäude")),
    ]
    matrix = []
    for name, hinweis, keys in bedarfs_saeulen:
        treffer = [
            p for p in enriched
            if p["status"] == "Aktiv" and any(k in _norm_tok(f"{(p.get('zusatzdaten') or {}).get('versicherungszweig') or ''} {p['titel']}") for k in keys)
        ]
        matrix.append({
            "saeule": name,
            "empfehlung": hinweis,
            "abgedeckt": len(treffer) > 0,
            "policen": [{"id": t["id"], "aktenNr": t["aktenNr"], "titel": t["titel"], "partner": t["partner"]} for t in treffer],
        })

    gefordert_sum = round(sum(float(s.get("gefordert") or 0) for s in schaeden), 2)
    ausgezahlt_sum = round(sum(float(s.get("ausgezahlt") or 0) for s in schaeden), 2)
    offene_schaeden = sum(1 for s in schaeden if s.get("status") not in ("Abgeschlossen", "Reguliert", "Abgelehnt"))

    return {
        "policen": enriched,
        "schaeden": schaeden,
        "bedarfsmatrix": matrix,
        "kpis": {
            "aktivePolicen": sum(1 for p in enriched if p["status"] == "Aktiv"),
            "praemieMonat": round(praemie_monat_sum, 2),
            "praemieJahr": round(praemie_jahr_sum, 2),
            "offeneSchaeden": offene_schaeden,
            "gefordertGesamt": gefordert_sum,
            "ausgezahltGesamt": ausgezahlt_sum,
        },
    }


@router.get("/api/abwesenheiten/konto")
def api_abwesenheiten_konto(person_id: int = Query(0, alias="personId"), jahr: str = Query("")):
    w = _deps()
    pid_f = person_id if isinstance(person_id, int) else 0
    pmap, bmap = w._person_map(), w._beteiligte_map()
    y = (jahr if isinstance(jahr, str) else "") or str(w._today().year)
    vertraege = [w._ser_vertrag(r, pmap, bmap) for r in w._items("Vertragsakten") if _match_p(r, pid_f, w)]
    arb_vertraege = [v for v in vertraege if v["typId"] in ("Arbeitsvertrag", "Nebenjob / Minijob") or v["kategorie"] == "Einkommen"]
    rows = [a for a in router_call_list("abwesenheiten", person_id=pid_f, vertraege=vertraege) if not y or str(a.get("von") or "").startswith(y)]

    anspruch = sum(
        (domain.parse_euro((v.get("zusatzdaten") or {}).get("urlaubstage")) or 0.0)
        + (domain.parse_euro((v.get("zusatzdaten") or {}).get("resturlaubVorjahr")) or 0.0)
        for v in arb_vertraege if v["status"] in ("Aktiv", "Befristet")
    ) or 30.0
    genommen = sum(float(r.get("tage") or 0) for r in rows if r.get("art") == "Urlaub" and r.get("status") in ("Genommen", "Genehmigt"))
    beantragt = sum(float(r.get("tage") or 0) for r in rows if r.get("art") == "Urlaub" and r.get("status") == "Beantragt")
    krank = sum(float(r.get("tage") or 0) for r in rows if "Krank" in str(r.get("art") or ""))
    homeoffice = sum(float(r.get("tage") or 0) for r in rows if r.get("art") == "Homeoffice")
    gleitzeit = sum(float(r.get("tage") or 0) for r in rows if r.get("art") == "Gleitzeit")
    ohne_attest = sum(1 for r in rows if r.get("art") == "Krankheit" and float(r.get("tage") or 0) >= 3 and str(r.get("attest") or "").lower() in ("", "nein", "offen"))

    return {
        "jahr": y,
        "arbeitsvertraege": [{"id": v["id"], "aktenNr": v["aktenNr"], "titel": v["titel"], "partner": v["partner"], "urlaubstage": (v.get("zusatzdaten") or {}).get("urlaubstage") or 30} for v in arb_vertraege],
        "urlaubAnspruch": round(anspruch, 1),
        "urlaubGenommen": round(genommen, 1),
        "urlaubBeantragt": round(beantragt, 1),
        "resturlaub": round(anspruch - genommen - beantragt, 1),
        "krankheitstage": round(krank, 1),
        "efzgWarnungAb42Tage": krank >= 42,
        "krankOhneAttest": ohne_attest,
        "homeofficeTage": int(homeoffice),
        "homeofficeSteuerPauschale": round(min(1260.0, homeoffice * 6.0), 2),
        "gleitzeitTage": round(gleitzeit, 1),
    }


@router.post("/api/gesundheit/belastungsgrenze")
async def api_gesundheit_belastungsgrenze(request: Request):
    w = _deps()
    body = await request.json()
    pid = int(body.get("personId") or 0)
    jahr = str(body.get("jahr") or w._today().year)
    pmap, bmap = w._person_map(), w._beteiligte_map()
    vertraege = [w._ser_vertrag(r, pmap, bmap) for r in w._items("Vertragsakten")]
    eintraege = router_call_list("gesundheit", person_id=pid, vertraege=vertraege)
    jb = domain.parse_euro(body.get("jahresbrutto"))
    if not jb:
        lohn_rows = [x for x in api_lohn_list(person_id=pid) if str(x.get("monat") or "").startswith(jahr)]
        jb = sum(float(x.get("gesamtbrutto") or 0) for x in lohn_rows)
    return domain_ext.gesundheit_belastungsgrenze(
        eintraege,
        jahresbrutto=jb or 0.0,
        chronisch=bool(body.get("chronisch")),
        verheiratet=bool(body.get("verheiratet")),
        kinder_anzahl=int(body.get("kinderAnzahl") or 0),
        jahr=jahr,
    )


@router.post("/api/nebenkosten/{item_id}/an-leistungsakte")
async def api_nebenkosten_an_leistungsakte(item_id: int, request: Request):
    """Übergibt eine Betriebskostennachzahlung als Antrag nach § 22 Abs. 1 SGB II an eine Fallakte."""
    w = _deps()
    body = await request.json()
    akte_id = int(body.get("leistungsakteId") or 0)
    if not akte_id:
        raise HTTPException(status_code=400, detail="Bitte eine Leistungsakte auswählen.")
    nk_row = next((r for r in w._items("Nebenkostenabrechnungen") if r["_id"] == item_id), None)
    akte_row = next((r for r in w._items("Leistungsakten") if r["_id"] == akte_id), None)
    if not nk_row or not akte_row:
        raise HTTPException(status_code=404, detail="Nebenkostenabrechnung oder Leistungsakte nicht gefunden.")

    ergebnis = w._num(nk_row.get("Ergebnis")) or 0.0
    pid = w._lid(akte_row, "Person") or w._lid(nk_row, "Person")
    pmap, bmap = w._person_map(), w._beteiligte_map()
    akte = w._ser_leistung(akte_row, pmap, bmap)
    betreff, text = domain_ext.sozialrecht_musterschreiben("kdu_nebenkosten", akte, zusatz={"betrag": ergebnis})

    # 1. Nachzahlungs-Anspruch in Zahlungen_Forderungen der Fallakte vormerken
    zf_id = w.get_site().create("Zahlungen_Forderungen", {
        "Title": f"KdU-Übernahmeantrag BK-Abrechnung ({nk_row.get('Title') or item_id})"[:240],
        "Art": "Nachzahlung",
        "Betrag": abs(ergebnis),
        "FaelligAm": gdate(w._today() + timedelta(days=14)),
        "Status": "Beantragt (§ 22 SGB II)",
        "Empfaenger": akte["behoerde"],
        "Aktenzeichen": akte["aktenzeichen"],
        "LeistungsakteLookupId": akte_id,
        **({"PersonLookupId": pid} if pid else {}),
    })
    # 2. Antrag im Schriftverkehr-Journal dokumentieren
    sv_nr = w._next_number("Schriftverkehr", "SV", with_year=True)
    jid = w.get_site().create("Schriftverkehr_Journal", {
        "Title": betreff[:240],
        "SvNr": sv_nr,
        "Datum": gdate(w._today()),
        "Richtung": "Ausgehend",
        "Kanal": "Online-Portal",
        "Partner": akte["behoerde"],
        "Aktenzeichen": akte["aktenzeichen"],
        "Status": "Entwurf bereit",
        "Inhalt": text,
        "LeistungsakteLookupId": akte_id,
        **({"PersonLookupId": pid} if pid else {}),
    })
    w._invalidate("Zahlungen_Forderungen", "Schriftverkehr_Journal")
    return {"ok": True, "zahlungId": zf_id, "journalId": jid, "svNr": sv_nr, "betreff": betreff, "text": text}


# ---------------------------------------------------------------------------
# PROSOZ / COLIBRI / A2LL Fallakten-Arbeitsplatz (Leistungsbezieher-Perspektive)
# ---------------------------------------------------------------------------
@router.get("/api/leistungen/{akte_id}/arbeitsplatz")
def api_leistung_arbeitsplatz(akte_id: int):
    w = _deps()
    pmap, bmap = w._person_map(), w._beteiligte_map()
    row = next((r for r in w._items("Leistungsakten") if r["_id"] == akte_id), None)
    if not row:
        raise HTTPException(status_code=404, detail="Leistungsakte nicht gefunden.")
    akte = w._ser_leistung(row, pmap, bmap)
    vertraege = [w._ser_vertrag(v, pmap, bmap) for v in w._items("Vertragsakten")]
    mietvertraege = [v for v in vertraege if v["typId"] == "Mietvertrag"]
    mv_id = akte["mietvertragId"] or (mietvertraege[0]["id"] if len(mietvertraege) == 1 else 0)
    mietvertrag = next((v for v in mietvertraege if v["id"] == mv_id), None)

    bescheide = [w._ser_bescheid(r, pmap) for r in w._items("Bescheide") if (w._lid(r, "Leistungsakte") == akte_id or (domain_ext.decode_fach_notizen(r.get("Notizen"))[1].get("leistungsakteId") == akte_id))]
    bescheide.sort(key=lambda x: x["bescheiddatum"] or "", reverse=True)
    rbs = [w._ser_rechtsbehelf(r, pmap) for r in w._items("Rechtsbehelfe") if w._lid(r, "Leistungsakte") == akte_id]
    fristen = [w._ser_frist(r, pmap) for r in w._items("Fristen_Aufgaben") if w._lid(r, "Leistungsakte") == akte_id]
    zahlungen = [w._ser_zahlung(r, pmap) for r in w._items("Zahlungen_Forderungen") if w._lid(r, "Leistungsakte") == akte_id]
    journal = [w._ser_journal(r, pmap) for r in w._items("Schriftverkehr_Journal") if w._lid(r, "Leistungsakte") == akte_id]

    # BG-Mitglieder, Checkliste & Anhörungen der Akte (inkl. Fallback auf selbe Person, falls LeistungsakteLookupId leer)
    bg_all = []
    for r in w._items("BG_Mitglieder"):
        plain, fach = domain_ext.decode_fach_notizen(r.get("Notizen"))
        lid = w._lid(r, "Leistungsakte") or int(fach.get("_leistungsakteId") or 0)
        if lid == akte_id or (lid == 0 and akte["personId"] and w._lid(r, "Person") == akte["personId"]):
            bg_all.append({
                "id": r["_id"], "titel": str(r.get("Title") or ""), "rolle": str(r.get("Rolle") or "Antragsteller/in"),
                "geburtsdatum": w._iso_date(r.get("Geburtsdatum")), "eintritt": w._iso_date(r.get("Eintritt")),
                "austritt": w._iso_date(r.get("Austritt")), "brutto": w._num(r.get("Brutto")) or 0.0,
                "netto": w._num(r.get("Netto")) or 0.0, "sonstEinkommen": w._num(r.get("SonstEinkommen")) or 0.0,
                "mehrbedarf": w._num(r.get("Mehrbedarf")) or 0.0, "kindergeld": str(r.get("Kindergeld") or ""),
                "leistungsakteId": lid or akte_id, "personId": w._lid(r, "Person"),
                "notizen": plain, "fachdaten": {k: v for k, v in fach.items() if not k.startswith("_")},
            })

    checkliste = []
    for r in w._items("Checkliste_Mitwirkung"):
        plain, fach = domain_ext.decode_fach_notizen(r.get("Notizen"))
        lid = w._lid(r, "Leistungsakte") or int(fach.get("_leistungsakteId") or 0)
        if lid == akte_id or (lid == 0 and akte["personId"] and w._lid(r, "Person") == akte["personId"]):
            checkliste.append({
                "id": r["_id"], "titel": str(r.get("Title") or ""), "gruppe": str(r.get("Gruppe") or "Allgemein"),
                "pflicht": str(r.get("Pflicht") or "Ja"), "status": str(r.get("Status") or "Offen"),
                "eingereichtAm": w._iso_date(r.get("EingereichtAm")), "notizen": plain,
                "leistungsakteId": lid or akte_id,
            })

    anhoerungen = []
    for r in w._items("Anhoerungen_Sanktionen"):
        plain, fach = domain_ext.decode_fach_notizen(r.get("Notizen"))
        lid = w._lid(r, "Leistungsakte") or int(fach.get("_leistungsakteId") or 0)
        if lid == akte_id or (lid == 0 and akte["personId"] and w._lid(r, "Person") == akte["personId"]):
            anhoerungen.append({
                "id": r["_id"], "titel": str(r.get("Title") or ""), "typ": str(r.get("Typ") or "Anhörung (§ 24 SGB X)"),
                "status": str(r.get("Status") or "Offen"), "datum": w._iso_date(r.get("Datum")),
                "fristBis": w._iso_date(r.get("FristBis")), "prozent": w._num(r.get("Prozent")) or 0.0,
                "betrag": w._num(r.get("Betrag")) or 0.0, "notizen": plain,
                "leistungsakteId": lid or akte_id,
            })

    bogen = domain_ext.fallakte_berechnungsbogen(
        akte, bg_all, bescheide, zahlungen, mietvertrag=mietvertrag, today=w._today()
    )
    return {
        "akte": akte,
        "berechnungsbogen": bogen,
        "mietvertraege": mietvertraege,
        "regelbedarfStufen": domain_ext.REGELBEDARF_STUFEN,
        "bgMitglieder": bg_all,
        "bescheide": bescheide,
        "rechtsbehelfe": rbs,
        "fristen": fristen,
        "zahlungen": zahlungen,
        "checkliste": checkliste,
        "anhoerungen": anhoerungen,
        "journal": journal,
    }


@router.patch("/api/leistungen/{akte_id}/fachdaten")
async def api_leistung_fachdaten_update(akte_id: int, request: Request):
    """Aktualisiert PROSOZ/A2LL-Fachdaten (BG-Nr., Team, KdU, Anträge/WBA/VÄM, Aufrechnungen) verlustfrei auf der Leistungsakte."""
    w = _deps()
    body = await request.json()
    cur = next((r for r in w._items("Leistungsakten", fresh=True) if r["_id"] == akte_id), None)
    if not cur:
        raise HTTPException(status_code=404, detail="Leistungsakte nicht gefunden.")
    plain, fach = domain_ext.decode_fach_notizen(cur.get("Notizen"))
    if "notizen" in body:
        plain = str(body["notizen"] or "")
    if isinstance(body.get("fachdaten"), dict):
        fach.update(body["fachdaten"])
    if "mietvertragId" in body:
        fach["mietvertragId"] = int(body["mietvertragId"] or 0)
    w.get_site().update("Leistungsakten", akte_id, {"Notizen": domain_ext.encode_fach_notizen(plain, fach)})
    w._invalidate("Leistungsakten")
    return {"ok": True, "fachdaten": fach}


@router.post("/api/leistungen/freibetrag-rechner")
async def api_sgb2_freibetrag(request: Request):
    body = await request.json()
    return domain_ext.sgb2_freibetrag_rechner(
        brutto=domain.parse_euro(body.get("brutto")) or 0.0,
        netto=domain.parse_euro(body.get("netto")) or 0.0,
        hat_minderjaehriges_kind=bool(body.get("hatKind")),
        nachgewiesene_aufwendungen=domain.parse_euro(body.get("aufwendungen")) or 0.0,
    )


@router.post("/api/leistungen/mehrbedarf-rechner")
async def api_sgb2_mehrbedarf(request: Request):
    body = await request.json()
    return domain_ext.sgb2_mehrbedarf_rechner(
        regelbedarf=domain.parse_euro(body.get("regelbedarf")) or 563.0,
        schwanger=bool(body.get("schwanger")),
        alleinerziehend_prozent=domain.parse_euro(body.get("alleinerziehendProzent")) or 0.0,
        behinderung_teilhabe=bool(body.get("behinderungTeilhabe")),
        warmwasser_dezentral=bool(body.get("warmwasserDezentral")),
        warmwasser_prozent=domain.parse_euro(body.get("warmwasserProzent")) or 2.3,
        kostenaufwaendige_ernaehrung=domain.parse_euro(body.get("ernaehrungBetrag")) or 0.0,
        unabweisbarer_mehrbedarf=domain.parse_euro(body.get("unabweisbarBetrag")) or 0.0,
    )


@router.post("/api/leistungen/{akte_id}/musterschreiben")
async def api_leistung_musterschreiben(akte_id: int, request: Request):
    w = _deps()
    body = await request.json()
    art = str(body.get("art") or "widerspruch")
    pmap, bmap = w._person_map(), w._beteiligte_map()
    row = next((r for r in w._items("Leistungsakten") if r["_id"] == akte_id), None)
    if not row:
        raise HTTPException(status_code=404, detail="Leistungsakte nicht gefunden.")
    akte = w._ser_leistung(row, pmap, bmap)
    bescheid = None
    if body.get("bescheidId"):
        brow = next((b for b in w._items("Bescheide") if b["_id"] == int(body["bescheidId"])), None)
        if brow:
            bescheid = w._ser_bescheid(brow, pmap)
    betreff, text = domain_ext.sozialrecht_musterschreiben(art, akte, bescheid=bescheid, zusatz=body)

    journal_id = 0
    sv_nr = ""
    if body.get("imJournalSpeichern"):
        sv_nr = w._next_number("Schriftverkehr", "SV", with_year=True)
        journal_id = w.get_site().create("Schriftverkehr_Journal", {
            "Title": betreff[:240],
            "SvNr": sv_nr,
            "Datum": gdate(w._today()),
            "Richtung": "Ausgehend",
            "Kanal": str(body.get("kanal") or "Fax"),
            "Partner": akte["behoerde"],
            "Aktenzeichen": akte["aktenzeichen"],
            "Status": "Entwurf",
            "Inhalt": text,
            "LeistungsakteLookupId": akte_id,
            **({"PersonLookupId": akte["personId"]} if akte["personId"] else {}),
        })
        w._invalidate("Schriftverkehr_Journal")
    return {
        "betreff": betreff,
        "text": text,
        "empfaenger": akte["behoerde"],
        "aktenzeichen": akte["aktenzeichen"],
        "journalId": journal_id,
        "svNr": sv_nr,
    }


# ---------------------------------------------------------------------------
# AO / EStG Steuerakten-Arbeitsplatz & 1-Klick-Modul-Datenübernahme
# ---------------------------------------------------------------------------
@router.get("/api/steuer/{akte_id}/arbeitsplatz")
def api_steuer_arbeitsplatz(akte_id: int):
    w = _deps()
    pmap = w._person_map()
    row = next((r for r in w._items("Steuerakten") if r["_id"] == akte_id), None)
    if not row:
        raise HTTPException(status_code=404, detail="Steuerakte nicht gefunden.")
    akte = w._ser_steuer(row, pmap)

    vorgaenge = []
    for r in w._items("Steuer_Vorgaenge"):
        plain, fach = domain_ext.decode_fach_notizen(r.get("Notizen"))
        sid = w._lid(r, "Steuerakte") or int(fach.get("_steuerakteId") or 0)
        vz_r = str(r.get("VZ") or "")
        pid_r = w._lid(r, "Person")
        if sid == akte_id or (sid == 0 and vz_r == akte["vz"] and (not akte["personId"] or not pid_r or pid_r == akte["personId"])):
            vorgaenge.append({
                "id": r["_id"], "titel": str(r.get("Title") or ""), "typ": str(r.get("Typ") or "Steuerbeleg (TaxItem)"),
                "vz": vz_r or akte["vz"], "bereich": str(r.get("Bereich") or ""),
                "datum": w._iso_date(r.get("Datum")), "betrag": w._num(r.get("Betrag")) or 0.0,
                "quelle": str(r.get("Quelle") or ""), "status": str(r.get("Status") or "Erfasst"),
                "details": _json_load(r.get("DetailsJson"), {}), "notizen": plain,
                "steuerakteId": sid or akte_id, "personId": pid_r,
            })

    fristen = [w._ser_frist(r, pmap) for r in w._items("Fristen_Aufgaben") if w._lid(r, "Steuerakte") == akte_id]
    journal = [w._ser_journal(r, pmap) for r in w._items("Schriftverkehr_Journal") if w._lid(r, "Steuerakte") == akte_id]
    auswertung = domain_ext.est_auswertung(akte, vorgaenge, today=w._today())
    return {
        "akte": akte,
        "auswertung": auswertung,
        "anlagenKatalog": domain_ext.EST_ANLAGEN_KATALOG,
        "vorgaenge": vorgaenge,
        "fristen": fristen,
        "journal": journal,
    }


@router.post("/api/steuer/{akte_id}/auto-import")
def api_steuer_auto_import(akte_id: int):
    """Übernimmt für den VZ der Steuerakte automatisch relevante Posten aus Lohn, Abwesenheiten,
    Gesundheit, Versicherungen und Nebenkosten idempotent in Steuer_Vorgaenge.
    """
    w = _deps()
    pmap, bmap = w._person_map(), w._beteiligte_map()
    row = next((r for r in w._items("Steuerakten") if r["_id"] == akte_id), None)
    if not row:
        raise HTTPException(status_code=404, detail="Steuerakte nicht gefunden.")
    akte = w._ser_steuer(row, pmap)
    vz = akte["vz"]
    pid = akte["personId"]

    all_v = [w._ser_vertrag(v, pmap, bmap) for v in w._items("Vertragsakten")]
    vertraege = [sv for sv in all_v if not pid or not sv["personId"] or sv["personId"] == pid]
    lohn_vz = [l for l in api_lohn_list(person_id=pid) if str(l.get("monat") or "").startswith(vz)]
    abw_vz = [a for a in router_call_list("abwesenheiten", person_id=pid, vertraege=vertraege) if str(a.get("von") or "").startswith(vz)]
    ges_vz = [g for g in router_call_list("gesundheit", person_id=pid, vertraege=vertraege) if str(g.get("datum") or "").startswith(vz)]
    nk_vz = [
        n for n in router_call_list("nebenkosten", person_id=pid, vertraege=vertraege)
        if str(n.get("zeitraumVon") or "").startswith(vz) or str(n.get("zeitraumBis") or "").startswith(vz)
    ]

    # Bestehende Auto-Import-Einträge anhand syncKey wiederfinden (kein Duplikat!)
    existing_by_key: dict[str, int] = {}
    for r in w._items("Steuer_Vorgaenge", fresh=True):
        det = _json_load(r.get("DetailsJson"), {})
        if isinstance(det, dict) and det.get("autoKey") and str(r.get("VZ") or "") == vz:
            existing_by_key[str(det["autoKey"])] = r["_id"]

    created, updated = 0, 0

    def _upsert_item(auto_key: str, titel: str, typ: str, bereich: str, betrag: float, quelle: str, extra_det: dict[str, Any]):
        nonlocal created, updated
        if abs(betrag) < 0.01:
            return
        det = {"autoKey": auto_key, **extra_det}
        fach_n = domain_ext.encode_fach_notizen(f"Automatisch übernommen ({quelle})", {"_steuerakteId": akte_id})
        fields: dict[str, Any] = {
            "Title": titel[:240],
            "Typ": typ,
            "VZ": vz,
            "Bereich": bereich,
            "Datum": f"{vz}-12-31T12:00:00Z",
            "Betrag": round(betrag, 2),
            "Quelle": quelle,
            "Status": "Übernommen",
            "DetailsJson": json.dumps(det, ensure_ascii=False),
            "Notizen": fach_n,
            "SteuerakteLookupId": akte_id,
        }
        if pid:
            fields["PersonLookupId"] = pid
        if auto_key in existing_by_key:
            w.get_site().update("Steuer_Vorgaenge", existing_by_key[auto_key], fields)
            updated += 1
        else:
            nid = w.get_site().create("Steuer_Vorgaenge", fields)
            existing_by_key[auto_key] = nid
            created += 1

    # 1) Lohnabrechnungen -> Anlage N Einnahmen + Anlage Vorsorgeaufwand + Kirchensteuer
    if lohn_vz:
        brutto = sum(float(x["gesamtbrutto"]) for x in lohn_vz)
        lst = sum(float(x["lohnsteuer"]) for x in lohn_vz)
        soli = sum(float(x["soli"]) for x in lohn_vz)
        kist = sum(float(x["kirchensteuer"]) for x in lohn_vz)
        sv = sum(float(x["kvAn"]) + float(x["pvAn"]) + float(x["rvAn"]) + float(x["avAn"]) for x in lohn_vz)
        _upsert_item(f"lohn-brutto-{vz}-{pid}", f"Jahresbruttolohn ({len(lohn_vz)} Lohnscheine)", "ELSTER-Beleg (TaxSlip)", "Anlage N – Einnahmen (Brutto / LSt)", brutto, "Lohnabrechnungen", {"lohnsteuer": round(lst, 2), "soli": round(soli, 2), "monate": len(lohn_vz)})
        _upsert_item(f"lohn-sv-{vz}-{pid}", f"Arbeitnehmer-Sozialversicherungsbeiträge ({vz})", "ELSTER-Beleg (TaxSlip)", "Anlage Vorsorgeaufwand", sv, "Lohnabrechnungen", {})
        if kist > 0:
            _upsert_item(f"lohn-kist-{vz}-{pid}", f"Gezahlte Kirchensteuer laut Lohnabrechnung ({vz})", "Steuerbeleg (TaxItem)", "Anlage Sonderausgaben", kist, "Lohnabrechnungen", {})

    # 2) Abwesenheiten + Arbeitsvertrag -> Homeoffice-Pauschale & Entfernungspauschale + Kontoführungspauschale
    ho_tage = int(sum(float(a.get("tage") or 0) for a in abw_vz if a.get("art") == "Homeoffice"))
    if ho_tage > 0:
        _upsert_item(f"abw-ho-{vz}-{pid}", f"Homeoffice-Pauschale ({ho_tage} Tage × 6,00 €)", "Steuerbeleg (TaxItem)", "Anlage N – Werbungskosten", min(1260.0, ho_tage * 6.0), "Abwesenheiten", {"homeofficeTage": ho_tage})
    arb_v = next((v for v in vertraege if v["typId"] == "Arbeitsvertrag" and v["status"] == "Aktiv"), None)
    if arb_v:
        km = domain.parse_euro((arb_v.get("zusatzdaten") or {}).get("entfernungKm")) or 0.0
        if km > 0:
            urlaub_krank = int(sum(float(a.get("tage") or 0) for a in abw_vz if a.get("art") in ("Urlaub", "Krankheit", "Homeoffice")))
            pendel_tage = max(0, 220 - urlaub_krank)
            pr = domain_ext.pendler_homeoffice_rechner(pendel_tage, km, 0)
            _upsert_item(f"arb-pendler-{vz}-{pid}", f"Entfernungspauschale ({pendel_tage} Tage × {km:g} km)", "Steuerbeleg (TaxItem)", "Anlage N – Werbungskosten", pr["entfernungspauschale"], "Arbeitsvertrag + Abwesenheiten", pr)
        _upsert_item(f"wk-konto-{vz}-{pid}", "Kontoführungsgebühren-Pauschale (Arbeitslohn)", "Steuerbeleg (TaxItem)", "Anlage N – Werbungskosten", 16.0, "Steuerpauschale", {})

    # 3) Gesundheit -> § 33 EStG außergewöhnliche Belastungen (Eigenanteil)
    if ges_vz:
        eigen_sum = 0.0
        for g in ges_vz:
            fd = g.get("fachdaten") or {}
            if not fd.get("steuerRelevant", True):
                continue
            kosten = float(g.get("kosten") or 0.0)
            zuz = float(g.get("zuzahlung") or 0.0)
            erst = (domain.parse_euro(fd.get("erstattetKasse")) or 0.0) + (domain.parse_euro(fd.get("erstattetZusatz")) or 0.0)
            eigen_sum += max(0.0, kosten - erst) if kosten > 0 else zuz
        _upsert_item(f"ges-33-{vz}-{pid}", f"Krankheitskosten & Zuzahlungen Eigenanteil ({len(ges_vz)} Belege)", "Steuerbeleg (TaxItem)", "Anlage Außergewöhnliche Belastungen (§ 33 EStG)", eigen_sum, "Gesundheit", {"belege": len(ges_vz)})

    # 4) Versicherungen -> Vorsorgeaufwand & beruflicher Rechtsschutz
    for ins in [v for v in vertraege if v["typId"] == "Versicherung" and v["status"] == "Aktiv"]:
        fa = domain_ext.vertrag_fachanalyse(ins, today=w._today())
        jp = fa["kostenJahr"]
        zd = ins.get("zusatzdaten") or {}
        zweig = str(zd.get("versicherungszweig") or "").lower()
        st_kat = str(zd.get("steuerlichAbsetzbar") or "")
        if "Werbungskosten" in st_kat or "rechtsschutz" in zweig:
            ant = (domain.parse_euro(zd.get("beruflicherAnteilProzent")) or 40.0) / 100.0
            _upsert_item(f"ins-wk-{ins['id']}-{vz}", f"Beruflicher Anteil {ins['titel']} ({int(ant * 100)} %)", "Steuerbeleg (TaxItem)", "Anlage N – Werbungskosten", jp * ant, f"Versicherung {ins['aktenNr']}", {})
        elif any(k in zweig for k in ("haftpflicht", "kranken", "zahn", "pflege", "berufsunf", "unfall", "leben")) and "Nicht absetzbar" not in st_kat:
            _upsert_item(f"ins-vors-{ins['id']}-{vz}", f"Versicherungsbeitrag {ins['titel']} ({ins['partner']})", "Steuerbeleg (TaxItem)", "Anlage Vorsorgeaufwand", jp, f"Versicherung {ins['aktenNr']}", {})

    # 5) Kita-Betreuungsvertrag -> Sonderausgaben (§ 10 Abs. 1 Nr. 5 EStG: 80% ab 2025)
    for kv in [v for v in vertraege if v["typId"] == "Betreuungsvertrag / Kita" and v["status"] == "Aktiv"]:
        eb = (domain.parse_euro((kv.get("zusatzdaten") or {}).get("elternbeitrag")) or kv["betrag"]) * 12.0
        if eb > 0:
            _upsert_item(f"kita-{kv['id']}-{vz}", f"Kinderbetreuungskosten {kv['titel']} (§ 10 Abs. 1 Nr. 5 EStG)", "Steuerbeleg (TaxItem)", "Anlage Sonderausgaben", eb * 0.80, f"Vertrag {kv['aktenNr']}", {"gesamtElternbeitrag": eb})

    # 6) Nebenkostenabrechnungen -> § 35a EStG Haushaltsnahe Dienstleistungen & Handwerker
    for n in nk_vz:
        pr = domain_ext.nebenkosten_pruefung(n, today=w._today())
        if pr["paragraph35aSumme"] > 0:
            _upsert_item(f"nk-35a-{n['id']}-{vz}", f"§ 35a EStG-Anteil aus Betriebskostenabrechnung ({n['titel']})", "Steuerbeleg (TaxItem)", "Anlage Haushaltsnahe Aufwendungen (§ 35a EStG)", pr["paragraph35aSumme"], "Nebenkostenabrechnung", {"steuerermaessigung20": pr["paragraph35aSteuerabzug"]})

    w._invalidate("Steuer_Vorgaenge")
    w._audit("Steuer-AutoImport", "Steuerakten", "Steuerakte", akte["aktenNr"], f"VZ {vz}: {created} neu, {updated} aktualisiert", person_id=pid)
    return {"ok": True, "vz": vz, "created": created, "updated": updated}


@router.post("/api/steuer/pendler-rechner")
async def api_steuer_pendler_rechner(request: Request):
    body = await request.json()
    return domain_ext.pendler_homeoffice_rechner(
        arbeitstage=int(body.get("arbeitstage") or 210),
        entfernung_km=domain.parse_euro(body.get("entfernungKm")) or 0.0,
        homeoffice_tage=int(body.get("homeofficeTage") or 0),
    )


@router.post("/api/steuer/{akte_id}/musterschreiben")
async def api_steuer_musterschreiben(akte_id: int, request: Request):
    w = _deps()
    body = await request.json()
    art = str(body.get("art") or "einspruch_355")
    pmap = w._person_map()
    row = next((r for r in w._items("Steuerakten") if r["_id"] == akte_id), None)
    if not row:
        raise HTTPException(status_code=404, detail="Steuerakte nicht gefunden.")
    akte = w._ser_steuer(row, pmap)
    betreff, text = domain_ext.ao_musterschreiben(art, akte, abweichungen_text=str(body.get("abweichungenText") or ""))
    journal_id = 0
    sv_nr = ""
    if body.get("imJournalSpeichern"):
        sv_nr = w._next_number("Schriftverkehr", "SV", with_year=True)
        journal_id = w.get_site().create("Schriftverkehr_Journal", {
            "Title": betreff[:240],
            "SvNr": sv_nr,
            "Datum": gdate(w._today()),
            "Richtung": "Ausgehend",
            "Kanal": str(body.get("kanal") or "ELSTER / Mein ELSTER"),
            "Partner": akte["finanzamt"] or "Finanzamt",
            "Aktenzeichen": akte["steuernummer"],
            "Status": "Entwurf",
            "Inhalt": text,
            "SteuerakteLookupId": akte_id,
            **({"PersonLookupId": akte["personId"]} if akte["personId"] else {}),
        })
        w._invalidate("Schriftverkehr_Journal")
    return {
        "betreff": betreff,
        "text": text,
        "empfaenger": akte["finanzamt"] or "Finanzamt",
        "steuernummer": akte["steuernummer"],
        "journalId": journal_id,
        "svNr": sv_nr,
    }


# ---------------------------------------------------------------------------
# Universelle Elektronische Akte (eAkte) & Zentraler eAkten-Schrank (DMS)
# ---------------------------------------------------------------------------
EAKTE_REGISTER_KATALOG: dict[str, list[str]] = {
    "vertraege": [
        "01 Hauptvertrag & Police",
        "02 Nachträge & Tarifwechsel",
        "03 Abrechnungen & Rechnungen",
        "04 Kündigung & Schriftverkehr",
    ],
    "rechnungen": [
        "01 Eingangsrechnung / Originalbeleg",
        "02 Zahlungsnachweis / Überweisung",
        "03 Mahnung / Ratenvereinbarung",
        "04 Prüfvermerke & Korrespondenz",
    ],
    "lohn": [
        "01 Lohn-/Gehaltsabrechnung",
        "02 Lohnsteuerbescheinigung & SV-Meldung",
        "03 Arbeitsvertrag & Zusatzvereinbarungen",
        "04 Zeitnachweise & Nachberechnungen",
    ],
    "abwesenheiten": [
        "01 Urlaubsantrag & Genehmigung",
        "02 eAU / Arbeitsunfähigkeitsbescheinigung",
        "03 Arbeitgeber-Korrespondenz",
    ],
    "versicherungen": [
        "01 Versicherungsschein (Police)",
        "02 Bedingungen (AVB) & Produktinformationsblatt",
        "03 Beitragsrechnungen & Nachträge",
        "04 Schadensakten & Regulierungen",
    ],
    "schaeden": [
        "01 Schadensmeldung & Hergang",
        "02 Fotos & Beweisdokumentation",
        "03 Kostenvoranschläge & Rechnungen",
        "04 Regulierungsbescheid & Auszahlung",
    ],
    "gesundheit": [
        "01 Arztrechnung (GOÄ/GOZ) & Rezept",
        "02 Heil- & Kostenplan / Befunde",
        "03 Erstattungsabrechnung GKV/PKV/Zusatz",
        "04 Zuzahlungsquittungen (§ 62 SGB V)",
    ],
    "zaehler": [
        "01 Zählerfotos & Ableseprotokolle",
        "02 Jahresverbrauchsabrechnungen",
        "03 Zählerwechsel-Belege",
    ],
    "nebenkosten": [
        "01 Betriebskostenabrechnung",
        "02 Einzelbelege & Heizkostenverteiler",
        "03 Prüfprotokoll & Widerspruch (§ 556 BGB)",
        "04 § 35a EStG Bescheinigung",
    ],
    "kredite": [
        "01 Darlehensvertrag & Tilgungsplan",
        "02 Jahreskontoauszüge & Zinsbescheinigung",
        "03 Sondertilgungen & Sicherheiten",
    ],
    "inventar": [
        "01 Kaufbeleg / Rechnung",
        "02 Garantiezertifikat & Seriennummer",
        "03 Fotos (Hausrat-Dokumentation)",
    ],
    "leistungen": [
        "01 Hauptantrag, WBA & VÄM",
        "02 Bewilligungs- & Änderungsbescheide",
        "03 Einkommens- & Kontoauszüge (§ 60 SGB I)",
        "04 Miet-, Heiz- & KdU-Nachweise (§ 22)",
        "05 Widersprüche, Eilanträge & Sozialgericht",
        "06 Anhörungen, Sendeberichte & Aktenvermerke",
    ],
    "bescheide": [
        "01 Original-Bescheid & Berechnungsbogen",
        "02 Zustellnachweis / Briefumschlag",
        "03 Prüfvermerk & Rechtsbehelf",
    ],
    "rechtsbehelfe": [
        "01 Widerspruchs- / Klageschrift",
        "02 Qualifizierter Fax-Sendebericht / Zugang",
        "03 Stellungnahmen & Akteneinsicht",
        "04 Widerspruchsbescheid / Beschluss / Urteil",
    ],
    "steuer": [
        "01 Steuererklärung & ELSTER-Übertragungsprotokoll",
        "02 ELSTER-VaSt Bescheinigungen (Lohn/Rente/KV)",
        "03 Belege Werbungskosten, § 33 agB & § 35a",
        "04 Einkommensteuerbescheid & Abweichungsprüfung",
        "05 Einspruch (§ 355 AO) & Finanzamts-Schriftverkehr",
    ],
    "beteiligte": [
        "01 Stammdaten, Vollmachten & SEPA-Mandat",
        "02 Schriftverkehr, Sendeberichte & Bescheinigungen",
    ],
}

EAKTE_MODUL_META: dict[str, tuple[str, str, str, tuple[str, ...]]] = {
    "vertraege": ("Vertragsakten", "Vertrags-eAkte", "Vertragsakten", ("AktenNr", "Vertragsnummer")),
    "versicherungen": ("Vertragsakten", "Versicherungs-eAkte", "Vertragsakten", ("AktenNr", "Vertragsnummer")),
    "rechnungen": ("Rechnungen", "Rechnungs-eAkte", "eAkten/Rechnungen", ("RechnungsNr", "Rechnungsnummer")),
    "ratenplaene": ("Ratenplaene", "Ratenplan-eAkte", "eAkten/Ratenplaene", ("PlanNr", "Aktenzeichen")),
    "lohn": ("Lohnabrechnungen", "Personal- & Lohn-eAkte", "eAkten/Personal_Lohn", ("Monat", "Arbeitgeber")),
    "abwesenheiten": ("Abwesenheiten", "Abwesenheits-eAkte", "eAkten/Abwesenheiten", ("Art",)),
    "schaeden": ("Versicherungen_Schaeden", "Schadens-eAkte", "eAkten/Schaeden", ("SchadensNr", "Aktenzeichen")),
    "gesundheit": ("Gesundheit", "Gesundheits-eAkte", "eAkten/Gesundheit", ("Art", "ICD")),
    "zaehler": ("Zaehler", "Zähler-eAkte", "eAkten/Zaehler", ("Zaehlernummer", "Medium")),
    "nebenkosten": ("Nebenkostenabrechnungen", "Nebenkosten-eAkte", "eAkten/Nebenkosten", ("Status",)),
    "kredite": ("Kredite", "Kredit-eAkte", "eAkten/Kredite", ("Vertragsnummer", "Glaeubiger")),
    "inventar": ("Inventar", "Inventar-eAkte", "eAkten/Inventar", ("InventarNr", "Seriennummer")),
    "budgets": ("Budgets_Kostenstellen", "Budget-eAkte", "eAkten/Budgets", ("Kostenstelle",)),
    "leistungen": ("Leistungsakten", "Sozial- & Fall-eAkte", "Leistungsakten", ("AktenNr", "Aktenzeichen")),
    "bescheide": ("Bescheide", "Bescheid-eAkte", "eAkten/Bescheide", ("Bescheidart",)),
    "rechtsbehelfe": ("Rechtsbehelfe", "Rechtsbehelfs-eAkte", "eAkten/Rechtsbehelfe", ("RbNr", "Aktenzeichen")),
    "fristen": ("Fristen_Aufgaben", "Fristen-eAkte", "eAkten/Fristen", ("Art",)),
    "forderungen": ("Zahlungen_Forderungen", "Forderungs-eAkte", "eAkten/Forderungen", ("Art", "Aktenzeichen")),
    "zahlungen": ("Zahlungen_Forderungen", "Forderungs-eAkte", "eAkten/Forderungen", ("Art", "Aktenzeichen")),
    "bg-mitglieder": ("BG_Mitglieder", "BG-Mitglieds-eAkte", "eAkten/BG_Mitglieder", ("Rolle",)),
    "checkliste": ("Checkliste_Mitwirkung", "Mitwirkungs-eAkte", "eAkten/Mitwirkung", ("Gruppe",)),
    "anhoerungen-sanktionen": ("Anhoerungen_Sanktionen", "Anhörungs-eAkte", "eAkten/Anhoerungen", ("Typ",)),
    "steuer": ("Steuerakten", "Steuer-eAkte", "Steuerakten", ("AktenNr", "Steuernummer")),
    "steuer-vorgaenge": ("Steuer_Vorgaenge", "Steuerbeleg-eAkte", "eAkten/Steuerbelege", ("VZ", "Bereich")),
    "beteiligte": ("Beteiligte_Kontakte", "Kontakt- & Korrespondenz-eAkte", "eAkten/Beteiligte", ("Kundennummer", "Aktenzeichen")),
}


def _safe_folder_seg(val: str) -> str:
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", str(val or "").strip())
    return re.sub(r"\s+", " ", s).strip(" .")[:90] or "Akte"


def _resolve_eakte_context(modul: str, record_id: int, w) -> dict[str, Any]:
    meta = EAKTE_MODUL_META.get(modul)
    if not meta:
        raise HTTPException(status_code=400, detail=f"Unbekanntes eAkten-Modul: {modul}")
    sp_list, label, folder_root, nr_cols = meta
    row = next((r for r in w._items(sp_list) if r["_id"] == record_id), None)
    if not row:
        raise HTTPException(status_code=404, detail=f"{label} #{record_id} nicht gefunden.")
    akten_nr = next((str(row.get(c) or "").strip() for c in nr_cols if row.get(c)), f"{modul.upper()[:3]}-{record_id:04d}")
    titel = str(row.get("Title") or akten_nr).strip()
    existing_pfad = str(row.get("OrdnerPfad") or "").strip().strip("/")
    ordner_pfad = existing_pfad or f"{folder_root}/{_safe_folder_seg(f'{akten_nr}_{titel}')}"
    person_id = w._lid(row, "Person")
    plain_n, fach_n = domain_ext.decode_fach_notizen(row.get("Notizen"))
    vertrag_id = record_id if sp_list == "Vertragsakten" else (w._lid(row, "Vertrag") or int(fach_n.get("_vertragId") or 0))
    leistungsakte_id = record_id if sp_list == "Leistungsakten" else (w._lid(row, "Leistungsakte") or int(fach_n.get("_leistungsakteId") or 0))
    steuerakte_id = record_id if sp_list == "Steuerakten" else (w._lid(row, "Steuerakte") or int(fach_n.get("_steuerakteId") or 0))
    regs = EAKTE_REGISTER_KATALOG.get(modul) or [
        "01 Hauptdokumente & Nachweise",
        "02 Abrechnungen & Belege",
        "03 Schriftverkehr & Vermerke",
    ]
    return {
        "modul": modul,
        "spList": sp_list,
        "akteTypLabel": label,
        "recordId": record_id,
        "aktenNr": akten_nr,
        "titel": titel,
        "ordnerPfad": ordner_pfad,
        "personId": person_id,
        "vertragId": vertrag_id,
        "leistungsakteId": leistungsakte_id,
        "steuerakteId": steuerakte_id,
        "registerKatalog": regs,
        "row": row,
    }


def _collect_eakte_files(ctx: dict[str, Any], ablage_rows: list[dict[str, Any]], w) -> list[dict[str, Any]]:
    target_prefix = ctx["ordnerPfad"].strip("/")
    row = ctx["row"]
    direct_drv_id = str(row.get("DriveItemId") or "").strip()
    seen_drv: set[str] = set()
    raw_hits: list[dict[str, Any]] = []

    for it in ablage_rows:
        d = it.get("_drive") or {}
        if "folder" in d:
            continue
        drv_id = str(d.get("id") or "")
        parent_p = str((d.get("parentReference") or {}).get("path") or "")
        # SharePoint parentReference.path hat Form "/drives/.../root:/Ordner/Unterordner"
        rel_p = parent_p.split("root:/", 1)[1].strip("/") if "root:/" in parent_p else parent_p.strip("/")
        plain_doc, fach_doc = domain_ext.decode_fach_notizen(it.get("Notizen"))

        in_folder = bool(target_prefix) and (rel_p == target_prefix or rel_p.startswith(target_prefix + "/"))
        explicit_tag = fach_doc.get("_eakteKey") == f"{ctx['modul']}:{ctx['recordId']}"
        direct_match = bool(direct_drv_id) and drv_id == direct_drv_id
        lookup_match = (
            (ctx["spList"] == "Vertragsakten" and w._lid(it, "Vertrag") == ctx["recordId"])
            or (ctx["spList"] == "Leistungsakten" and w._lid(it, "Leistungsakte") == ctx["recordId"])
            or (ctx["spList"] == "Steuerakten" and w._lid(it, "Steuerakte") == ctx["recordId"])
        )
        if not (in_folder or explicit_tag or direct_match or lookup_match):
            continue
        if drv_id and drv_id in seen_drv:
            continue
        if drv_id:
            seen_drv.add(drv_id)

        # Registerblatt ableiten
        reg = str(fach_doc.get("register") or "")
        if not reg and in_folder and rel_p != target_prefix:
            sub = rel_p[len(target_prefix):].strip("/").split("/")[0]
            reg = next((rk for rk in ctx["registerKatalog"] if _safe_folder_seg(rk) == sub or rk.startswith(sub[:2])), sub)
        if not reg:
            reg = ctx["registerKatalog"][0]

        fname = str(d.get("name") or it.get("FileLeafRef") or it.get("Title") or "Dokument.pdf")
        raw_hits.append({
            "id": it["_id"],
            "driveItemId": drv_id,
            "name": fname,
            "size": int(d.get("size") or 0),
            "webUrl": str(d.get("webUrl") or ""),
            "streamUrl": f"/api/datei/{drv_id}?name={fname}&inline=true" if drv_id else "",
            "downloadUrl": f"/api/datei/{drv_id}?name={fname}&inline=false" if drv_id else "",
            "register": reg,
            "dokumentart": str(it.get("Dokumentart") or fach_doc.get("dokumentart") or "Beleg / Dokument"),
            "datum": w._iso_date(it.get("Dokumentdatum")) or str(fach_doc.get("datum") or "") or str(d.get("createdDateTime") or "")[:10],
            "notiz": plain_doc,
            "created": str(d.get("createdDateTime") or it.get("_created") or ""),
        })

    # Falls eine Rechnung einen BelegLink/Dateiname besitzt, der noch nicht in Ablage gemappt war
    if not raw_hits and direct_drv_id:
        fname = str(row.get("Dateiname") or "Beleg.pdf")
        url_raw = row.get("BelegLink")
        b_url = url_raw.get("Url", "") if isinstance(url_raw, dict) else str(url_raw or "")
        raw_hits.append({
            "id": 0,
            "driveItemId": direct_drv_id,
            "name": fname,
            "size": 0,
            "webUrl": b_url,
            "streamUrl": f"/api/datei/{direct_drv_id}?name={fname}&inline=true",
            "downloadUrl": f"/api/datei/{direct_drv_id}?name={fname}&inline=false",
            "register": ctx["registerKatalog"][0],
            "dokumentart": str(row.get("Belegart") or "Originalbeleg"),
            "datum": w._iso_date(row.get("Rechnungsdatum")) or "",
            "notiz": "",
            "created": "",
        })

    # Chronologische Paginierung (Blatt 001 .. Blatt N wie in echter Behörden-/Kanzlei-eAkte)
    raw_hits.sort(key=lambda x: (x["datum"] or x["created"] or "", x["id"]))
    for idx, blatt in enumerate(raw_hits, start=1):
        blatt["blattNr"] = f"Bl. {idx:03d}"
    raw_hits.reverse()  # Neueste Blätter oben in der Anzeige, Blatt-Nr. bleibt aktenfest!
    return raw_hits


@router.get("/api/eakte/baum")
def api_eakte_baum(person_id: int = Query(0, alias="personId")):
    """Liefert den zentralen eAkten-Schrank über alle Aktenbereiche inkl. Blattanzahl."""
    w = _deps()
    pid_f = person_id if isinstance(person_id, int) else 0
    ablage_rows = w._items("Ablage", expand_drive=True)

    gruppen_spec = [
        ("Vertrags- & Policen-eAkten", "vertraege"),
        ("Sozial- & Fall-eAkten (PROSOZ/A2LL)", "leistungen"),
        ("Steuer-eAkten (AO/EStG)", "steuer"),
        ("Personal- & Lohn-eAkten", "lohn"),
        ("Schadens-eAkten", "schaeden"),
        ("Gesundheits-eAkten", "gesundheit"),
        ("Nebenkosten- & Zähler-eAkten", "nebenkosten"),
        ("Rechnungs- & Kredit-eAkten", "rechnungen"),
    ]
    gruppen = []
    gesamt_akten = 0
    gesamt_blaetter = 0
    for g_titel, mod in gruppen_spec:
        sp_list = EAKTE_MODUL_META[mod][0]
        akten_out = []
        for r in w._items(sp_list):
            if pid_f and not _match_p(r, pid_f, w):
                continue
            ctx = _resolve_eakte_context(mod, r["_id"], w)
            blaetter = _collect_eakte_files(ctx, ablage_rows, w)
            akten_out.append({
                "modul": mod,
                "recordId": r["_id"],
                "aktenNr": ctx["aktenNr"],
                "titel": ctx["titel"],
                "status": str(r.get("Status") or r.get("Art") or "Aktiv"),
                "ordnerPfad": ctx["ordnerPfad"],
                "anzahlBlaetter": len(blaetter),
                "letztesBlattAm": blaetter[0]["datum"] if blaetter else "",
            })
        gesamt_akten += len(akten_out)
        gesamt_blaetter += sum(a["anzahlBlaetter"] for a in akten_out)
        gruppen.append({
            "gruppe": g_titel,
            "modul": mod,
            "aktenAnzahl": len(akten_out),
            "blaetterAnzahl": sum(a["anzahlBlaetter"] for a in akten_out),
            "akten": akten_out[:60],
        })
    return {
        "gesamtAkten": gesamt_akten,
        "gesamtBlaetter": gesamt_blaetter,
        "gruppen": gruppen,
    }


@router.get("/api/eakte/{modul}/{record_id}")
def api_eakte_detail(modul: str, record_id: int):
    w = _deps()
    ctx = _resolve_eakte_context(modul, record_id, w)
    ablage_rows = w._items("Ablage", fresh=True, expand_drive=True)
    blaetter = _collect_eakte_files(ctx, ablage_rows, w)

    pmap = w._person_map()
    vermerke = []
    eakte_key = f"{modul}:{record_id}"
    for j in w._items("Schriftverkehr_Journal"):
        _, j_fach = domain_ext.decode_fach_notizen(j.get("Inhalt"))
        linked = (
            j_fach.get("_eakteKey") == eakte_key
            or (ctx["spList"] == "Vertragsakten" and w._lid(j, "Vertrag") == record_id)
            or (ctx["spList"] == "Leistungsakten" and w._lid(j, "Leistungsakte") == record_id)
            or (ctx["spList"] == "Steuerakten" and w._lid(j, "Steuerakte") == record_id)
        )
        if linked:
            ser_j = w._ser_journal(j, pmap)
            plain_in, _ = domain_ext.decode_fach_notizen(j.get("Inhalt"))
            ser_j["inhalt"] = plain_in
            vermerke.append(ser_j)
    vermerke.sort(key=lambda x: x["datum"] or "", reverse=True)

    return {
        "modul": modul,
        "recordId": record_id,
        "akteTypLabel": ctx["akteTypLabel"],
        "aktenNr": ctx["aktenNr"],
        "titel": ctx["titel"],
        "ordnerPfad": ctx["ordnerPfad"],
        "ordnerUrl": f"{w.get_site().web_url}/Freigegebene%20Dokumente/{ctx['ordnerPfad']}",
        "registerKatalog": ctx["registerKatalog"],
        "blaetter": blaetter,
        "vermerke": vermerke,
    }


@router.post("/api/eakte/{modul}/{record_id}/upload")
async def api_eakte_upload(
    modul: str,
    record_id: int,
    files: list[UploadFile] = File(...),
    register: str = Form(""),
    dokumentart: str = Form("Beleg / Nachweis"),
    datum: str = Form(""),
    notiz: str = Form(""),
):
    """Lädt ein oder mehrere Dokumente mit unverändertem Originaldateinamen direkt in das gewählte Registerblatt der eAkte."""
    w = _deps()
    ctx = _resolve_eakte_context(modul, record_id, w)
    reg_clean = register.strip() or ctx["registerKatalog"][0]
    target_folder = f"{ctx['ordnerPfad'].strip('/')}/{_safe_folder_seg(reg_clean)}"
    uploaded = []
    try:
        site = w.get_site()
        for f in files:
            data = await f.read()
            orig_name = domain.safe_filename(f.filename or "Dokument.pdf")
            up = site.upload(target_folder, orig_name, data)
            drv_id = str(up.get("id") or "")
            meta_fields: dict[str, Any] = {
                "Kategorie": ctx["akteTypLabel"],
                "Dokumentart": dokumentart,
                "Aktenzeichen": ctx["aktenNr"],
                "Notizen": domain_ext.encode_fach_notizen(notiz, {
                    "_eakteKey": f"{modul}:{record_id}",
                    "register": reg_clean,
                    "dokumentart": dokumentart,
                    "datum": datum,
                }),
            }
            if datum:
                meta_fields["Dokumentdatum"] = w._gdate_str(datum)
            if ctx["personId"]:
                meta_fields["PersonLookupId"] = ctx["personId"]
            if ctx["vertragId"]:
                meta_fields["VertragLookupId"] = ctx["vertragId"]
            if ctx["leistungsakteId"]:
                meta_fields["LeistungsakteLookupId"] = ctx["leistungsakteId"]
            if ctx["steuerakteId"]:
                meta_fields["SteuerakteLookupId"] = ctx["steuerakteId"]
            if drv_id:
                try:
                    li_id = site.list_item_id(drv_id)
                    if li_id:
                        site.update("Ablage", li_id, meta_fields)
                except Exception:  # noqa: BLE001
                    pass
            uploaded.append({"name": up.get("name", orig_name), "driveItemId": drv_id, "register": reg_clean})

        # Bei Rechnungen ohne bisherigen Beleg direkt den ersten eAkten-Beleg als Hauptbeleg verknüpfen
        if ctx["spList"] == "Rechnungen" and uploaded and not ctx["row"].get("DriveItemId"):
            u0 = uploaded[0]
            site.update("Rechnungen", record_id, {"DriveItemId": u0["driveItemId"], "Dateiname": u0["name"]})
            w._invalidate("Rechnungen")

        w._invalidate("Ablage")
        w._audit("eAkte-Upload", ctx["akteTypLabel"], ctx["aktenNr"], reg_clean, f"{len(uploaded)} Dokument(e) zur eAkte genommen")
        return {"ok": True, "uploaded": uploaded}
    except Exception as exc:  # noqa: BLE001
        w._handle_graph_err(exc, "eAkte-Upload fehlgeschlagen")


@router.post("/api/eakte/{modul}/{record_id}/vermerk")
async def api_eakte_vermerk(modul: str, record_id: int, request: Request):
    """Heftet einen Aktenvermerk, Telefonnotiz oder Verfügung revisionssicher zur eAkte."""
    w = _deps()
    ctx = _resolve_eakte_context(modul, record_id, w)
    body = await request.json()
    titel = str(body.get("titel") or "Aktenvermerk").strip()[:240]
    art = str(body.get("kanal") or "Aktenvermerk")
    inhalt_plain = str(body.get("inhalt") or "").strip()
    sv_nr = w._next_number("Schriftverkehr", "AV", with_year=True)
    fields: dict[str, Any] = {
        "Title": titel,
        "SvNr": sv_nr,
        "Datum": w._gdate_str(body.get("datum")) or gdate(w._today()),
        "Richtung": str(body.get("richtung") or "Intern / Notiz"),
        "Kanal": art,
        "Partner": str(body.get("partner") or ""),
        "Aktenzeichen": ctx["aktenNr"],
        "Status": str(body.get("status") or "Dokumentiert"),
        "Inhalt": domain_ext.encode_fach_notizen(inhalt_plain, {"_eakteKey": f"{modul}:{record_id}"}),
    }
    if ctx["personId"]:
        fields["PersonLookupId"] = ctx["personId"]
    if ctx["vertragId"]:
        fields["VertragLookupId"] = ctx["vertragId"]
    if ctx["leistungsakteId"]:
        fields["LeistungsakteLookupId"] = ctx["leistungsakteId"]
    if ctx["steuerakteId"]:
        fields["SteuerakteLookupId"] = ctx["steuerakteId"]
    jid = w.get_site().create("Schriftverkehr_Journal", fields)
    w._invalidate("Schriftverkehr_Journal")
    return {"ok": True, "id": jid, "svNr": sv_nr}


@router.delete("/api/eakte/datei/{drive_item_id}")
def api_eakte_datei_delete(drive_item_id: str):
    w = _deps()
    try:
        w.get_site().delete_drive_item(drive_item_id)
        w._invalidate("Ablage")
        w._audit("eAkte-Blatt entfernt", "DMS", "Ablage", drive_item_id, "")
        return {"ok": True}
    except Exception as exc:  # noqa: BLE001
        w._handle_graph_err(exc, "Dokument konnte nicht aus eAkte entfernt werden")

"""FastAPI-Backend für InvoiceDesk & Leistungsakten (SharePoint-Online / Microsoft Graph)."""
from __future__ import annotations

import base64
import csv
import hmac
import io
import json
import logging
import os
import re
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote
from zoneinfo import ZoneInfo

import yaml
from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles

from . import aktentypen, berichte, domain, domain_ext, m365_integrations, routes_ext, schreiben
from .analysis import analyse_text, extract_text
from .graph import Graph, GraphError, Site, gdate

log = logging.getLogger("portal.web")
logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s: %(message)s")

BASE_DIR = Path(__file__).resolve().parent.parent
RULES_PATH = BASE_DIR / "rules.yaml"
STATIC_DIR = BASE_DIR / "frontend" / "dist"


def _load_rules() -> dict[str, Any]:
    if RULES_PATH.exists():
        return yaml.safe_load(RULES_PATH.read_text(encoding="utf-8")) or {}
    return {}


def _build_site() -> Site:
    tenant = os.environ["GRAPH_TENANT_ID"]
    client_id = os.environ["GRAPH_CLIENT_ID"]
    client_secret = os.environ["GRAPH_CLIENT_SECRET"]
    host = os.environ.get("SP_SITE_HOST", "familiefreiheit.sharepoint.com")
    path = os.environ.get("SP_SITE_PATH", "/sites/invoicedesk-portal")
    return Site(Graph(tenant, client_id, client_secret), host, path)


app = FastAPI(title="InvoiceDesk & Leistungsakten", version="2.0.0")
app.include_router(routes_ext.router)


@app.middleware("http")
async def basic_auth_middleware(request: Request, call_next):
    auth_mode = os.environ.get("AUTH_MODE", "easyauth").strip().lower()
    if auth_mode in ("basic", "password") and request.url.path != "/healthz":
        expected_user = os.environ.get("AUTH_USER", "").strip()
        expected_pass = os.environ.get("AUTH_PASS", "")
        authorized = False
        auth_header = request.headers.get("authorization", "")
        if expected_user and expected_pass and auth_header.lower().startswith("basic "):
            try:
                decoded = base64.b64decode(auth_header[6:].strip()).decode("utf-8")
                user, sep, password = decoded.partition(":")
                if sep and hmac.compare_digest(user, expected_user) and hmac.compare_digest(password, expected_pass):
                    authorized = True
            except Exception:  # noqa: BLE001
                authorized = False
        if not authorized:
            return Response(
                content="Anmeldung erforderlich.",
                status_code=401,
                headers={"WWW-Authenticate": 'Basic realm="InvoiceDesk Portal", charset="UTF-8"'},
            )
    return await call_next(request)


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    return response


_LOCK = threading.RLock()
_SITE_HOLDER: dict[str, Any] = {"site": None, "rules": _load_rules(), "rules_ts": 0.0}
_CACHE: dict[str, tuple[float, list[dict]]] = {}
CACHE_TTL = float(os.environ.get("LIST_CACHE_TTL", "12"))


def get_site() -> Site:
    with _LOCK:
        if _SITE_HOLDER["site"] is None:
            _SITE_HOLDER["site"] = _build_site()
        return _SITE_HOLDER["site"]


def get_rules() -> dict[str, Any]:
    now = time.time()
    if now - _SITE_HOLDER["rules_ts"] > 120:
        rules = _load_rules()
        try:
            raw = get_site().read_system_file("rules.yaml")
            if raw:
                remote = yaml.safe_load(raw.decode("utf-8")) or {}
                if isinstance(remote, dict):
                    rules.update(remote)
        except Exception:  # noqa: BLE001
            pass
        _SITE_HOLDER["rules"] = rules
        _SITE_HOLDER["rules_ts"] = now
    return _SITE_HOLDER["rules"]


def _tz() -> ZoneInfo:
    name = (get_rules().get("einstellungen") or {}).get("zeitzone") or "Europe/Berlin"
    try:
        return ZoneInfo(name)
    except Exception:  # noqa: BLE001
        return ZoneInfo("Europe/Berlin")


def _today() -> date:
    return datetime.now(_tz()).date()


def _items(name: str, *, fresh: bool = False, expand_drive: bool = False) -> list[dict]:
    key = f"{name}:{'d' if expand_drive else 'f'}"
    now = time.time()
    if not fresh and key in _CACHE and now - _CACHE[key][0] < CACHE_TTL:
        return _CACHE[key][1]
    rows = get_site().items(name, expand_drive=expand_drive)
    _CACHE[key] = (now, rows)
    return rows


def _invalidate(*names: str) -> None:
    if not names:
        _CACHE.clear()
        return
    for n in names:
        _CACHE.pop(f"{n}:f", None)
        _CACHE.pop(f"{n}:d", None)


def _lid(row: dict, base: str) -> int:
    for k in (f"{base}LookupId", f"{base}LookupLookupId"):
        v = row.get(k)
        if v not in (None, "", 0, "0"):
            try:
                return int(v)
            except (TypeError, ValueError):
                pass
    return 0


def _iso_date(v: Any) -> str:
    s = str(v or "").strip()
    if not s:
        return ""
    return s[:10]


def _parse_date(v: Any) -> date | None:
    s = _iso_date(v)
    if not s:
        return None
    try:
        return date.fromisoformat(s)
    except ValueError:
        return None


def _gdate_str(v: Any) -> str | None:
    d = _parse_date(v)
    return gdate(d) if d else None


def _num(v: Any) -> float | None:
    return domain.parse_euro(v)


def _bool(v: Any) -> bool:
    if isinstance(v, bool):
        return v
    return str(v or "").strip().lower() in ("1", "true", "ja", "yes", "on")


def _mask_iban(iban: str) -> str:
    s = re.sub(r"\s+", "", str(iban or "")).upper()
    if len(s) < 8:
        return s
    return f"{s[:4]} •••• •••• {s[-4:]}"


def _audit(aktion: str, modul: str, objekt_typ: str, objekt_nr: str = "", details: str = "", benutzer: str = "Portal", person_id: int = 0) -> None:
    try:
        fields: dict[str, Any] = {
            "Title": f"{aktion} ({objekt_nr or objekt_typ})"[:250],
            "Zeitpunkt": datetime.now(ZoneInfo("UTC")).isoformat(),
            "Modul": modul,
            "Aktion": aktion,
            "ObjektTyp": objekt_typ,
            "ObjektNr": objekt_nr,
            "Benutzer": benutzer,
            "Details": details[:1000],
        }
        if person_id:
            fields["PersonLookupId"] = person_id
        get_site().create("Protokoll_Audit", fields)
        _invalidate("Protokoll_Audit")
    except Exception as exc:  # noqa: BLE001
        log.warning("Audit-Eintrag fehlgeschlagen: %s", exc)


def _next_number(key: str, default_prefix: str, *, with_year: bool = False) -> str:
    jahr = _today().year if with_year else 0
    rows = _items("Nummernkreise", fresh=True)
    match = next(
        (r for r in rows if str(r.get("Title") or "").strip().lower() == key.lower() and int(r.get("Jahr") or 0) == jahr),
        None,
    )
    if match:
        prefix = str(match.get("Praefix") or default_prefix)
        seq = int(match.get("AktuelleNummer") or 0) + 1
        pad = int(match.get("Stellen") or 4)
        get_site().update("Nummernkreise", match["_id"], {"AktuelleNummer": seq})
    else:
        prefix = default_prefix
        seq = 1
        pad = 4
        get_site().create("Nummernkreise", {
            "Title": key,
            "Praefix": prefix,
            "Jahr": jahr,
            "AktuelleNummer": seq,
            "Stellen": pad,
        })
    _invalidate("Nummernkreise")
    return domain.format_nummer(prefix, jahr or None, seq, pad)


def _match_person(row: dict, person_id: int) -> bool:
    if not person_id:
        return True
    pid = _lid(row, "Person")
    return pid == person_id


def _person_map() -> dict[int, str]:
    return {r["_id"]: str(r.get("Title") or f"Person #{r['_id']}") for r in _items("Personen_Haushalte")}


def _beteiligte_map() -> dict[int, dict]:
    return {r["_id"]: _ser_beteiligter(r) for r in _items("Beteiligte_Kontakte")}


def _handle_graph_err(exc: Exception, fallback: str = "SharePoint-Zugriff fehlgeschlagen"):
    if isinstance(exc, GraphError):
        log.error("%s: %s", fallback, exc)
        raise HTTPException(status_code=502 if exc.status >= 500 else exc.status, detail=f"{fallback}: {exc}") from exc
    if isinstance(exc, HTTPException):
        raise exc
    log.exception("%s", fallback)
    raise HTTPException(status_code=500, detail=f"{fallback}: {exc}") from exc


# ---------------------------------------------------------------------------
# Serialisierer
# ---------------------------------------------------------------------------
def _ser_person(r: dict) -> dict:
    return {
        "id": r["_id"],
        "name": str(r.get("Title") or ""),
        "kuerzel": str(r.get("Kuerzel") or ""),
        "typ": str(r.get("Typ") or "Person"),
        "rolle": str(r.get("Rolle") or "Hauptperson"),
        "haushalt": str(r.get("Haushalt") or "Haupthaushalt"),
        "geburtsdatum": _iso_date(r.get("Geburtsdatum")),
        "steuerId": str(r.get("SteuerId") or ""),
        "standardIbanMaskiert": _mask_iban(str(r.get("StandardIban") or "")),
        "standardBic": str(r.get("StandardBic") or ""),
        "hatBankdaten": bool(str(r.get("StandardIban") or "").strip()),
        "email": str(r.get("Email") or ""),
        "aktiv": _bool(r.get("Aktiv", True)),
        "notizen": str(r.get("Notizen") or ""),
    }


def _ser_beteiligter(r: dict) -> dict:
    return {
        "id": r["_id"],
        "name": str(r.get("Title") or ""),
        "art": str(r.get("Art") or "Behörde"),
        "kategorie": str(r.get("Kategorie") or "Sonstiges"),
        "kundennummer": str(r.get("Kundennummer") or ""),
        "aktenzeichen": str(r.get("Aktenzeichen") or ""),
        "anschrift": str(r.get("Anschrift") or ""),
        "email": str(r.get("Email") or ""),
        "telefon": str(r.get("Telefon") or ""),
        "fax": str(r.get("Fax") or ""),
        "ibanMaskiert": _mask_iban(str(r.get("Iban") or "")),
        "iban": str(r.get("Iban") or ""),
        "bic": str(r.get("Bic") or ""),
        "notizen": str(r.get("Notizen") or ""),
    }


def _ser_rechnung(r: dict, pmap: dict[int, str], bmap: dict[int, dict]) -> dict:
    pid = _lid(r, "Person")
    bid = _lid(r, "Beteiligter")
    vid = _lid(r, "Vertrag")
    fid = _lid(r, "Leistungsakte")
    url_raw = r.get("BelegLink")
    beleg_url = url_raw.get("Url", "") if isinstance(url_raw, dict) else str(url_raw or "")
    zusatz_raw = r.get("ZusatzdatenJson") or ""
    try:
        zusatz = json.loads(zusatz_raw) if isinstance(zusatz_raw, str) and zusatz_raw.strip() else (zusatz_raw if isinstance(zusatz_raw, dict) else {})
    except ValueError:
        zusatz = {}
    return {
        "id": r["_id"],
        "rechnungsNr": str(r.get("RechnungsNr") or ""),
        "titel": str(r.get("Title") or ""),
        "belegart": str(r.get("Belegart") or "Rechnung"),
        "glaeubiger": str(r.get("Glaeubiger") or bmap.get(bid, {}).get("name", "")),
        "rechnungsnummer": str(r.get("Rechnungsnummer") or ""),
        "rechnungsdatum": _iso_date(r.get("Rechnungsdatum")),
        "faelligAm": _iso_date(r.get("FaelligAm")),
        "betrag": _num(r.get("Betrag")) or 0.0,
        "status": str(r.get("Status") or "Offen"),
        "sepaFreigegeben": _bool(r.get("SepaFreigegeben")),
        "sepaFreigabeAm": _iso_date(r.get("SepaFreigabeAm")),
        "sepaLaufId": _lid(r, "SepaLauf"),
        "iban": str(r.get("Iban") or ""),
        "ibanMaskiert": _mask_iban(str(r.get("Iban") or "")),
        "bic": str(r.get("Bic") or ""),
        "verwendungszweck": str(r.get("Verwendungszweck") or ""),
        "periode": str(r.get("Periode") or ""),
        "belegLink": beleg_url,
        "driveItemId": str(r.get("DriveItemId") or ""),
        "dateiname": str(r.get("Dateiname") or ""),
        "vertragId": vid,
        "leistungsakteId": fid,
        "beteiligterId": bid,
        "personId": pid,
        "personName": pmap.get(pid, ""),
        "kategorie": str(r.get("Kategorie") or "Finanzen"),
        "zusatzdaten": zusatz,
        "notizen": str(r.get("Notizen") or ""),
    }


def _ser_ratenplan(r: dict, pmap: dict[int, str]) -> dict:
    pid = _lid(r, "Person")
    raten = domain.raten_json_decode(r.get("RatenJson"))
    stat = domain.ratenplan_status(raten)
    return {
        "id": r["_id"],
        "planNr": str(r.get("PlanNr") or ""),
        "titel": str(r.get("Title") or ""),
        "glaeubiger": str(r.get("Glaeubiger") or ""),
        "aktenzeichen": str(r.get("Aktenzeichen") or ""),
        "gesamtbetrag": _num(r.get("Gesamtbetrag")) or stat["planSumme"],
        "rateBetrag": _num(r.get("RateBetrag")) or 0.0,
        "anzahlRaten": int(r.get("AnzahlRaten") or len(raten)),
        "ersteRateAm": _iso_date(r.get("ErsteRateAm")),
        "status": stat["status"] if raten else str(r.get("Status") or "Entwurf"),
        "rechnungId": _lid(r, "Rechnung"),
        "personId": pid,
        "personName": pmap.get(pid, ""),
        "raten": raten,
        "summary": stat,
        "notizen": str(r.get("Notizen") or ""),
    }


def _ser_bank(r: dict, pmap: dict[int, str]) -> dict:
    pid = _lid(r, "Person")
    return {
        "id": r["_id"],
        "titel": str(r.get("Title") or ""),
        "buchungsdatum": _iso_date(r.get("Buchungsdatum")),
        "wertstellung": _iso_date(r.get("Wertstellung")),
        "betrag": _num(r.get("Betrag")) or 0.0,
        "gegenkonto": str(r.get("Gegenkonto") or ""),
        "iban": str(r.get("Iban") or ""),
        "ibanMaskiert": _mask_iban(str(r.get("Iban") or "")),
        "verwendungszweck": str(r.get("Verwendungszweck") or ""),
        "fingerprint": str(r.get("Fingerprint") or ""),
        "abgleichStatus": str(r.get("AbgleichStatus") or "Offen"),
        "rechnungId": _lid(r, "Rechnung"),
        "vertragId": _lid(r, "Vertrag"),
        "personId": pid,
        "personName": pmap.get(pid, ""),
        "gesperrt": str(r.get("AbgleichStatus") or "") == "Abgeglichen (Vertrag)" or (
            _lid(r, "Vertrag") > 0 and str(r.get("AbgleichStatus") or "").startswith("Abgeglichen")
        ),
    }


def _ser_vertrag(r: dict, pmap: dict[int, str], bmap: dict[int, dict]) -> dict:
    pid = _lid(r, "Person")
    bid = _lid(r, "Beteiligter")
    plain, zusatz = aktentypen.decode_notizen(r.get("Notizen"))
    raw_typ_id = str(r.get("TypId") or zusatz.get("_typ") or "")
    partner = str(r.get("Partner") or bmap.get(bid, {}).get("name", ""))
    titel = str(r.get("Title") or "")
    vertragsart_raw = str(r.get("Vertragsart") or "")
    kat_raw = str(r.get("Kategorie") or "")
    typ, resolved_kat, inf_extra = aktentypen.resolve_vertrag_typ(
        raw_typ_id, titel=titel, vertragsart=vertragsart_raw, kategorie=kat_raw, partner=partner, notizen=plain
    )
    typ_id = str(typ.get("id") or "Allgemeine Akte")
    merged_zusatz = dict(inf_extra)
    for k, v in zusatz.items():
        if not k.startswith("_"):
            merged_zusatz[k] = v
    if "_historie" in zusatz and isinstance(zusatz["_historie"], list):
        merged_zusatz["_historie"] = zusatz["_historie"]
    url_raw = r.get("AkteOrdnerUrl")
    ordner_url = url_raw.get("Url", "") if isinstance(url_raw, dict) else str(url_raw or "")
    return {
        "id": r["_id"],
        "aktenNr": str(r.get("AktenNr") or ""),
        "titel": titel,
        "kategorie": resolved_kat,
        "typId": typ_id,
        "typInferred": raw_typ_id.lower() in ("", "allgemein", "allgemeine akte", "sonstiger vertrag"),
        "typLabel": str(typ.get("label") or typ_id),
        "vertragsart": vertragsart_raw if vertragsart_raw and vertragsart_raw.lower() != "allgemein" else str(typ.get("label") or typ_id),
        "partner": partner,
        "beteiligterId": bid,
        "vertragsnummer": str(r.get("Vertragsnummer") or ""),
        "kundennummer": str(r.get("Kundennummer") or ""),
        "status": str(zusatz.get("_status") or r.get("Status") or "Aktiv"),
        "beginn": _iso_date(r.get("Beginn")),
        "ende": _iso_date(r.get("Ende")),
        "kuendigungsfristMonate": int(r.get("KuendigungsfristMonate") or 0),
        "autoVerlaengerung": _bool(r.get("AutoVerlaengerung")),
        "betrag": _num(r.get("Betrag")) or 0.0,
        "intervall": str(r.get("Intervall") or "monatlich"),
        "zahlungsart": str(r.get("Zahlungsart") or "Lastschrift"),
        "naechsteRechnungAm": _iso_date(r.get("NaechsteRechnungAm")),
        "ordnerPfad": str(r.get("OrdnerPfad") or ""),
        "ordnerUrl": ordner_url,
        "personId": pid,
        "personName": pmap.get(pid, ""),
        "notizen": plain,
        "zusatzdaten": merged_zusatz,
        "zusatzdatenLesbar": [{"label": lbl, "value": val} for lbl, val in aktentypen.zusatzdaten_lesbar(merged_zusatz, typ_id)],
    }


def _ser_leistung(r: dict, pmap: dict[int, str], bmap: dict[int, dict]) -> dict:
    pid = _lid(r, "Person")
    bid = _lid(r, "Beteiligter")
    url_raw = r.get("AkteOrdnerUrl")
    ordner_url = url_raw.get("Url", "") if isinstance(url_raw, dict) else str(url_raw or "")
    antrag_d = _parse_date(r.get("AntragAm"))
    st = str(r.get("Status") or "Antrag gestellt")
    unt = domain.untaetigkeit_pruefen(antrag_d, "Antrag", _today()) if st in ("Antrag gestellt", "In Prüfung", "Nachforderung offen") else None
    plain, fach = domain_ext.decode_fach_notizen(r.get("Notizen"))
    return {
        "id": r["_id"],
        "aktenNr": str(r.get("AktenNr") or ""),
        "titel": str(r.get("Title") or ""),
        "leistungsart": str(r.get("Leistungsart") or "Sonstige Leistung"),
        "rechtsgebiet": str(r.get("Rechtsgebiet") or "SGB II"),
        "behoerde": str(r.get("Behoerde") or bmap.get(bid, {}).get("name", "")),
        "beteiligterId": bid,
        "aktenzeichen": str(r.get("Aktenzeichen") or ""),
        "status": st,
        "antragAm": _iso_date(r.get("AntragAm")),
        "bwzVon": _iso_date(r.get("BwzVon")),
        "bwzBis": _iso_date(r.get("BwzBis")),
        "betragMonat": _num(r.get("BetragMonat")) or 0.0,
        "prioritaet": str(r.get("Prioritaet") or "Normal"),
        "ordnerPfad": str(r.get("OrdnerPfad") or ""),
        "ordnerUrl": ordner_url,
        "personId": pid,
        "personName": pmap.get(pid, ""),
        "untaetigkeit": unt,
        "mietvertragId": int(fach.get("mietvertragId") or _lid(r, "Vertrag") or 0),
        "fachdaten": fach,
        "notizen": plain,
    }


def _ser_bescheid(r: dict, pmap: dict[int, str]) -> dict:
    pid = _lid(r, "Person")
    mb_raw = r.get("MonatsbetraegeJson") or "{}"
    try:
        mb = json.loads(mb_raw) if isinstance(mb_raw, str) else (mb_raw or {})
    except ValueError:
        mb = {}
    plain, fach = domain_ext.decode_fach_notizen(r.get("Notizen"))
    return {
        "id": r["_id"],
        "titel": str(r.get("Title") or ""),
        "leistungsakteId": _lid(r, "Leistungsakte") or int(fach.get("leistungsakteId") or 0),
        "bescheidart": str(r.get("Bescheidart") or "Bewilligungsbescheid"),
        "bescheiddatum": _iso_date(r.get("Bescheiddatum")),
        "zugangAm": _iso_date(r.get("ZugangAm")),
        "bwzVon": _iso_date(r.get("BwzVon")),
        "bwzBis": _iso_date(r.get("BwzBis")),
        "betragMonat": _num(r.get("BetragMonat")) or 0.0,
        "vorlaeufig": _bool(r.get("Vorlaeufig")),
        "rechtsbehelfsfristAm": _iso_date(r.get("RechtsbehelfsfristAm")),
        "status": str(r.get("Status") or "Aktiv"),
        "monatsbetraege": mb if isinstance(mb, dict) else {},
        "personId": pid,
        "personName": pmap.get(pid, ""),
        "fachdaten": fach,
        "notizen": plain,
    }


def _ser_rechtsbehelf(r: dict, pmap: dict[int, str]) -> dict:
    pid = _lid(r, "Person")
    eing_d = _parse_date(r.get("EingereichtAm"))
    st = str(r.get("Status") or "Eingereicht")
    art = str(r.get("Art") or "Widerspruch")
    unt = domain.untaetigkeit_pruefen(eing_d, art, _today()) if st not in ("Stattgegeben", "Erledigt", "Zurückgewiesen") else None
    return {
        "id": r["_id"],
        "rbNr": str(r.get("RbNr") or ""),
        "titel": str(r.get("Title") or ""),
        "leistungsakteId": _lid(r, "Leistungsakte"),
        "bescheidId": _lid(r, "Bescheid"),
        "art": art,
        "aktenzeichen": str(r.get("Aktenzeichen") or ""),
        "eingereichtAm": _iso_date(r.get("EingereichtAm")),
        "versandart": str(r.get("Versandart") or "Post"),
        "fristEnde": _iso_date(r.get("FristEnde")),
        "status": st,
        "ergebnis": str(r.get("Ergebnis") or ""),
        "personId": pid,
        "personName": pmap.get(pid, ""),
        "untaetigkeit": unt,
        "notizen": str(r.get("Notizen") or ""),
    }


def _ser_frist(r: dict, pmap: dict[int, str]) -> dict:
    pid = _lid(r, "Person")
    f_d = _parse_date(r.get("FaelligAm"))
    tage = (f_d - _today()).days if f_d else None
    return {
        "id": r["_id"],
        "titel": str(r.get("Title") or ""),
        "modul": str(r.get("Modul") or "Leistungsakten"),
        "art": str(r.get("Art") or "Frist"),
        "faelligAm": _iso_date(r.get("FaelligAm")),
        "tageBis": tage,
        "prioritaet": str(r.get("Prioritaet") or "Normal"),
        "status": str(r.get("Status") or "Offen"),
        "bezugTyp": str(r.get("BezugTyp") or ""),
        "bezugNr": str(r.get("BezugNr") or ""),
        "vertragId": _lid(r, "Vertrag"),
        "leistungsakteId": _lid(r, "Leistungsakte"),
        "steuerakteId": _lid(r, "Steuerakte"),
        "personId": pid,
        "personName": pmap.get(pid, ""),
        "notizen": str(r.get("Notizen") or ""),
    }


def _ser_zahlung(r: dict, pmap: dict[int, str]) -> dict:
    pid = _lid(r, "Person")
    return {
        "id": r["_id"],
        "titel": str(r.get("Title") or ""),
        "leistungsakteId": _lid(r, "Leistungsakte"),
        "art": str(r.get("Art") or "Auszahlung"),
        "betrag": _num(r.get("Betrag")) or 0.0,
        "faelligAm": _iso_date(r.get("FaelligAm")),
        "bezahltAm": _iso_date(r.get("BezahltAm")),
        "status": str(r.get("Status") or "Offen"),
        "empfaenger": str(r.get("Empfaenger") or ""),
        "aktenzeichen": str(r.get("Aktenzeichen") or ""),
        "iban": str(r.get("Iban") or ""),
        "ibanMaskiert": _mask_iban(str(r.get("Iban") or "")),
        "uebergebenRechnungId": _lid(r, "UebergebenRechnung"),
        "personId": pid,
        "personName": pmap.get(pid, ""),
        "notizen": str(r.get("Notizen") or ""),
    }


def _ser_journal(r: dict, pmap: dict[int, str]) -> dict:
    pid = _lid(r, "Person")
    dl = r.get("DateiLink")
    vl = r.get("VersandnachweisLink")
    return {
        "id": r["_id"],
        "svNr": str(r.get("SvNr") or ""),
        "titel": str(r.get("Title") or ""),
        "datum": _iso_date(r.get("Datum")),
        "richtung": str(r.get("Richtung") or "Ausgehend"),
        "kanal": str(r.get("Kanal") or "Brief / Post"),
        "partner": str(r.get("Partner") or ""),
        "empfaengerEmail": str(r.get("EmpfaengerEmail") or ""),
        "empfaengerFax": str(r.get("EmpfaengerFax") or ""),
        "aktenzeichen": str(r.get("Aktenzeichen") or ""),
        "status": str(r.get("Status") or "Entwurf"),
        "dateiLink": dl.get("Url", "") if isinstance(dl, dict) else str(dl or ""),
        "versandnachweisLink": vl.get("Url", "") if isinstance(vl, dict) else str(vl or ""),
        "versandnachweisName": str(r.get("VersandnachweisName") or ""),
        "vertragId": _lid(r, "Vertrag"),
        "leistungsakteId": _lid(r, "Leistungsakte"),
        "steuerakteId": _lid(r, "Steuerakte"),
        "personId": pid,
        "personName": pmap.get(pid, ""),
        "inhalt": str(r.get("Inhalt") or ""),
    }


def _ser_steuer(r: dict, pmap: dict[int, str]) -> dict:
    pid = _lid(r, "Person")
    url_raw = r.get("AkteOrdnerUrl")
    ordner_url = url_raw.get("Url", "") if isinstance(url_raw, dict) else str(url_raw or "")
    plain, fach = domain_ext.decode_fach_notizen(r.get("Notizen"))
    return {
        "id": r["_id"],
        "aktenNr": str(r.get("AktenNr") or ""),
        "titel": str(r.get("Title") or ""),
        "vz": str(r.get("VZ") or ""),
        "steuerart": str(r.get("Steuerart") or "Einkommensteuer"),
        "finanzamt": str(r.get("Finanzamt") or ""),
        "steuernummer": str(r.get("Steuernummer") or ""),
        "status": str(r.get("Status") or "In Vorbereitung"),
        "abgabefristAm": _iso_date(r.get("AbgabefristAm")),
        "eingereichtAm": _iso_date(r.get("EingereichtAm")),
        "bescheidAm": _iso_date(r.get("BescheidAm")),
        "ergebnisBetrag": _num(r.get("ErgebnisBetrag")),
        "ordnerPfad": str(r.get("OrdnerPfad") or ""),
        "ordnerUrl": ordner_url,
        "personId": pid,
        "personName": pmap.get(pid, ""),
        "fachdaten": fach,
        "notizen": plain,
    }


# ---------------------------------------------------------------------------
# Health & Meta / Übersicht
# ---------------------------------------------------------------------------
@app.get("/healthz")
def healthz():
    return {"ok": True, "service": "invoicedesk-portal", "time": datetime.now(ZoneInfo("UTC")).isoformat()}


@app.get("/api/meta")
def api_meta():
    rules = get_rules()
    try:
        site = get_site()
        sp_ok = True
        site_url = site.web_url
        lists = sorted(site.list_ids.keys())
    except Exception as exc:  # noqa: BLE001
        log.warning("Meta ohne aktive SharePoint-Verbindung: %s", exc)
        sp_ok = False
        site_url = ""
        lists = []

    typen_out = [
        {
            "id": str(t.get("id") or ""),
            "label": str(t.get("label") or ""),
            "kategorie": str(t.get("kategorie") or "*"),
            "akteBezeichnung": "Vertragsakte" if t.get("isVertrag", True) else "Sachakte",
            "basisStatus": list(t.get("statusOptions") or ["Aktiv", "Abgeschlossen"]),
            "fields": [
                {
                    "key": str(f.get("key") or ""),
                    "label": str(f.get("label") or ""),
                    "kind": str(f.get("type") or "text"),
                    "options": list(f.get("options") or []),
                    "placeholder": str(f.get("placeholder") or ""),
                    "spCol": f.get("spCol"),
                    "contactField": f.get("contactField"),
                }
                for f in (t.get("extraFields") or [])
            ],
        }
        for t in aktentypen.AKTEN_TYPEN
    ]
    return {
        "ok": True,
        "sharepointConnected": sp_ok,
        "siteUrl": site_url,
        "lists": lists,
        "today": _today().isoformat(),
        "rules": rules,
        "aktentypen": typen_out,
        "sender": {k: v for k, v in schreiben.sender_config().items() if k not in ("iban", "bic")},
        "hasBankConfigured": bool(schreiben.sender_config().get("iban")),
    }


@app.get("/api/dashboard")
def api_dashboard(person_id: int = Query(0, alias="personId")):
    pmap = _person_map()
    bmap = _beteiligte_map()
    heute = _today()
    in_30 = heute + timedelta(days=30)

    rechnungen = [_ser_rechnung(r, pmap, bmap) for r in _items("Rechnungen") if _match_person(r, person_id)]
    ratenplaene = [_ser_ratenplan(r, pmap) for r in _items("Ratenplaene") if _match_person(r, person_id)]
    bank = [_ser_bank(r, pmap) for r in _items("Kontoumsaetze") if _match_person(r, person_id)]
    vertraege = [_ser_vertrag(r, pmap, bmap) for r in _items("Vertragsakten") if _match_person(r, person_id)]
    leistungen = [_ser_leistung(r, pmap, bmap) for r in _items("Leistungsakten") if _match_person(r, person_id)]
    rb = [_ser_rechtsbehelf(r, pmap) for r in _items("Rechtsbehelfe") if _match_person(r, person_id)]
    fristen = [_ser_frist(r, pmap) for r in _items("Fristen_Aufgaben") if _match_person(r, person_id)]
    zahlungen = [_ser_zahlung(r, pmap) for r in _items("Zahlungen_Forderungen") if _match_person(r, person_id)]
    steuer = [_ser_steuer(r, pmap) for r in _items("Steuerakten") if _match_person(r, person_id)]

    # Posteingang-Zählung
    try:
        pe_rows = _items("Ablage", expand_drive=True)
        posteingang_cnt = sum(
            1 for it in pe_rows
            if "/Posteingang/" in str((it.get("_drive") or {}).get("parentReference", {}).get("path", "") + "/")
            and "folder" not in (it.get("_drive") or {})
        )
    except Exception:  # noqa: BLE001
        posteingang_cnt = 0

    offene_re = [r for r in rechnungen if r["status"] in ("Offen", "In Prüfung", "Freigegeben", "Mahnung")]
    sepa_bereit = [r for r in rechnungen if r["sepaFreigegeben"] and r["status"] not in ("Bezahlt", "Storniert")]
    ueberfaellig = [r for r in offene_re if r["faelligAm"] and r["faelligAm"] < heute.isoformat()]
    offene_fristen = [f for f in fristen if f["status"] == "Offen"]
    krit_fristen = [f for f in offene_fristen if f["faelligAm"] and f["faelligAm"] <= in_30.isoformat()]
    krit_fristen.sort(key=lambda x: x["faelligAm"])
    untaetige = [l for l in leistungen if l.get("untaetigkeit") and l["untaetigkeit"].get("faellig")]
    untaetige_rb = [x for x in rb if x.get("untaetigkeit") and x["untaetigkeit"].get("faellig")]

    fixkosten_monat = 0.0
    for v in vertraege:
        if v["status"] != "Aktiv":
            continue
        iv = v["intervall"].lower()
        amt = v["betrag"]
        if iv == "monatlich":
            fixkosten_monat += amt
        elif "viertel" in iv or "quart" in iv:
            fixkosten_monat += amt / 3.0
        elif "halb" in iv:
            fixkosten_monat += amt / 6.0
        elif "jähr" in iv:
            fixkosten_monat += amt / 12.0

    forderungen_offen = sum(z["betrag"] for z in zahlungen if z["art"] in ("Forderung", "Rückforderung") and z["status"] == "Offen")
    nachzahlungen_offen = sum(z["betrag"] for z in zahlungen if z["art"] in ("Nachzahlung", "Auszahlung") and z["status"] == "Offen")

    return {
        "invoice": {
            "posteingang": posteingang_cnt,
            "offeneRechnungen": len(offene_re),
            "offeneSumme": round(sum(r["betrag"] for r in offene_re), 2),
            "ueberfaellige": len(ueberfaellig),
            "sepaBereit": len(sepa_bereit),
            "sepaSumme": round(sum(r["betrag"] for r in sepa_bereit), 2),
            "aktiveRatenplaene": sum(1 for p in ratenplaene if "Aktiv" in p["status"]),
            "ratenRestsumme": round(sum(p["summary"]["restbetrag"] for p in ratenplaene if p["status"] != "Erledigt"), 2),
            "offeneBankbuchungen": sum(1 for b in bank if b["abgleichStatus"] == "Offen"),
            "aktiveVertraege": sum(1 for v in vertraege if v["status"] == "Aktiv"),
            "fixkostenMonat": round(fixkosten_monat, 2),
        },
        "leistungen": {
            "aktiveAkten": sum(1 for l in leistungen if l["status"] not in ("Abgeschlossen", "Archiviert")),
            "monatlicheLeistungen": round(sum(l["betragMonat"] for l in leistungen if l["status"] == "Bewilligt"), 2),
            "offeneRechtsbehelfe": sum(1 for x in rb if x["status"] not in ("Erledigt", "Stattgegeben", "Zurückgewiesen")),
            "untaetigkeitWarnungen": len(untaetige) + len(untaetige_rb),
            "forderungenOffen": round(forderungen_offen, 2),
            "nachzahlungenOffen": round(nachzahlungen_offen, 2),
        },
        "steuer": {
            "akten": len(steuer),
            "offen": sum(1 for s in steuer if s["status"] not in ("Abgeschlossen", "Archiviert", "Bescheid bestandskräftig")),
        },
        "fristen": {
            "offen": len(offene_fristen),
            "kritisch": krit_fristen[:12],
        },
    }


# ---------------------------------------------------------------------------
# Personen & Haushalte
# ---------------------------------------------------------------------------
@app.get("/api/personen")
def api_personen_list():
    return [_ser_person(r) for r in _items("Personen_Haushalte")]


@app.post("/api/personen")
async def api_personen_create(request: Request):
    body = await request.json()
    try:
        fields = {
            "Title": str(body.get("name") or "").strip() or "Neue Person",
            "Kuerzel": str(body.get("kuerzel") or "").strip()[:10],
            "Typ": str(body.get("typ") or "Person"),
            "Rolle": str(body.get("rolle") or "Haushaltsmitglied"),
            "Haushalt": str(body.get("haushalt") or "Haupthaushalt"),
            "Geburtsdatum": _gdate_str(body.get("geburtsdatum")),
            "SteuerId": str(body.get("steuerId") or "").strip(),
            "StandardIban": re.sub(r"\s+", "", str(body.get("standardIban") or "")).upper(),
            "StandardBic": re.sub(r"\s+", "", str(body.get("standardBic") or "")).upper(),
            "Email": str(body.get("email") or "").strip(),
            "Aktiv": bool(body.get("aktiv", True)),
            "Notizen": str(body.get("notizen") or ""),
        }
        nid = get_site().create("Personen_Haushalte", fields)
        _invalidate("Personen_Haushalte")
        _audit("Angelegt", "Stammdaten", "Person", f"P-{nid}", fields["Title"])
        return {"id": nid}
    except Exception as exc:  # noqa: BLE001
        _handle_graph_err(exc, "Person konnte nicht angelegt werden")


@app.patch("/api/personen/{item_id}")
async def api_personen_update(item_id: int, request: Request):
    body = await request.json()
    try:
        fields: dict[str, Any] = {}
        mapping = {
            "name": "Title", "kuerzel": "Kuerzel", "typ": "Typ", "rolle": "Rolle",
            "haushalt": "Haushalt", "steuerId": "SteuerId", "standardBic": "StandardBic",
            "email": "Email", "aktiv": "Aktiv", "notizen": "Notizen",
        }
        for k, col in mapping.items():
            if k in body:
                fields[col] = body[k]
        if "geburtsdatum" in body:
            fields["Geburtsdatum"] = _gdate_str(body["geburtsdatum"])
        if "standardIban" in body and body["standardIban"] is not None:
            fields["StandardIban"] = re.sub(r"\s+", "", str(body["standardIban"])).upper()
        get_site().update("Personen_Haushalte", item_id, fields)
        _invalidate("Personen_Haushalte")
        _audit("Geändert", "Stammdaten", "Person", f"P-{item_id}", ", ".join(fields.keys()))
        return {"ok": True}
    except Exception as exc:  # noqa: BLE001
        _handle_graph_err(exc, "Person konnte nicht aktualisiert werden")


# ---------------------------------------------------------------------------
# Beteiligte & Kontakte
# ---------------------------------------------------------------------------
@app.get("/api/beteiligte")
def api_beteiligte_list(q: str = Query("")):
    rows = [_ser_beteiligter(r) for r in _items("Beteiligte_Kontakte")]
    if q.strip():
        ql = q.lower()
        rows = [r for r in rows if ql in f"{r['name']} {r['art']} {r['kategorie']} {r['aktenzeichen']} {r['kundennummer']}".lower()]
    rows.sort(key=lambda x: x["name"].lower())
    return rows


@app.post("/api/beteiligte")
async def api_beteiligte_create(request: Request):
    body = await request.json()
    try:
        fields = {
            "Title": str(body.get("name") or "").strip() or "Neuer Kontakt",
            "Art": str(body.get("art") or "Behörde"),
            "Kategorie": str(body.get("kategorie") or "Sonstiges"),
            "Kundennummer": str(body.get("kundennummer") or ""),
            "Aktenzeichen": str(body.get("aktenzeichen") or ""),
            "Anschrift": str(body.get("anschrift") or ""),
            "Email": str(body.get("email") or ""),
            "Telefon": str(body.get("telefon") or ""),
            "Fax": str(body.get("fax") or ""),
            "Iban": re.sub(r"\s+", "", str(body.get("iban") or "")).upper(),
            "Bic": re.sub(r"\s+", "", str(body.get("bic") or "")).upper(),
            "Notizen": str(body.get("notizen") or ""),
        }
        nid = get_site().create("Beteiligte_Kontakte", fields)
        _invalidate("Beteiligte_Kontakte")
        _audit("Angelegt", "Stammdaten", "Beteiligter", f"B-{nid}", fields["Title"])
        return {"id": nid}
    except Exception as exc:  # noqa: BLE001
        _handle_graph_err(exc, "Kontakt konnte nicht angelegt werden")


@app.patch("/api/beteiligte/{item_id}")
async def api_beteiligte_update(item_id: int, request: Request):
    body = await request.json()
    try:
        fields: dict[str, Any] = {}
        for k, col in {
            "name": "Title", "art": "Art", "kategorie": "Kategorie",
            "kundennummer": "Kundennummer", "aktenzeichen": "Aktenzeichen",
            "anschrift": "Anschrift", "email": "Email", "telefon": "Telefon",
            "fax": "Fax", "bic": "Bic", "notizen": "Notizen",
        }.items():
            if k in body:
                fields[col] = body[k]
        if "iban" in body:
            fields["Iban"] = re.sub(r"\s+", "", str(body["iban"] or "")).upper()
        get_site().update("Beteiligte_Kontakte", item_id, fields)
        _invalidate("Beteiligte_Kontakte")
        return {"ok": True}
    except Exception as exc:  # noqa: BLE001
        _handle_graph_err(exc, "Kontakt konnte nicht aktualisiert werden")


# ---------------------------------------------------------------------------
# Posteingang (absteigend nach Datum, Dateinamen bleiben unverändert!)
# ---------------------------------------------------------------------------
@app.get("/api/posteingang")
def api_posteingang():
    rows = _items("Ablage", fresh=True, expand_drive=True)
    out = []
    for it in rows:
        d = it.get("_drive") or {}
        if "folder" in d:
            continue
        p = str((d.get("parentReference") or {}).get("path") or "")
        if "/Posteingang" not in p:
            continue
        out.append({
            "id": it["_id"],
            "driveItemId": d.get("id") or "",
            "name": d.get("name") or it.get("FileLeafRef") or "",
            "size": int(d.get("size") or 0),
            "webUrl": d.get("webUrl") or "",
            "created": d.get("createdDateTime") or it.get("_created") or "",
            "modified": d.get("lastModifiedDateTime") or "",
            "kategorie": str(it.get("Kategorie") or ""),
            "dokumentart": str(it.get("Dokumentart") or ""),
            "datum": _iso_date(it.get("Dokumentdatum")),
            "betrag": _num(it.get("Betrag")),
            "aktenzeichen": str(it.get("Aktenzeichen") or ""),
            "vz": str(it.get("VZ") or ""),
        })
    # Immer absteigend (neueste zuerst)
    out.sort(key=lambda x: x["created"] or x["modified"] or "", reverse=True)
    return out


@app.post("/api/posteingang/upload")
async def api_posteingang_upload(files: list[UploadFile] = File(...)):
    """Lädt Dateien mit unverändertem Original-Dateinamen in Ablage/Posteingang hoch."""
    uploaded = []
    try:
        for f in files:
            data = await f.read()
            name = domain.safe_filename(f.filename or "Dokument.pdf")
            res = get_site().upload("Posteingang", name, data)
            uploaded.append({"name": res.get("name", name), "driveItemId": res.get("id", ""), "size": len(data)})
        _invalidate("Ablage")
        _audit("Upload", "InvoiceDesk", "Posteingang", f"{len(uploaded)} Datei(en)", ", ".join(u["name"] for u in uploaded))
        return {"uploaded": uploaded}
    except Exception as exc:  # noqa: BLE001
        _handle_graph_err(exc, "Upload fehlgeschlagen")


@app.get("/api/datei/{drive_item_id}")
def api_datei_stream(drive_item_id: str, name: str = Query("dokument.pdf"), inline: bool = Query(True)):
    try:
        data = get_site().download(drive_item_id)
    except Exception as exc:  # noqa: BLE001
        _handle_graph_err(exc, "Datei konnte nicht geladen werden")
    low = name.lower()
    ctype = "application/pdf" if low.endswith(".pdf") else (
        "image/png" if low.endswith(".png") else (
            "image/jpeg" if low.endswith((".jpg", ".jpeg")) else "application/octet-stream"
        )
    )
    disp = "inline" if inline else "attachment"
    return Response(content=data, media_type=ctype, headers={"Content-Disposition": f'{disp}; filename="{domain.safe_filename(name)}"'})


@app.post("/api/posteingang/{drive_item_id}/analyse")
def api_posteingang_analyse(drive_item_id: str, name: str = Query("")):
    try:
        data = get_site().download(drive_item_id)
        docintel = m365_integrations.azure_docintel_analyze(data, "application/pdf" if name.lower().endswith(".pdf") else "application/octet-stream")
        text = docintel["text"] if docintel and docintel.get("text") else extract_text(name, data)
        res = analyse_text(text, name)
        hinweise = list(res.hinweise)
        if docintel:
            hinweise.insert(0, "Erkennung via Azure AI Document Intelligence (F0 Free Tier)")
        return {
            "engine": docintel["engine"] if docintel else "lokal-regex",
            "originalName": name,  # Dateiname wird niemals geändert!
            "dokumentart": res.dokumentart,
            "kategorie": res.kategorie,
            "belegart": res.belegart or ("Rechnung" if docintel and docintel.get("invoiceId") else ""),
            "datum": (docintel.get("invoiceDate") if docintel and docintel.get("invoiceDate") else (res.datum.isoformat() if res.datum else "")),
            "faelligAm": (docintel.get("dueDate") if docintel and docintel.get("dueDate") else (res.faellig_am.isoformat() if res.faellig_am else "")),
            "betrag": (domain.parse_euro(docintel.get("total")) if docintel and docintel.get("total") is not None else res.betrag),
            "rechnungsnummer": (docintel.get("invoiceId") if docintel and docintel.get("invoiceId") else res.rechnungsnummer),
            "aktenzeichen": res.aktenzeichen,
            "iban": (docintel.get("iban") if docintel and docintel.get("iban") else res.iban),
            "vz": res.vz,
            "hinweise": hinweise,
            "textAuszug": text[:1200],
        }
    except Exception as exc:  # noqa: BLE001
        _handle_graph_err(exc, "Analyse fehlgeschlagen")


@app.post("/api/posteingang/{drive_item_id}/einordnen")
async def api_posteingang_einordnen(drive_item_id: str, request: Request):
    """Sortiert Dokument mit unverändertem Dateinamen ein und setzt SharePoint-Metadaten."""
    body = await request.json()
    try:
        site = get_site()
        orig_name = domain.safe_filename(str(body.get("dateiname") or "Dokument.pdf"))
        ziel = str(body.get("zielTyp") or "archiv")  # archiv | vertrag | leistung | steuer | rechnung
        kategorie = str(body.get("kategorie") or "Sonstiges")
        vz = str(body.get("vz") or "").strip()
        person_id = int(body.get("personId") or 0)

        if kategorie == "Steuer" or ziel == "steuer":
            if not re.fullmatch(r"20\d{2}", vz):
                raise HTTPException(status_code=400, detail="Bei Steuer-Dokumenten ist der Veranlagungszeitraum (VZ, z. B. 2025) Pflicht.")
            folder = f"Steuerakten/VZ_{vz}"
        elif ziel == "vertrag" and body.get("vertragId"):
            v = next((x for x in _items("Vertragsakten") if x["_id"] == int(body["vertragId"])), None)
            if not v:
                raise HTTPException(status_code=404, detail="Vertragsakte nicht gefunden.")
            folder = str(v.get("OrdnerPfad") or f"Vertragsakten/{v.get('AktenNr') or v['_id']}")
        elif ziel == "leistung" and body.get("leistungsakteId"):
            l = next((x for x in _items("Leistungsakten") if x["_id"] == int(body["leistungsakteId"])), None)
            if not l:
                raise HTTPException(status_code=404, detail="Leistungsakte nicht gefunden.")
            folder = str(l.get("OrdnerPfad") or f"Leistungsakten/{l.get('AktenNr') or l['_id']}")
        elif ziel == "rechnung":
            folder = "Rechnungen"
        else:
            # Nachweise ohne Jahreszahlen direkt in Kategorie-Archivordner
            folder = f"Archiv/{domain.safe_filename(kategorie)}"

        moved = site.move(drive_item_id, folder, orig_name)
        item_id = site.list_item_id(moved["id"])
        meta_fields: dict[str, Any] = {
            "Kategorie": kategorie,
            "Dokumentart": str(body.get("dokumentart") or "Sonstiges Schreiben"),
            "Dokumentdatum": _gdate_str(body.get("datum")),
            "Betrag": _num(body.get("betrag")),
            "Aktenzeichen": str(body.get("aktenzeichen") or ""),
            "VZ": vz,
            "Notizen": str(body.get("notizen") or ""),
        }
        if person_id:
            meta_fields["PersonLookupId"] = person_id
        if body.get("vertragId"):
            meta_fields["VertragLookupId"] = int(body["vertragId"])
        if body.get("leistungsakteId"):
            meta_fields["LeistungsakteLookupId"] = int(body["leistungsakteId"])
        site.update("Ablage", item_id, {k: v for k, v in meta_fields.items() if v is not None})

        # Optional direkt einen Rechnungseintrag im Rechnungseingangsbuch anlegen
        created_rechnung_id = 0
        if body.get("alsRechnungAnlegen"):
            re_nr = _next_number("Rechnung", "RE", with_year=True)
            re_fields: dict[str, Any] = {
                "Title": str(body.get("rechnungTitel") or orig_name)[:250],
                "RechnungsNr": re_nr,
                "Belegart": str(body.get("belegart") or "Rechnung"),
                "Glaeubiger": str(body.get("glaeubiger") or ""),
                "Rechnungsnummer": str(body.get("rechnungsnummer") or ""),
                "Rechnungsdatum": _gdate_str(body.get("datum") or _today().isoformat()),
                "FaelligAm": _gdate_str(body.get("faelligAm")),
                "Betrag": _num(body.get("betrag")) or 0.0,
                "Status": "Offen",
                "SepaFreigegeben": False,  # Niemals automatisch in SEPA aufnehmen!
                "Iban": re.sub(r"\s+", "", str(body.get("iban") or "")).upper(),
                "DriveItemId": moved["id"],
                "Dateiname": moved.get("name", orig_name),
                "BelegLink": moved.get("webUrl", ""),
                "Kategorie": kategorie,
            }
            if person_id:
                re_fields["PersonLookupId"] = person_id
            if body.get("vertragId"):
                re_fields["VertragLookupId"] = int(body["vertragId"])
            created_rechnung_id = site.create("Rechnungen", re_fields)
            _invalidate("Rechnungen")

        _invalidate("Ablage")
        _audit("Einsortiert", "InvoiceDesk", "Dokument", orig_name, f"Ziel: {folder}", person_id=person_id)
        return {
            "ok": True,
            "folder": folder,
            "name": moved.get("name", orig_name),
            "webUrl": moved.get("webUrl", ""),
            "createdRechnungId": created_rechnung_id,
        }
    except Exception as exc:  # noqa: BLE001
        _handle_graph_err(exc, "Dokument konnte nicht einsortiert werden")


@app.get("/api/ordner/dateien")
def api_ordner_dateien(pfad: str = Query(...)):
    """Listet alle Dateien in einem relativen Ablage-Ordner (z. B. für Split-Screen-Vorschau)."""
    prefix = "/" + pfad.strip("/")
    rows = _items("Ablage", fresh=True, expand_drive=True)
    out = []
    for it in rows:
        d = it.get("_drive") or {}
        if "folder" in d:
            continue
        p = str((d.get("parentReference") or {}).get("path") or "")
        if ":" in p:
            p = p.split(":", 1)[1]
        if p == prefix or p.startswith(prefix + "/"):
            out.append({
                "listItemId": it["_id"],
                "driveItemId": d.get("id") or "",
                "name": d.get("name") or "",
                "size": int(d.get("size") or 0),
                "webUrl": d.get("webUrl") or "",
                "created": d.get("createdDateTime") or "",
                "kategorie": str(it.get("Kategorie") or ""),
                "dokumentart": str(it.get("Dokumentart") or ""),
                "datum": _iso_date(it.get("Dokumentdatum")),
                "betrag": _num(it.get("Betrag")),
                "aktenzeichen": str(it.get("Aktenzeichen") or ""),
                "vz": str(it.get("VZ") or ""),
                "notizen": str(it.get("Notizen") or ""),
            })
    out.sort(key=lambda x: x["created"] or "", reverse=True)
    return out


@app.patch("/api/ablage/{list_item_id}/meta")
async def api_ablage_meta_update(list_item_id: int, request: Request):
    body = await request.json()
    try:
        fields: dict[str, Any] = {}
        for k, col in {
            "kategorie": "Kategorie", "dokumentart": "Dokumentart",
            "aktenzeichen": "Aktenzeichen", "vz": "VZ", "notizen": "Notizen",
        }.items():
            if k in body:
                fields[col] = body[k]
        if "datum" in body:
            fields["Dokumentdatum"] = _gdate_str(body["datum"])
        if "betrag" in body:
            fields["Betrag"] = _num(body["betrag"])
        get_site().update("Ablage", list_item_id, fields)
        _invalidate("Ablage")
        return {"ok": True}
    except Exception as exc:  # noqa: BLE001
        _handle_graph_err(exc, "Dokument-Metadaten konnten nicht gespeichert werden")


# ---------------------------------------------------------------------------
# Rechnungseingangsbuch (Duplettenprüfung, dynamische Belegart, manuelle SEPA-Freigabe)
# ---------------------------------------------------------------------------
@app.get("/api/rechnungen")
def api_rechnungen_list(person_id: int = Query(0, alias="personId"), status: str = Query(""), vertrag_id: int = Query(0, alias="vertragId")):
    pmap, bmap = _person_map(), _beteiligte_map()
    rows = [_ser_rechnung(r, pmap, bmap) for r in _items("Rechnungen") if _match_person(r, person_id)]
    if status:
        rows = [r for r in rows if r["status"] == status]
    if vertrag_id:
        rows = [r for r in rows if r["vertragId"] == vertrag_id]
    rows.sort(key=lambda x: (x["faelligAm"] or "9999", x["rechnungsdatum"] or ""), reverse=False)
    return rows


@app.post("/api/rechnungen/duplikate")
async def api_rechnungen_duplikate(request: Request):
    body = await request.json()
    pmap, bmap = _person_map(), _beteiligte_map()
    bestehende = [_ser_rechnung(r, pmap, bmap) for r in _items("Rechnungen")]
    return domain.rechnung_duplikate(body, bestehende, exclude_id=int(body.get("excludeId") or 0))


@app.post("/api/rechnungen")
async def api_rechnungen_create(request: Request):
    body = await request.json()
    try:
        pmap, bmap = _person_map(), _beteiligte_map()
        bestehende = [_ser_rechnung(r, pmap, bmap) for r in _items("Rechnungen")]
        dups = domain.rechnung_duplikate(body, bestehende)
        if dups and dups[0]["score"] >= 85 and not body.get("ignoreDuplicates"):
            return {"duplicateWarning": True, "duplicates": dups}

        re_nr = _next_number("Rechnung", "RE", with_year=True)
        iban_raw = str(body.get("iban") or "")
        iban_ok, iban_norm_or_msg = domain_ext.validate_iban(iban_raw)
        if not iban_ok:
            raise HTTPException(status_code=400, detail=iban_norm_or_msg)
        # Wichtige Regel: Rechnungen werden NIEMALS automatisch für SEPA freigegeben!
        sepa_ok = _bool(body.get("sepaFreigegeben")) if body.get("sepaManuellBestaetigt") else False
        fields: dict[str, Any] = {
            "Title": str(body.get("titel") or body.get("glaeubiger") or re_nr)[:250],
            "RechnungsNr": re_nr,
            "Belegart": str(body.get("belegart") or "Rechnung"),
            "Glaeubiger": str(body.get("glaeubiger") or ""),
            "Rechnungsnummer": str(body.get("rechnungsnummer") or ""),
            "Rechnungsdatum": _gdate_str(body.get("rechnungsdatum") or _today().isoformat()),
            "FaelligAm": _gdate_str(body.get("faelligAm")),
            "Betrag": _num(body.get("betrag")) or 0.0,
            "Status": str(body.get("status") or ("Freigegeben" if sepa_ok else "Offen")),
            "SepaFreigegeben": sepa_ok,
            "SepaFreigabeAm": gdate(_today()) if sepa_ok else None,
            "Iban": re.sub(r"\s+", "", str(body.get("iban") or "")).upper(),
            "Bic": re.sub(r"\s+", "", str(body.get("bic") or "")).upper(),
            "Verwendungszweck": str(body.get("verwendungszweck") or ""),
            "Periode": str(body.get("periode") or ""),
            "Kategorie": str(body.get("kategorie") or "Finanzen"),
            "BelegLink": str(body.get("belegLink") or ""),
            "DriveItemId": str(body.get("driveItemId") or ""),
            "Dateiname": str(body.get("dateiname") or ""),
            "ZusatzdatenJson": json.dumps(body.get("zusatzdaten") or {}, ensure_ascii=False),
            "Notizen": str(body.get("notizen") or ""),
        }
        pid = int(body.get("personId") or 0)
        if pid:
            fields["PersonLookupId"] = pid
        if body.get("beteiligterId"):
            fields["BeteiligterLookupId"] = int(body["beteiligterId"])
        if body.get("vertragId"):
            fields["VertragLookupId"] = int(body["vertragId"])
        if body.get("leistungsakteId"):
            fields["LeistungsakteLookupId"] = int(body["leistungsakteId"])

        nid = get_site().create("Rechnungen", fields)
        _invalidate("Rechnungen")
        _audit("Angelegt", "InvoiceDesk", "Rechnung", re_nr, f"{fields['Glaeubiger']} · {fields['Betrag']:.2f} €", person_id=pid)
        return {"id": nid, "rechnungsNr": re_nr, "duplicates": dups}
    except Exception as exc:  # noqa: BLE001
        _handle_graph_err(exc, "Rechnung konnte nicht angelegt werden")


@app.patch("/api/rechnungen/{item_id}")
async def api_rechnungen_update(item_id: int, request: Request):
    body = await request.json()
    try:
        fields: dict[str, Any] = {}
        for k, col in {
            "titel": "Title", "belegart": "Belegart", "glaeubiger": "Glaeubiger",
            "rechnungsnummer": "Rechnungsnummer", "status": "Status",
            "verwendungszweck": "Verwendungszweck", "periode": "Periode",
            "kategorie": "Kategorie", "notizen": "Notizen", "bic": "Bic",
        }.items():
            if k in body:
                fields[col] = body[k]
        if "iban" in body:
            fields["Iban"] = re.sub(r"\s+", "", str(body["iban"] or "")).upper()
        if "betrag" in body:
            fields["Betrag"] = _num(body["betrag"]) or 0.0
        if "rechnungsdatum" in body:
            fields["Rechnungsdatum"] = _gdate_str(body["rechnungsdatum"])
        if "faelligAm" in body:
            fields["FaelligAm"] = _gdate_str(body["faelligAm"])
        if "sepaFreigegeben" in body:
            flag = _bool(body["sepaFreigegeben"])
            fields["SepaFreigegeben"] = flag
            fields["SepaFreigabeAm"] = gdate(_today()) if flag else None
            if flag and "status" not in fields:
                fields["Status"] = "Freigegeben"
        if "zusatzdaten" in body:
            fields["ZusatzdatenJson"] = json.dumps(body["zusatzdaten"] or {}, ensure_ascii=False)
        for lk_k, lk_col in {"personId": "PersonLookupId", "vertragId": "VertragLookupId", "beteiligterId": "BeteiligterLookupId", "leistungsakteId": "LeistungsakteLookupId"}.items():
            if lk_k in body and body[lk_k]:
                fields[lk_col] = int(body[lk_k])
        get_site().update("Rechnungen", item_id, fields)
        _invalidate("Rechnungen")
        _audit("Geändert", "InvoiceDesk", "Rechnung", f"RE#{item_id}", ", ".join(fields.keys()))
        return {"ok": True}
    except Exception as exc:  # noqa: BLE001
        _handle_graph_err(exc, "Rechnung konnte nicht aktualisiert werden")


# ---------------------------------------------------------------------------
# Ratenzahlungspläne
# ---------------------------------------------------------------------------
@app.get("/api/ratenplaene")
def api_ratenplaene_list(person_id: int = Query(0, alias="personId")):
    pmap = _person_map()
    return [_ser_ratenplan(r, pmap) for r in _items("Ratenplaene") if _match_person(r, person_id)]


@app.post("/api/ratenplaene")
async def api_ratenplaene_create(request: Request):
    body = await request.json()
    try:
        plan_nr = _next_number("Ratenplan", "RP", with_year=True)
        gesamt = _num(body.get("gesamtbetrag")) or 0.0
        erste = _parse_date(body.get("ersteRateAm")) or _today()
        anzahl = int(body.get("anzahlRaten") or 6)
        rate_betrag = _num(body.get("rateBetrag"))
        raten = domain.ratenplan_erstellen(gesamt, anzahl, erste, rate_betrag=rate_betrag if rate_betrag and rate_betrag > 0 else None)
        pid = int(body.get("personId") or 0)
        fields: dict[str, Any] = {
            "Title": str(body.get("titel") or f"Ratenplan {plan_nr}")[:250],
            "PlanNr": plan_nr,
            "Glaeubiger": str(body.get("glaeubiger") or ""),
            "Aktenzeichen": str(body.get("aktenzeichen") or ""),
            "Gesamtbetrag": gesamt,
            "RateBetrag": raten[0]["planBetrag"] if raten else 0.0,
            "AnzahlRaten": len(raten),
            "ErsteRateAm": gdate(erste),
            "Status": "Aktiv",
            "RatenJson": json.dumps(raten, ensure_ascii=False),
            "Notizen": str(body.get("notizen") or ""),
        }
        if pid:
            fields["PersonLookupId"] = pid
        if body.get("rechnungId"):
            fields["RechnungLookupId"] = int(body["rechnungId"])
        nid = get_site().create("Ratenplaene", fields)
        _invalidate("Ratenplaene")
        _audit("Angelegt", "InvoiceDesk", "Ratenplan", plan_nr, f"{gesamt:.2f} € in {len(raten)} Raten", person_id=pid)
        return {"id": nid, "planNr": plan_nr, "raten": raten}
    except Exception as exc:  # noqa: BLE001
        _handle_graph_err(exc, "Ratenplan konnte nicht angelegt werden")


@app.post("/api/ratenplaene/{plan_id}/rate/{rate_nr}/buchen")
async def api_ratenplan_buchen(plan_id: int, rate_nr: int, request: Request):
    body = await request.json()
    try:
        row = next((r for r in _items("Ratenplaene", fresh=True) if r["_id"] == plan_id), None)
        if not row:
            raise HTTPException(status_code=404, detail="Ratenplan nicht gefunden.")
        raten = domain.raten_json_decode(row.get("RatenJson"))
        found = False
        for r in raten:
            if int(r.get("nr") or 0) == rate_nr:
                amt = _num(body.get("gezahltBetrag"))
                if amt is None:
                    amt = float(r.get("planBetrag") or 0)
                r["gezahltBetrag"] = round(amt, 2)
                r["gezahltAm"] = _iso_date(body.get("gezahltAm")) or _today().isoformat()
                r["hinweis"] = str(body.get("hinweis") or "")
                r["status"] = "Bezahlt" if r["gezahltBetrag"] >= float(r.get("planBetrag") or 0) - 0.009 else ("Teilbezahlt" if r["gezahltBetrag"] > 0 else "Offen")
                found = True
                break
        if not found:
            raise HTTPException(status_code=404, detail="Rate nicht gefunden.")
        stat = domain.ratenplan_status(raten)
        get_site().update("Ratenplaene", plan_id, {"RatenJson": json.dumps(raten, ensure_ascii=False), "Status": stat["status"]})
        _invalidate("Ratenplaene")
        _audit("Rate gebucht", "InvoiceDesk", "Ratenplan", str(row.get("PlanNr") or plan_id), f"Rate #{rate_nr} · Rest: {stat['restbetrag']:.2f} €")
        return {"ok": True, "summary": stat, "raten": raten}
    except Exception as exc:  # noqa: BLE001
        _handle_graph_err(exc, "Rate konnte nicht gebucht werden")


@app.get("/api/ratenplaene/{plan_id}/pdf")
def api_ratenplan_pdf(plan_id: int):
    pmap = _person_map()
    row = next((r for r in _items("Ratenplaene") if r["_id"] == plan_id), None)
    if not row:
        raise HTTPException(status_code=404, detail="Ratenplan nicht gefunden.")
    plan = _ser_ratenplan(row, pmap)
    pdf = berichte.ratenplan_pdf(plan, plan["raten"], plan["personName"])
    return Response(content=pdf, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="Ratenplan_{domain.safe_filename(plan["planNr"])}.pdf"'})


# ---------------------------------------------------------------------------
# Kontoumsätze (Deduplizierung + Vertrags-Abgleich-Sperre)
# ---------------------------------------------------------------------------
@app.get("/api/bank")
def api_bank_list(person_id: int = Query(0, alias="personId"), status: str = Query("")):
    pmap = _person_map()
    rows = [_ser_bank(r, pmap) for r in _items("Kontoumsaetze") if _match_person(r, person_id)]
    if status:
        rows = [r for r in rows if r["abgleichStatus"] == status]
    rows.sort(key=lambda x: x["buchungsdatum"] or "", reverse=True)
    return rows


@app.post("/api/bank/import")
async def api_bank_import(file: UploadFile = File(...), person_id: int = Form(0)):
    """Importiert Kontoauszug-CSV mit SHA-256-Deduplizierung (keine Doppelbuchungen)."""
    raw = await file.read()
    text = ""
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if not text.strip():
        raise HTTPException(status_code=400, detail="CSV-Datei ist leer oder nicht lesbar.")

    delim = ";" if text.count(";") >= text.count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delim)
    existing_rows = _items("Kontoumsaetze", fresh=True)
    existing = {str(r.get("Fingerprint") or "") for r in existing_rows}
    import_batch = f"IMP-{int(time.time())}"
    imported, skipped = 0, 0
    try:
        for row in reader:
            low = {str(k or "").strip().lower(): str(v or "").strip() for k, v in row.items()}
            d_raw = next((low[k] for k in low if "buchung" in k or "datum" in k or "date" in k), "")
            m_de = re.match(r"(\d{1,2})\.(\d{1,2})\.(20\d{2}|\d{2})", d_raw)
            if m_de:
                y = int(m_de.group(3))
                d_iso = f"{y + 2000 if y < 100 else y:04d}-{int(m_de.group(2)):02d}-{int(m_de.group(1)):02d}"
            else:
                d_iso = _iso_date(d_raw) or _today().isoformat()
            amt_raw = next((low[k] for k in low if "betrag" in k or "amount" in k or "umsatz" in k), "")
            amt = _num(amt_raw)
            if amt is None:
                continue
            gegen = next((low[k] for k in low if "beguenst" in k or "auftraggeber" in k or "empf" in k or "name" in k or "partner" in k), "")
            iban = re.sub(r"\s+", "", next((low[k] for k in low if "iban" in k or "kontonummer" in k), "")).upper()
            vwz = next((low[k] for k in low if "verwendung" in k or "zweck" in k or "text" in k), "")
            fp = domain.bank_fingerprint(d_iso, amt, gegen, vwz, iban)
            if fp in existing or domain_ext.bank_fuzzy_duplikat(d_iso, amt, gegen, vwz, existing_rows, import_batch=import_batch):
                skipped += 1
                continue
            fields: dict[str, Any] = {
                "Title": (gegen or vwz or f"Umsatz {d_iso}")[:200],
                "Buchungsdatum": _gdate_str(d_iso),
                "Betrag": amt,
                "Gegenkonto": gegen[:200],
                "Iban": iban,
                "Verwendungszweck": vwz[:500],
                "Fingerprint": fp,
                "ImportBatch": import_batch,
                "AbgleichStatus": "Offen",
            }
            if person_id:
                fields["PersonLookupId"] = person_id
            get_site().create("Kontoumsaetze", fields)
            existing.add(fp)
            existing_rows.append(fields)
            imported += 1
        _invalidate("Kontoumsaetze")
        _audit("CSV-Import", "InvoiceDesk", "Kontoumsaetze", file.filename or "csv", f"Importiert: {imported}, Duplikate übersprungen: {skipped}", person_id=person_id)
        return {"imported": imported, "skippedDuplicates": skipped}
    except Exception as exc:  # noqa: BLE001
        _handle_graph_err(exc, "CSV-Import fehlgeschlagen")


@app.post("/api/bank/{tx_id}/abgleichen")
async def api_bank_abgleichen(tx_id: int, request: Request):
    body = await request.json()
    ziel_typ = str(body.get("zielTyp") or "rechnung")  # rechnung | vertrag | loesen
    tx = next((r for r in _items("Kontoumsaetze", fresh=True) if r["_id"] == tx_id), None)
    if not tx:
        raise HTTPException(status_code=404, detail="Buchung nicht gefunden.")

    ok, msg = domain.bank_buchung_sperre_pruefen(tx, ziel_typ)
    if not ok:
        raise HTTPException(status_code=409, detail=msg)

    try:
        if ziel_typ == "vertrag":
            vid = int(body.get("vertragId") or 0)
            if not vid:
                raise HTTPException(status_code=400, detail="Bitte einen Vertrag auswählen.")
            get_site().update("Kontoumsaetze", tx_id, {"AbgleichStatus": "Abgeglichen (Vertrag)", "VertragLookupId": vid})
        elif ziel_typ == "rechnung":
            rid = int(body.get("rechnungId") or 0)
            if not rid:
                raise HTTPException(status_code=400, detail="Bitte eine Rechnung auswählen.")
            get_site().update("Kontoumsaetze", tx_id, {"AbgleichStatus": "Abgeglichen (Rechnung)", "RechnungLookupId": rid})
            get_site().update("Rechnungen", rid, {"Status": "Bezahlt"})
            _invalidate("Rechnungen")
        elif ziel_typ == "ignorieren":
            get_site().update("Kontoumsaetze", tx_id, {"AbgleichStatus": "Ignoriert"})
        else:
            raise HTTPException(status_code=400, detail="Unbekannter Abgleich-Typ.")
        _invalidate("Kontoumsaetze")
        _audit("Abgeglichen", "InvoiceDesk", "Kontoumsatz", f"TX-{tx_id}", f"Ziel: {ziel_typ}")
        return {"ok": True}
    except Exception as exc:  # noqa: BLE001
        _handle_graph_err(exc, "Bankabgleich fehlgeschlagen")


# ---------------------------------------------------------------------------
# SEPA-Zahlungsläufe (pain.001.003.03 XML – ausschließlich freigegebene Posten!)
# ---------------------------------------------------------------------------
@app.get("/api/sepa")
def api_sepa_list(person_id: int = Query(0, alias="personId")):
    pmap = _person_map()
    rows = []
    for r in _items("SEPA_Zahlungslaeufe"):
        if not _match_person(r, person_id):
            continue
        pid = _lid(r, "Person")
        rows.append({
            "id": r["_id"],
            "laufNr": str(r.get("Title") or ""),
            "ausfuehrungsdatum": _iso_date(r.get("Ausfuehrungsdatum")),
            "anzahl": int(r.get("AnzahlPosten") or 0),
            "summe": _num(r.get("Gesamtsumme")) or 0.0,
            "status": str(r.get("Status") or "Erstellt"),
            "personId": pid,
            "personName": pmap.get(pid, ""),
            "xmlDateiname": str(r.get("XmlDateiname") or ""),
        })
    rows.sort(key=lambda x: x["ausfuehrungsdatum"] or "", reverse=True)
    return rows


@app.post("/api/sepa/export")
async def api_sepa_export(request: Request):
    body = await request.json()
    pmap, bmap = _person_map(), _beteiligte_map()
    ids = {int(x) for x in (body.get("rechnungIds") or [])}
    exec_date = _parse_date(body.get("ausfuehrungsdatum")) or (_today() + timedelta(days=1))
    person_id = int(body.get("personId") or 0)

    sender = schreiben.sender_config()
    debtor_iban = str(body.get("debtorIban") or sender.get("iban") or "")
    debtor_bic = str(body.get("debtorBic") or sender.get("bic") or "")
    debtor_name = str(body.get("debtorName") or sender.get("name") or "Kontoinhaber")
    if person_id:
        p = next((x for x in _items("Personen_Haushalte") if x["_id"] == person_id), None)
        if p and not body.get("debtorIban") and p.get("StandardIban"):
            debtor_iban = str(p.get("StandardIban"))
            debtor_bic = str(p.get("StandardBic") or debtor_bic)
            debtor_name = str(p.get("Title") or debtor_name)

    alle = [_ser_rechnung(r, pmap, bmap) for r in _items("Rechnungen", fresh=True)]
    auswahl = [r for r in alle if (r["id"] in ids if ids else (r["sepaFreigegeben"] and r["status"] == "Freigegeben"))]
    lauf_nr = _next_number("SEPA", "SEPA", with_year=True)
    xml, info = domain.sepa_pain001_xml(
        msg_id=lauf_nr, debtor_name=debtor_name, debtor_iban=debtor_iban,
        debtor_bic=debtor_bic, exec_date=exec_date, payments=auswahl,
    )
    if info["anzahl"] == 0:
        raise HTTPException(status_code=400, detail="Keine gültigen, manuell für SEPA freigegebenen Rechnungen ausgewählt.")

    xml_bytes = xml.encode("utf-8")
    fname = f"{lauf_nr}.xml"
    try:
        up = get_site().upload("Ausgang/SEPA", fname, xml_bytes)
        lauf_fields: dict[str, Any] = {
            "Title": lauf_nr,
            "Ausfuehrungsdatum": gdate(exec_date),
            "AnzahlPosten": info["anzahl"],
            "Gesamtsumme": info["summe"],
            "Status": "Exportiert",
            "XmlDateiname": fname,
            "DriveItemId": up.get("id", ""),
        }
        if person_id:
            lauf_fields["PersonLookupId"] = person_id
        lauf_id = get_site().create("SEPA_Zahlungslaeufe", lauf_fields)
        for r in auswahl:
            if r["sepaFreigegeben"] and r["iban"]:
                get_site().update("Rechnungen", r["id"], {"Status": "Im Zahlungslauf", "SepaLaufLookupId": lauf_id})
        _invalidate("SEPA_Zahlungslaeufe", "Rechnungen")
        _audit("SEPA-Export", "InvoiceDesk", "SEPA-Lauf", lauf_nr, f"{info['anzahl']} Posten · {info['summe']:.2f} €", person_id=person_id)
    except Exception as exc:  # noqa: BLE001
        log.warning("SEPA-Ablage fehlgeschlagen (XML wird dennoch geliefert): %s", exc)

    return Response(
        content=xml_bytes, media_type="application/xml",
        headers={
            "Content-Disposition": f'attachment; filename="{fname}"',
            "X-SEPA-Count": str(info["anzahl"]),
            "X-SEPA-Sum": f"{info['summe']:.2f}",
        },
    )


# ---------------------------------------------------------------------------
# Vertragsakten (kategoriebasiert, periodische Rechnungen, Journal/PDF)
# ---------------------------------------------------------------------------
@app.get("/api/vertraege")
def api_vertraege_list(person_id: int = Query(0, alias="personId"), kategorie: str = Query("")):
    pmap, bmap = _person_map(), _beteiligte_map()
    rows = [_ser_vertrag(r, pmap, bmap) for r in _items("Vertragsakten") if _match_person(r, person_id)]
    if kategorie:
        rows = [r for r in rows if r["kategorie"] == kategorie]
    rows.sort(key=lambda x: (x["kategorie"], x["titel"].lower()))
    return rows


@app.post("/api/vertraege")
async def api_vertraege_create(request: Request):
    body = await request.json()
    try:
        site = get_site()
        kategorie = str(body.get("kategorie") or "Sonstiges")
        typ_id = str(body.get("typId") or "allgemein")
        titel = str(body.get("titel") or "Neue Akte").strip()
        zusatz = dict(body.get("zusatzdaten") or {})
        akten_nr = _next_number("Vertrag", "V", with_year=False)
        ordner = aktentypen.ordner_fuer_akte(kategorie, f"{akten_nr}_{titel}", typ_id, zusatz, domain.safe_filename)
        ordner_url = site.folder_url(ordner)

        allowed_art = site.choice_values("Vertragsakten", "Vertragsart")
        allowed_st = site.choice_values("Vertragsakten", "Status")
        status_raw = str(body.get("status") or "Aktiv")
        sp_status = aktentypen.sp_safe_vertragsstatus(status_raw, allowed_st)
        sp_art = aktentypen.sp_safe_vertragsart(typ_id, allowed_art)
        if status_raw != sp_status:
            zusatz["_status"] = status_raw

        fields: dict[str, Any] = {
            "Title": titel[:250],
            "AktenNr": akten_nr,
            "Kategorie": kategorie,
            "TypId": typ_id,
            "Vertragsart": sp_art or str(aktentypen.typ_by_id(typ_id).get("label") or typ_id),
            "Partner": str(body.get("partner") or ""),
            "Vertragsnummer": str(body.get("vertragsnummer") or ""),
            "Kundennummer": str(body.get("kundennummer") or ""),
            "Status": sp_status or "Aktiv",
            "Beginn": _gdate_str(body.get("beginn")),
            "Ende": _gdate_str(body.get("ende")),
            "KuendigungsfristMonate": int(body.get("kuendigungsfristMonate") or 0),
            "AutoVerlaengerung": _bool(body.get("autoVerlaengerung")),
            "Betrag": _num(body.get("betrag")) or 0.0,
            "Intervall": str(body.get("intervall") or "monatlich"),
            "Zahlungsart": str(body.get("zahlungsart") or "Lastschrift"),
            "NaechsteRechnungAm": _gdate_str(body.get("naechsteRechnungAm")),
            "OrdnerPfad": ordner,
            "AkteOrdnerUrl": ordner_url,
            "Notizen": aktentypen.encode_notizen(str(body.get("notizen") or ""), zusatz, typ_id),
        }
        pid = int(body.get("personId") or 0)
        if pid:
            fields["PersonLookupId"] = pid
        if body.get("beteiligterId"):
            fields["BeteiligterLookupId"] = int(body["beteiligterId"])

        nid = site.create("Vertragsakten", fields)
        _invalidate("Vertragsakten")
        _audit("Angelegt", "InvoiceDesk", "Vertragsakte", akten_nr, f"{titel} ({kategorie})", person_id=pid)
        return {"id": nid, "aktenNr": akten_nr, "ordnerPfad": ordner, "ordnerUrl": ordner_url}
    except Exception as exc:  # noqa: BLE001
        _handle_graph_err(exc, "Vertragsakte konnte nicht angelegt werden")


@app.patch("/api/vertraege/{item_id}")
async def api_vertraege_update(item_id: int, request: Request):
    body = await request.json()
    try:
        site = get_site()
        cur = next((r for r in _items("Vertragsakten", fresh=True) if r["_id"] == item_id), {})
        plain, zusatz = aktentypen.decode_notizen(cur.get("Notizen"))
        fields: dict[str, Any] = {}
        for k, col in {
            "titel": "Title", "kategorie": "Kategorie", "typId": "TypId", "partner": "Partner",
            "vertragsnummer": "Vertragsnummer", "kundennummer": "Kundennummer",
            "intervall": "Intervall", "zahlungsart": "Zahlungsart", "vertragsart": "Vertragsart",
        }.items():
            if k in body:
                fields[col] = body[k]
        if "typId" in body and "vertragsart" not in body:
            allowed_art = site.choice_values("Vertragsakten", "Vertragsart")
            sp_art = aktentypen.sp_safe_vertragsart(str(body["typId"]), allowed_art)
            fields["Vertragsart"] = sp_art or str(aktentypen.typ_by_id(str(body["typId"])).get("label") or body["typId"])
        for k, col in {"beginn": "Beginn", "ende": "Ende", "naechsteRechnungAm": "NaechsteRechnungAm"}.items():
            if k in body:
                fields[col] = _gdate_str(body[k])
        if "betrag" in body:
            fields["Betrag"] = _num(body["betrag"]) or 0.0
        if "kuendigungsfristMonate" in body:
            fields["KuendigungsfristMonate"] = int(body["kuendigungsfristMonate"] or 0)
        if "autoVerlaengerung" in body:
            fields["AutoVerlaengerung"] = _bool(body["autoVerlaengerung"])
        if "personId" in body and body["personId"]:
            fields["PersonLookupId"] = int(body["personId"])
        if "beteiligterId" in body and body["beteiligterId"]:
            fields["BeteiligterLookupId"] = int(body["beteiligterId"])
        need_notizen = "notizen" in body or "zusatzdaten" in body
        if "status" in body:
            st_raw = str(body["status"] or "Aktiv")
            allowed_st = site.choice_values("Vertragsakten", "Status")
            sp_st = aktentypen.sp_safe_vertragsstatus(st_raw, allowed_st)
            fields["Status"] = sp_st or "Aktiv"
            if st_raw != sp_st:
                zusatz["_status"] = st_raw
                need_notizen = True
            elif "_status" in zusatz:
                zusatz.pop("_status", None)
                need_notizen = True
        if need_notizen:
            if "notizen" in body:
                plain = str(body["notizen"] or "")
            if "zusatzdaten" in body and isinstance(body["zusatzdaten"], dict):
                hist_keep = zusatz.get("_historie")
                st_keep = zusatz.get("_status")
                zusatz = {k: v for k, v in body["zusatzdaten"].items() if not k.startswith("_")}
                if hist_keep:
                    zusatz["_historie"] = hist_keep
                if st_keep:
                    zusatz["_status"] = st_keep
            tid = str(body.get("typId") or cur.get("TypId") or "allgemein")
            fields["Notizen"] = aktentypen.encode_notizen(plain, zusatz, tid)
        site.update("Vertragsakten", item_id, fields)
        _invalidate("Vertragsakten")
        return {"ok": True}
    except Exception as exc:  # noqa: BLE001
        _handle_graph_err(exc, "Vertragsakte konnte nicht aktualisiert werden")


@app.post("/api/vertraege/{vertrag_id}/rechnung-erzeugen")
async def api_vertrag_rechnung_erzeugen(vertrag_id: int, request: Request):
    """Erzeugt eine periodische Vertragsrechnung mit strukturierter Nr. (Vertrags-/Kundennr + Periode) & Duplettenschutz."""
    body = await request.json() if (await request.body()) else {}
    pmap, bmap = _person_map(), _beteiligte_map()
    v_row = next((r for r in _items("Vertragsakten", fresh=True) if r["_id"] == vertrag_id), None)
    if not v_row:
        raise HTTPException(status_code=404, detail="Vertragsakte nicht gefunden.")
    v = _ser_vertrag(v_row, pmap, bmap)
    ref = _parse_date(body.get("datum")) or _parse_date(v["naechsteRechnungAm"]) or _today()
    re_nr_ext, periode = domain.vertrags_rechnungsnummer(v["vertragsnummer"], v["kundennummer"], v["aktenNr"], v["intervall"], ref)

    bestehende = [_ser_rechnung(r, pmap, bmap) for r in _items("Rechnungen", fresh=True)]
    kand = {
        "rechnungsnummer": re_nr_ext, "glaeubiger": v["partner"],
        "betrag": _num(body.get("betrag")) or v["betrag"],
        "rechnungsdatum": ref.isoformat(), "vertragId": vertrag_id, "periode": periode,
    }
    dups = domain.rechnung_duplikate(kand, bestehende)
    if dups and dups[0]["score"] >= 85 and not body.get("force"):
        return {"duplicateWarning": True, "duplicates": dups, "rechnungsnummer": re_nr_ext, "periode": periode}

    try:
        re_nr = _next_number("Rechnung", "RE", with_year=True)
        kontakt = bmap.get(v["beteiligterId"], {})
        fields: dict[str, Any] = {
            "Title": f"{v['titel']} ({periode})"[:250],
            "RechnungsNr": re_nr,
            "Belegart": "Rechnung",
            "Glaeubiger": v["partner"],
            "Rechnungsnummer": re_nr_ext,
            "Rechnungsdatum": gdate(ref),
            "FaelligAm": gdate(ref + timedelta(days=14)),
            "Betrag": kand["betrag"],
            "Status": "Offen",
            "SepaFreigegeben": False,  # Niemals automatisch!
            "Iban": kontakt.get("iban", ""),
            "Bic": kontakt.get("bic", ""),
            "Verwendungszweck": f"{v['vertragsnummer'] or v['kundennummer'] or v['aktenNr']} {periode}",
            "Periode": periode,
            "Kategorie": v["kategorie"],
            "VertragLookupId": vertrag_id,
        }
        if v["personId"]:
            fields["PersonLookupId"] = v["personId"]
        if v["beteiligterId"]:
            fields["BeteiligterLookupId"] = v["beteiligterId"]
        nid = get_site().create("Rechnungen", fields)
        # Nächsten Fälligkeitstermin fortschreiben
        step_m = {"monatlich": 1, "vierteljährlich": 3, "halbjährlich": 6, "jährlich": 12}.get(v["intervall"].lower(), 1)
        get_site().update("Vertragsakten", vertrag_id, {"NaechsteRechnungAm": gdate(domain.add_months(ref, step_m))})
        _invalidate("Rechnungen", "Vertragsakten")
        _audit("Vertragsrechnung erzeugt", "InvoiceDesk", "Rechnung", re_nr, f"{v['aktenNr']} · {periode} · {re_nr_ext}", person_id=v["personId"])
        return {"id": nid, "rechnungsNr": re_nr, "rechnungsnummer": re_nr_ext, "periode": periode}
    except Exception as exc:  # noqa: BLE001
        _handle_graph_err(exc, "Vertragsrechnung konnte nicht erzeugt werden")


@app.get("/api/vertraege/{vertrag_id}/pdf")
def api_vertrag_journal_pdf(vertrag_id: int):
    pmap, bmap = _person_map(), _beteiligte_map()
    v_row = next((r for r in _items("Vertragsakten") if r["_id"] == vertrag_id), None)
    if not v_row:
        raise HTTPException(status_code=404, detail="Vertragsakte nicht gefunden.")
    v = _ser_vertrag(v_row, pmap, bmap)
    journal = [_ser_journal(r, pmap) for r in _items("Schriftverkehr_Journal") if _lid(r, "Vertrag") == vertrag_id]
    rechnungen = [_ser_rechnung(r, pmap, bmap) for r in _items("Rechnungen") if _lid(r, "Vertrag") == vertrag_id]
    pdf = berichte.vertragsjournal_pdf(v, journal, rechnungen, v["personName"])
    return Response(content=pdf, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="Vertrag_{domain.safe_filename(v["aktenNr"])}.pdf"'})


# ---------------------------------------------------------------------------
# Leistungsakten (Multi-Person, Bescheide, Bescheidvergleich, Rechtsbehelfe, § 88 SGG)
# ---------------------------------------------------------------------------
@app.get("/api/leistungen")
def api_leistungen_list(person_id: int = Query(0, alias="personId")):
    pmap, bmap = _person_map(), _beteiligte_map()
    rows = [_ser_leistung(r, pmap, bmap) for r in _items("Leistungsakten") if _match_person(r, person_id)]
    rows.sort(key=lambda x: x["aktenNr"], reverse=True)
    return rows


@app.post("/api/leistungen")
async def api_leistungen_create(request: Request):
    body = await request.json()
    try:
        site = get_site()
        akten_nr = _next_number("Leistungsakte", "F", with_year=True)
        titel = str(body.get("titel") or body.get("leistungsart") or akten_nr).strip()
        ordner = f"Leistungsakten/{domain.safe_filename(akten_nr + '_' + titel)}"
        ordner_url = site.folder_url(ordner)
        pid = int(body.get("personId") or 0)
        fach = dict(body.get("fachdaten") or {})
        if body.get("mietvertragId"):
            fach["mietvertragId"] = int(body["mietvertragId"])
        fields: dict[str, Any] = {
            "Title": titel[:250],
            "AktenNr": akten_nr,
            "Leistungsart": str(body.get("leistungsart") or "Sonstige Leistung"),
            "Rechtsgebiet": str(body.get("rechtsgebiet") or "SGB II"),
            "Behoerde": str(body.get("behoerde") or ""),
            "Aktenzeichen": str(body.get("aktenzeichen") or ""),
            "Status": str(body.get("status") or "Antrag gestellt"),
            "AntragAm": _gdate_str(body.get("antragAm") or _today().isoformat()),
            "BwzVon": _gdate_str(body.get("bwzVon")),
            "BwzBis": _gdate_str(body.get("bwzBis")),
            "BetragMonat": _num(body.get("betragMonat")) or 0.0,
            "Prioritaet": str(body.get("prioritaet") or "Normal"),
            "OrdnerPfad": ordner,
            "AkteOrdnerUrl": ordner_url,
            "Notizen": domain_ext.encode_fach_notizen(str(body.get("notizen") or ""), fach),
        }
        if pid:
            fields["PersonLookupId"] = pid
        if body.get("beteiligterId"):
            fields["BeteiligterLookupId"] = int(body["beteiligterId"])
        nid = site.create("Leistungsakten", fields)
        _invalidate("Leistungsakten")
        _audit("Angelegt", "Leistungsakten", "Leistungsakte", akten_nr, titel, person_id=pid)
        return {"id": nid, "aktenNr": akten_nr, "ordnerPfad": ordner, "ordnerUrl": ordner_url}
    except Exception as exc:  # noqa: BLE001
        _handle_graph_err(exc, "Leistungsakte konnte nicht angelegt werden")


@app.patch("/api/leistungen/{item_id}")
async def api_leistungen_update(item_id: int, request: Request):
    body = await request.json()
    try:
        cur = next((r for r in _items("Leistungsakten", fresh=True) if r["_id"] == item_id), {})
        plain, fach = domain_ext.decode_fach_notizen(cur.get("Notizen"))
        fields: dict[str, Any] = {}
        for k, col in {
            "titel": "Title", "leistungsart": "Leistungsart", "rechtsgebiet": "Rechtsgebiet",
            "behoerde": "Behoerde", "aktenzeichen": "Aktenzeichen", "status": "Status",
            "prioritaet": "Prioritaet",
        }.items():
            if k in body:
                fields[col] = body[k]
        for k, col in {"antragAm": "AntragAm", "bwzVon": "BwzVon", "bwzBis": "BwzBis"}.items():
            if k in body:
                fields[col] = _gdate_str(body[k])
        if "betragMonat" in body:
            fields["BetragMonat"] = _num(body["betragMonat"]) or 0.0
        if "personId" in body and body["personId"]:
            fields["PersonLookupId"] = int(body["personId"])
        if "beteiligterId" in body and body["beteiligterId"]:
            fields["BeteiligterLookupId"] = int(body["beteiligterId"])
        if "notizen" in body:
            plain = str(body["notizen"] or "")
        if "fachdaten" in body and isinstance(body["fachdaten"], dict):
            fach.update(body["fachdaten"])
        if "mietvertragId" in body:
            fach["mietvertragId"] = int(body["mietvertragId"] or 0)
        if "notizen" in body or "fachdaten" in body or "mietvertragId" in body:
            fields["Notizen"] = domain_ext.encode_fach_notizen(plain, fach)
        get_site().update("Leistungsakten", item_id, fields)
        _invalidate("Leistungsakten")
        return {"ok": True}
    except Exception as exc:  # noqa: BLE001
        _handle_graph_err(exc, "Leistungsakte konnte nicht aktualisiert werden")


@app.get("/api/leistungen/{akte_id}/pdf")
def api_leistung_pdf(akte_id: int):
    pmap, bmap = _person_map(), _beteiligte_map()
    row = next((r for r in _items("Leistungsakten") if r["_id"] == akte_id), None)
    if not row:
        raise HTTPException(status_code=404, detail="Leistungsakte nicht gefunden.")
    akte = _ser_leistung(row, pmap, bmap)
    bescheide = [_ser_bescheid(r, pmap) for r in _items("Bescheide") if _lid(r, "Leistungsakte") == akte_id]
    fristen = [_ser_frist(r, pmap) for r in _items("Fristen_Aufgaben") if _lid(r, "Leistungsakte") == akte_id]
    rbs = [_ser_rechtsbehelf(r, pmap) for r in _items("Rechtsbehelfe") if _lid(r, "Leistungsakte") == akte_id]
    zahlungen = [_ser_zahlung(r, pmap) for r in _items("Zahlungen_Forderungen") if _lid(r, "Leistungsakte") == akte_id]
    pdf = berichte.leistungsakte_pdf(akte, bescheide, fristen, rbs, zahlungen, akte["personName"])
    return Response(content=pdf, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="Leistungsakte_{domain.safe_filename(akte["aktenNr"])}.pdf"'})


# ---------------------------------------------------------------------------
# Bescheide & Bescheidvergleich
# ---------------------------------------------------------------------------
@app.get("/api/bescheide")
def api_bescheide_list(person_id: int = Query(0, alias="personId"), akte_id: int = Query(0, alias="akteId")):
    pmap = _person_map()
    rows = [_ser_bescheid(r, pmap) for r in _items("Bescheide") if _match_person(r, person_id)]
    if akte_id:
        rows = [r for r in rows if r["leistungsakteId"] == akte_id]
    rows.sort(key=lambda x: x["bescheiddatum"] or "", reverse=True)
    return rows


@app.post("/api/bescheide")
async def api_bescheide_create(request: Request):
    body = await request.json()
    try:
        bd = _parse_date(body.get("bescheiddatum")) or _today()
        zd = _parse_date(body.get("zugangAm"))
        if body.get("fristAutomatisch", True):
            fres = domain.frist_berechnen(zd or bd, bekanntgabe_fiktion=(zd is None), monate=1)
            frist_ende = _parse_date(fres["fristEnde"])
        else:
            frist_ende = _parse_date(body.get("rechtsbehelfsfristAm"))
        pid = int(body.get("personId") or 0)
        akte_id = int(body.get("leistungsakteId") or 0)
        mb = body.get("monatsbetraege") or {}
        fields: dict[str, Any] = {
            "Title": str(body.get("titel") or f"{body.get('bescheidart') or 'Bescheid'} vom {bd.strftime('%d.%m.%Y')}")[:250],
            "Bescheidart": str(body.get("bescheidart") or "Bewilligungsbescheid"),
            "Bescheiddatum": gdate(bd),
            "ZugangAm": gdate(zd) if zd else None,
            "BwzVon": _gdate_str(body.get("bwzVon")),
            "BwzBis": _gdate_str(body.get("bwzBis")),
            "BetragMonat": _num(body.get("betragMonat")) or 0.0,
            "Vorlaeufig": _bool(body.get("vorlaeufig")),
            "RechtsbehelfsfristAm": gdate(frist_ende) if frist_ende else None,
            "Status": str(body.get("status") or "Aktiv"),
            "MonatsbetraegeJson": json.dumps(mb if isinstance(mb, dict) else {}, ensure_ascii=False),
            "Notizen": str(body.get("notizen") or ""),
        }
        if akte_id:
            fields["LeistungsakteLookupId"] = akte_id
        if pid:
            fields["PersonLookupId"] = pid
        nid = get_site().create("Bescheide", fields)

        # Automatisch Rechtsbehelfsfrist in Fristen_Aufgaben eintragen
        if frist_ende and body.get("fristAnlegen", True):
            fr_fields: dict[str, Any] = {
                "Title": f"Widerspruchsfrist: {fields['Title']}"[:240],
                "Modul": "Leistungsakten",
                "Art": "Widerspruchsfrist",
                "FaelligAm": gdate(frist_ende),
                "Prioritaet": "Hoch",
                "Status": "Offen",
                "BezugTyp": "Bescheid",
                "BezugNr": str(nid),
            }
            if akte_id:
                fr_fields["LeistungsakteLookupId"] = akte_id
            if pid:
                fr_fields["PersonLookupId"] = pid
            get_site().create("Fristen_Aufgaben", fr_fields)
            _invalidate("Fristen_Aufgaben")

        _invalidate("Bescheide")
        _audit("Angelegt", "Leistungsakten", "Bescheid", f"BS-{nid}", fields["Title"], person_id=pid)
        return {"id": nid, "rechtsbehelfsfristAm": frist_ende.isoformat() if frist_ende else ""}
    except Exception as exc:  # noqa: BLE001
        _handle_graph_err(exc, "Bescheid konnte nicht angelegt werden")


@app.post("/api/bescheide/vergleich")
async def api_bescheide_vergleich(request: Request):
    body = await request.json()
    pmap = _person_map()
    rows = {r["_id"]: _ser_bescheid(r, pmap) for r in _items("Bescheide")}
    alt = rows.get(int(body.get("altId") or 0))
    neu = rows.get(int(body.get("neuId") or 0))
    if not alt or not neu:
        raise HTTPException(status_code=404, detail="Bitte zwei gültige Bescheide für den Vergleich auswählen.")
    return domain.bescheid_vergleich(alt, neu)


@app.get("/api/bescheide/vergleich/pdf")
def api_bescheide_vergleich_pdf(alt_id: int = Query(..., alias="altId"), neu_id: int = Query(..., alias="neuId")):
    pmap = _person_map()
    rows = {r["_id"]: _ser_bescheid(r, pmap) for r in _items("Bescheide")}
    alt, neu = rows.get(alt_id), rows.get(neu_id)
    if not alt or not neu:
        raise HTTPException(status_code=404, detail="Bescheide nicht gefunden.")
    vgl = domain.bescheid_vergleich(alt, neu)
    pdf = berichte.bescheidvergleich_pdf(vgl, alt["titel"] + " vs. " + neu["titel"], neu["personName"] or alt["personName"])
    return Response(content=pdf, media_type="application/pdf", headers={"Content-Disposition": 'inline; filename="Bescheidvergleich.pdf"'})


# ---------------------------------------------------------------------------
# Rechtsbehelfe (§ 88 SGG Untätigkeit)
# ---------------------------------------------------------------------------
@app.get("/api/rechtsbehelfe")
def api_rb_list(person_id: int = Query(0, alias="personId"), akte_id: int = Query(0, alias="akteId")):
    pmap = _person_map()
    rows = [_ser_rechtsbehelf(r, pmap) for r in _items("Rechtsbehelfe") if _match_person(r, person_id)]
    if akte_id:
        rows = [r for r in rows if r["leistungsakteId"] == akte_id]
    rows.sort(key=lambda x: x["eingereichtAm"] or "", reverse=True)
    return rows


@app.post("/api/rechtsbehelfe")
async def api_rb_create(request: Request):
    body = await request.json()
    try:
        rb_nr = _next_number("Rechtsbehelf", "RB", with_year=True)
        pid = int(body.get("personId") or 0)
        eing = _parse_date(body.get("eingereichtAm")) or _today()
        art = str(body.get("art") or "Widerspruch")
        unt = domain.untaetigkeit_pruefen(eing, art, _today())
        fields: dict[str, Any] = {
            "Title": str(body.get("titel") or f"{art} ({rb_nr})")[:250],
            "RbNr": rb_nr,
            "Art": art,
            "Aktenzeichen": str(body.get("aktenzeichen") or ""),
            "EingereichtAm": gdate(eing),
            "Versandart": str(body.get("versandart") or "Post"),
            "FristEnde": _gdate_str(body.get("fristEnde") or unt.get("stichtag")),
            "Status": str(body.get("status") or "Eingereicht"),
            "Ergebnis": str(body.get("ergebnis") or ""),
            "Notizen": str(body.get("notizen") or ""),
        }
        if body.get("leistungsakteId"):
            fields["LeistungsakteLookupId"] = int(body["leistungsakteId"])
        if body.get("bescheidId"):
            fields["BescheidLookupId"] = int(body["bescheidId"])
        if pid:
            fields["PersonLookupId"] = pid
        nid = get_site().create("Rechtsbehelfe", fields)
        _invalidate("Rechtsbehelfe")
        _audit("Angelegt", "Leistungsakten", "Rechtsbehelf", rb_nr, f"{art} · {fields['Title']}", person_id=pid)
        return {"id": nid, "rbNr": rb_nr, "untaetigkeit": unt}
    except Exception as exc:  # noqa: BLE001
        _handle_graph_err(exc, "Rechtsbehelf konnte nicht angelegt werden")


@app.patch("/api/rechtsbehelfe/{item_id}")
async def api_rb_update(item_id: int, request: Request):
    body = await request.json()
    try:
        fields: dict[str, Any] = {}
        for k, col in {
            "titel": "Title", "art": "Art", "versandart": "Versandart",
            "status": "Status", "ergebnis": "Ergebnis", "aktenzeichen": "Aktenzeichen", "notizen": "Notizen",
        }.items():
            if k in body:
                fields[col] = body[k]
        if "eingereichtAm" in body:
            fields["EingereichtAm"] = _gdate_str(body["eingereichtAm"])
        if "fristEnde" in body:
            fields["FristEnde"] = _gdate_str(body["fristEnde"])
        if "leistungsakteId" in body and body["leistungsakteId"]:
            fields["LeistungsakteLookupId"] = int(body["leistungsakteId"])
        if "bescheidId" in body and body["bescheidId"]:
            fields["BescheidLookupId"] = int(body["bescheidId"])
        if "personId" in body and body["personId"]:
            fields["PersonLookupId"] = int(body["personId"])
        get_site().update("Rechtsbehelfe", item_id, fields)
        _invalidate("Rechtsbehelfe")
        return {"ok": True}
    except Exception as exc:  # noqa: BLE001
        _handle_graph_err(exc, "Rechtsbehelf konnte nicht aktualisiert werden")


# ---------------------------------------------------------------------------
# Fristen, Aufgaben & Fristenrechner (SGB / AO / § 193 BGB)
# ---------------------------------------------------------------------------
@app.get("/api/fristen")
def api_fristen_list(person_id: int = Query(0, alias="personId"), status: str = Query("")):
    pmap = _person_map()
    rows = [_ser_frist(r, pmap) for r in _items("Fristen_Aufgaben") if _match_person(r, person_id)]
    if status:
        rows = [r for r in rows if r["status"] == status]
    rows.sort(key=lambda x: x["faelligAm"] or "9999")
    return rows


@app.post("/api/fristen")
async def api_fristen_create(request: Request):
    body = await request.json()
    try:
        pid = int(body.get("personId") or 0)
        fields: dict[str, Any] = {
            "Title": str(body.get("titel") or "Neue Frist")[:250],
            "Modul": str(body.get("modul") or "Leistungsakten"),
            "Art": str(body.get("art") or "Frist"),
            "FaelligAm": _gdate_str(body.get("faelligAm") or _today().isoformat()),
            "Prioritaet": str(body.get("prioritaet") or "Normal"),
            "Status": "Offen",
            "BezugTyp": str(body.get("bezugTyp") or ""),
            "BezugNr": str(body.get("bezugNr") or ""),
            "Notizen": str(body.get("notizen") or ""),
        }
        if pid:
            fields["PersonLookupId"] = pid
        if body.get("vertragId"):
            fields["VertragLookupId"] = int(body["vertragId"])
        if body.get("leistungsakteId"):
            fields["LeistungsakteLookupId"] = int(body["leistungsakteId"])
        if body.get("steuerakteId"):
            fields["SteuerakteLookupId"] = int(body["steuerakteId"])
        nid = get_site().create("Fristen_Aufgaben", fields)
        _invalidate("Fristen_Aufgaben")
        return {"id": nid}
    except Exception as exc:  # noqa: BLE001
        _handle_graph_err(exc, "Frist konnte nicht angelegt werden")


@app.patch("/api/fristen/{item_id}")
async def api_fristen_update(item_id: int, request: Request):
    body = await request.json()
    try:
        fields: dict[str, Any] = {}
        for k, col in {
            "status": "Status", "prioritaet": "Prioritaet", "notizen": "Notizen",
            "titel": "Title", "modul": "Modul", "art": "Art", "bezugTyp": "BezugTyp", "bezugNr": "BezugNr",
        }.items():
            if k in body:
                fields[col] = body[k]
        if "faelligAm" in body:
            fields["FaelligAm"] = _gdate_str(body["faelligAm"])
        for lk_k, lk_col in {"personId": "PersonLookupId", "vertragId": "VertragLookupId", "leistungsakteId": "LeistungsakteLookupId", "steuerakteId": "SteuerakteLookupId"}.items():
            if lk_k in body and body[lk_k]:
                fields[lk_col] = int(body[lk_k])
        get_site().update("Fristen_Aufgaben", item_id, fields)
        _invalidate("Fristen_Aufgaben")
        return {"ok": True}
    except Exception as exc:  # noqa: BLE001
        _handle_graph_err(exc, "Frist konnte nicht aktualisiert werden")


@app.post("/api/fristen/rechner")
async def api_fristen_rechner(request: Request):
    body = await request.json()
    d = _parse_date(body.get("ereignisDatum"))
    if not d:
        raise HTTPException(status_code=400, detail="Bitte ein gültiges Ausgangsdatum angeben.")
    return domain.frist_berechnen(
        d,
        rechtsgebiet=str(body.get("rechtsgebiet") or "SGB"),
        bekanntgabe_fiktion=_bool(body.get("bekanntgabeFiktion", True)),
        monate=int(body.get("monate") or 1),
        tage=int(body.get("tage") or 0),
        fiktion_tage=int(body.get("fiktionTage") or 4),
    )


# ---------------------------------------------------------------------------
# Zahlungen & Forderungen (personentreue Übergabe an InvoiceDesk!)
# ---------------------------------------------------------------------------
@app.get("/api/zahlungen")
def api_zahlungen_list(person_id: int = Query(0, alias="personId"), akte_id: int = Query(0, alias="akteId")):
    pmap = _person_map()
    rows = [_ser_zahlung(r, pmap) for r in _items("Zahlungen_Forderungen") if _match_person(r, person_id)]
    if akte_id:
        rows = [r for r in rows if r["leistungsakteId"] == akte_id]
    rows.sort(key=lambda x: x["faelligAm"] or "9999")
    return rows


@app.post("/api/zahlungen")
async def api_zahlungen_create(request: Request):
    body = await request.json()
    try:
        pid = int(body.get("personId") or 0)
        fields: dict[str, Any] = {
            "Title": str(body.get("titel") or "Zahlung / Forderung")[:250],
            "Art": str(body.get("art") or "Forderung"),
            "Betrag": _num(body.get("betrag")) or 0.0,
            "FaelligAm": _gdate_str(body.get("faelligAm")),
            "BezahltAm": _gdate_str(body.get("bezahltAm")),
            "Status": str(body.get("status") or "Offen"),
            "Empfaenger": str(body.get("empfaenger") or ""),
            "Aktenzeichen": str(body.get("aktenzeichen") or ""),
            "Iban": re.sub(r"\s+", "", str(body.get("iban") or "")).upper(),
            "Notizen": str(body.get("notizen") or ""),
        }
        if body.get("leistungsakteId"):
            fields["LeistungsakteLookupId"] = int(body["leistungsakteId"])
        if pid:
            fields["PersonLookupId"] = pid
        nid = get_site().create("Zahlungen_Forderungen", fields)
        _invalidate("Zahlungen_Forderungen")
        return {"id": nid}
    except Exception as exc:  # noqa: BLE001
        _handle_graph_err(exc, "Zahlung/Forderung konnte nicht angelegt werden")


@app.post("/api/zahlungen/{z_id}/an-invoicedesk")
def api_zahlung_an_invoicedesk(z_id: int):
    """Übergibt eine Forderung personentreu an das InvoiceDesk-Rechnungseingangsbuch (niemals Fallback auf Standard-Person!)."""
    z = next((r for r in _items("Zahlungen_Forderungen", fresh=True) if r["_id"] == z_id), None)
    if not z:
        raise HTTPException(status_code=404, detail="Forderung nicht gefunden.")
    if _lid(z, "UebergebenRechnung"):
        raise HTTPException(status_code=409, detail="Diese Forderung wurde bereits an InvoiceDesk übergeben.")
    person_id = _lid(z, "Person")
    akte_id = _lid(z, "Leistungsakte")
    if not person_id and akte_id:
        akte = next((a for a in _items("Leistungsakten") if a["_id"] == akte_id), None)
        if akte:
            person_id = _lid(akte, "Person")
    if not person_id:
        raise HTTPException(status_code=400, detail="Keine eindeutige Person hinterlegt – Übergabe abgebrochen (personentreue Zuordnung erforderlich).")

    try:
        re_nr = _next_number("Rechnung", "RE", with_year=True)
        fields: dict[str, Any] = {
            "Title": f"[Forderung] {z.get('Title') or re_nr}"[:250],
            "RechnungsNr": re_nr,
            "Belegart": "Forderung / Rückforderung",
            "Glaeubiger": str(z.get("Empfaenger") or ""),
            "Rechnungsnummer": str(z.get("Aktenzeichen") or f"ZF-{z_id}"),
            "Rechnungsdatum": gdate(_today()),
            "FaelligAm": z.get("FaelligAm") or gdate(_today() + timedelta(days=14)),
            "Betrag": _num(z.get("Betrag")) or 0.0,
            "Status": "Offen",
            "SepaFreigegeben": False,  # Manuelle Prüfung zwingend!
            "Iban": str(z.get("Iban") or ""),
            "Verwendungszweck": str(z.get("Aktenzeichen") or z.get("Title") or ""),
            "Kategorie": "Finanzen",
            "PersonLookupId": person_id,
            "Notizen": f"Personentreu übergeben aus Leistungsakten (ZF-{z_id}).",
        }
        if akte_id:
            fields["LeistungsakteLookupId"] = akte_id
        rid = get_site().create("Rechnungen", fields)
        get_site().update("Zahlungen_Forderungen", z_id, {"UebergebenRechnungLookupId": rid, "Status": "An InvoiceDesk übergeben"})
        _invalidate("Rechnungen", "Zahlungen_Forderungen")
        _audit("Übergeben an InvoiceDesk", "Leistungsakten", "Forderung", f"ZF-{z_id}", f"-> {re_nr} (Person #{person_id})", person_id=person_id)
        return {"ok": True, "rechnungId": rid, "rechnungsNr": re_nr, "personId": person_id}
    except Exception as exc:  # noqa: BLE001
        _handle_graph_err(exc, "Übergabe an InvoiceDesk fehlgeschlagen")


# ---------------------------------------------------------------------------
# Steuerakten (VZ-basiert)
# ---------------------------------------------------------------------------
@app.get("/api/steuer")
def api_steuer_list(person_id: int = Query(0, alias="personId")):
    pmap = _person_map()
    rows = [_ser_steuer(r, pmap) for r in _items("Steuerakten") if _match_person(r, person_id)]
    rows.sort(key=lambda x: (x["vz"] or "0000", x["aktenNr"]), reverse=True)
    return rows


@app.post("/api/steuer")
async def api_steuer_create(request: Request):
    body = await request.json()
    vz = str(body.get("vz") or "").strip()
    if not re.fullmatch(r"20\d{2}", vz):
        raise HTTPException(status_code=400, detail="Bitte einen gültigen Veranlagungszeitraum (VZ, z. B. 2025) angeben.")
    try:
        site = get_site()
        akten_nr = _next_number("Steuerakte", "ST", with_year=False)
        steuerart = str(body.get("steuerart") or "Einkommensteuer")
        titel = str(body.get("titel") or f"{steuerart} VZ {vz}").strip()
        ordner = f"Steuerakten/VZ_{vz}/{domain.safe_filename(akten_nr + '_' + steuerart)}"
        ordner_url = site.folder_url(ordner)
        pid = int(body.get("personId") or 0)
        fach = dict(body.get("fachdaten") or {})
        fields: dict[str, Any] = {
            "Title": titel[:250],
            "AktenNr": akten_nr,
            "VZ": vz,
            "Steuerart": steuerart,
            "Finanzamt": str(body.get("finanzamt") or ""),
            "Steuernummer": str(body.get("steuernummer") or ""),
            "Status": str(body.get("status") or "In Vorbereitung"),
            "AbgabefristAm": _gdate_str(body.get("abgabefristAm")),
            "EingereichtAm": _gdate_str(body.get("eingereichtAm")),
            "BescheidAm": _gdate_str(body.get("bescheidAm")),
            "ErgebnisBetrag": _num(body.get("ergebnisBetrag")),
            "OrdnerPfad": ordner,
            "AkteOrdnerUrl": ordner_url,
            "Notizen": domain_ext.encode_fach_notizen(str(body.get("notizen") or ""), fach),
        }
        if pid:
            fields["PersonLookupId"] = pid
        nid = site.create("Steuerakten", fields)
        _invalidate("Steuerakten")
        _audit("Angelegt", "Steuerakten", "Steuerakte", akten_nr, f"VZ {vz} · {steuerart}", person_id=pid)
        return {"id": nid, "aktenNr": akten_nr, "ordnerPfad": ordner, "ordnerUrl": ordner_url}
    except Exception as exc:  # noqa: BLE001
        _handle_graph_err(exc, "Steuerakte konnte nicht angelegt werden")


@app.get("/api/steuer/{item_id}/pdf")
def api_steuer_pdf(item_id: int):
    pmap = _person_map()
    row = next((r for r in _items("Steuerakten") if r["_id"] == item_id), None)
    if not row:
        raise HTTPException(status_code=404, detail="Steuerakte nicht gefunden.")
    akte = _ser_steuer(row, pmap)
    fristen = [_ser_frist(r, pmap) for r in _items("Fristen_Aufgaben") if _lid(r, "Steuerakte") == item_id]
    pdf = berichte.steuerakte_pdf(akte, fristen, akte["personName"])
    return Response(content=pdf, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="Steuerakte_{domain.safe_filename(akte["aktenNr"])}.pdf"'})


# ---------------------------------------------------------------------------
# Schriftverkehr, Journal, DIN-5008-/Gesamt-PDF & Versandnachweis
# ---------------------------------------------------------------------------
@app.get("/api/journal")
def api_journal_list(person_id: int = Query(0, alias="personId"), vertrag_id: int = Query(0, alias="vertragId"), leistung_id: int = Query(0, alias="leistungsakteId")):
    pmap = _person_map()
    rows = [_ser_journal(r, pmap) for r in _items("Schriftverkehr_Journal") if _match_person(r, person_id)]
    if vertrag_id:
        rows = [r for r in rows if r["vertragId"] == vertrag_id]
    if leistung_id:
        rows = [r for r in rows if r["leistungsakteId"] == leistung_id]
    rows.sort(key=lambda x: (x["datum"] or "", x["id"]), reverse=True)
    return rows


@app.post("/api/journal")
async def api_journal_create(request: Request):
    body = await request.json()
    try:
        sv_nr = _next_number("Schriftverkehr", "SV", with_year=True)
        pid = int(body.get("personId") or 0)
        fields: dict[str, Any] = {
            "Title": str(body.get("titel") or sv_nr)[:250],
            "SvNr": sv_nr,
            "Datum": _gdate_str(body.get("datum") or _today().isoformat()),
            "Richtung": str(body.get("richtung") or "Ausgehend"),
            "Kanal": str(body.get("kanal") or "Telefonat / Notiz"),
            "Partner": str(body.get("partner") or ""),
            "EmpfaengerEmail": str(body.get("empfaengerEmail") or ""),
            "EmpfaengerFax": str(body.get("empfaengerFax") or ""),
            "Aktenzeichen": str(body.get("aktenzeichen") or ""),
            "Status": str(body.get("status") or "Protokolliert"),
            "Inhalt": str(body.get("inhalt") or ""),
        }
        if pid:
            fields["PersonLookupId"] = pid
        if body.get("vertragId"):
            fields["VertragLookupId"] = int(body["vertragId"])
        if body.get("leistungsakteId"):
            fields["LeistungsakteLookupId"] = int(body["leistungsakteId"])
        if body.get("steuerakteId"):
            fields["SteuerakteLookupId"] = int(body["steuerakteId"])
        nid = get_site().create("Schriftverkehr_Journal", fields)
        _invalidate("Schriftverkehr_Journal")
        _audit("Erfasst", "Schriftverkehr", "Journal", sv_nr, f"{fields['Kanal']} · {fields['Title']}", person_id=pid)
        return {"id": nid, "svNr": sv_nr}
    except Exception as exc:  # noqa: BLE001
        _handle_graph_err(exc, "Journaleintrag konnte nicht angelegt werden")


@app.post("/api/schreiben/erstellen")
async def api_schreiben_erstellen(
    titel: str = Form(...),
    empfaengerName: str = Form(...),
    empfaengerAnschrift: str = Form(""),
    empfaengerEmail: str = Form(""),
    empfaengerFax: str = Form(""),
    kanal: str = Form("Brief / Post"),
    aktenzeichen: str = Form(""),
    meinZeichen: str = Form(""),
    betreff: str = Form(...),
    betreff2: str = Form(""),
    text: str = Form(""),
    format: str = Form("gesamt_pdf"),  # pdf | gesamt_pdf | docx | eml
    includeBank: str = Form("true"),
    personId: int = Form(0),
    vertragId: int = Form(0),
    leistungsakteId: int = Form(0),
    steuerakteId: int = Form(0),
    anhaenge: list[UploadFile] = File(default=[]),
):
    """Erstellt DIN-5008-Brief / Gesamt-PDF / DOCX / EML UND legt immer einen Eintrag in Schriftverkehr_Journal an."""
    sender = schreiben.sender_config()
    inc_bank = _bool(includeBank)
    att_tuples: list[tuple[str, bytes, str]] = []
    for f in anhaenge:
        data = await f.read()
        if data:
            att_tuples.append((domain.safe_filename(f.filename or "Anlage.pdf"), data, f.content_type or "application/pdf"))

    brief = schreiben.brief_pdf(
        empfaenger_name=empfaengerName, empfaenger_anschrift=empfaengerAnschrift,
        ihr_zeichen=aktenzeichen or "-", mein_zeichen=meinZeichen or "-",
        datum=_today(), betreff1=betreff, betreff2=betreff2,
        body_text=text, anlagen_list=[a[0] for a in att_tuples],
        include_bank=inc_bank, sender=sender,
    )
    if format == "docx":
        out_bytes = schreiben.brief_docx(
            sender["name"], f"{empfaengerName}\n{empfaengerAnschrift}", betreff,
            aktenzeichen, text, [a[0] for a in att_tuples], _today(),
            mein_zeichen=meinZeichen, betreff2=betreff2, include_bank=inc_bank, sender=sender,
        )
        ext, ctype = "docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    elif format == "eml":
        out_bytes = schreiben.entwurf_eml(
            empfaengerEmail, betreff, text, att_tuples,
            include_signature=True, include_bank=inc_bank, sender=sender,
        )
        ext, ctype = "eml", "message/rfc822"
    elif format == "gesamt_pdf" and att_tuples:
        out_bytes, _skipped = schreiben.gesamt_pdf_mit_info(
            brief, att_tuples, include_cover=True, bezug_label=meinZeichen or aktenzeichen or "InvoiceDesk & Leistungsakten",
            betreff=betreff, sender=sender,
        )
        ext, ctype = "pdf", "application/pdf"
    else:
        out_bytes = brief
        ext, ctype = "pdf", "application/pdf"

    sv_nr = _next_number("Schriftverkehr", "SV", with_year=True)
    fname = f"{sv_nr}_{domain.safe_filename(titel, 60)}.{ext}"
    try:
        up = get_site().upload("Schriftverkehr", fname, out_bytes)
        j_fields: dict[str, Any] = {
            "Title": titel[:250],
            "SvNr": sv_nr,
            "Datum": gdate(_today()),
            "Richtung": "Ausgehend",
            "Kanal": kanal,
            "Partner": empfaengerName,
            "EmpfaengerEmail": empfaengerEmail,
            "EmpfaengerFax": empfaengerFax,
            "Aktenzeichen": aktenzeichen,
            "Status": "Erstellt (Entwurf)" if format == "eml" else "Erstellt",
            "DateiLink": up.get("webUrl", ""),
            "Inhalt": text[:2000],
        }
        if personId:
            j_fields["PersonLookupId"] = personId
        if vertragId:
            j_fields["VertragLookupId"] = vertragId
        if leistungsakteId:
            j_fields["LeistungsakteLookupId"] = leistungsakteId
        if steuerakteId:
            j_fields["SteuerakteLookupId"] = steuerakteId
        jid = get_site().create("Schriftverkehr_Journal", j_fields)
        _invalidate("Schriftverkehr_Journal")
        _audit("Schreiben erstellt", "Schriftverkehr", "Journal", sv_nr, f"{format.upper()} · {kanal} · {empfaengerName}", person_id=personId)
    except Exception as exc:  # noqa: BLE001
        log.warning("Schriftverkehr-Ablage fehlgeschlagen: %s", exc)
        jid = 0

    return Response(
        content=out_bytes, media_type=ctype,
        headers={
            "Content-Disposition": f'attachment; filename="{fname}"',
            "X-Journal-Id": str(jid),
            "X-Sv-Nr": sv_nr,
        },
    )


@app.post("/api/journal/{journal_id}/versandnachweis")
async def api_journal_versandnachweis(journal_id: int, datei: UploadFile = File(...), kanal: str = Form(""), status: str = Form("Versendet (Nachweis hinterlegt)")):
    """Lädt einen Sendebericht (Fax), Versandbestätigung (E-Mail) oder Einlieferungsbeleg hoch und verknüpft ihn im Journal."""
    data = await datei.read()
    name = domain.safe_filename(datei.filename or "Versandnachweis.pdf")
    try:
        up = get_site().upload("Schriftverkehr/Versandnachweise", name, data)
        fields: dict[str, Any] = {
            "VersandnachweisLink": up.get("webUrl", ""),
            "VersandnachweisName": up.get("name", name),
            "Status": status,
        }
        if kanal:
            fields["Kanal"] = kanal
        get_site().update("Schriftverkehr_Journal", journal_id, fields)
        _invalidate("Schriftverkehr_Journal")
        _audit("Versandnachweis", "Schriftverkehr", "Journal", f"SV#{journal_id}", name)
        return {"ok": True, "name": up.get("name", name), "url": up.get("webUrl", "")}
    except Exception as exc:  # noqa: BLE001
        _handle_graph_err(exc, "Versandnachweis konnte nicht hochgeladen werden")


# ---------------------------------------------------------------------------
# Liquidität (30 / 60 / 90 Tage) & Kalender
# ---------------------------------------------------------------------------
@app.get("/api/liquiditaet")
def api_liquiditaet(person_id: int = Query(0, alias="personId"), start_saldo: float = Query(0.0, alias="startSaldo")):
    pmap, bmap = _person_map(), _beteiligte_map()
    heute = _today()
    rechnungen = [_ser_rechnung(r, pmap, bmap) for r in _items("Rechnungen") if _match_person(r, person_id)]
    ratenplaene = [_ser_ratenplan(r, pmap) for r in _items("Ratenplaene") if _match_person(r, person_id)]
    vertraege = [_ser_vertrag(r, pmap, bmap) for r in _items("Vertragsakten") if _match_person(r, person_id)]
    leistungen = [_ser_leistung(r, pmap, bmap) for r in _items("Leistungsakten") if _match_person(r, person_id)]

    def _window(days: int) -> dict[str, Any]:
        end = (heute + timedelta(days=days)).isoformat()
        re_sum = sum(r["betrag"] for r in rechnungen if r["status"] in ("Offen", "Freigegeben", "Mahnung", "In Prüfung") and (not r["faelligAm"] or r["faelligAm"] <= end))
        rp_sum = sum(
            float(rt.get("planBetrag") or 0) - float(rt.get("gezahltBetrag") or 0)
            for p in ratenplaene for rt in p["raten"]
            if rt.get("status") != "Bezahlt" and (rt.get("faelligAm") or "9999") <= end
        )
        mon_faktor = days / 30.0
        fix = sum(
            v["betrag"] / {"monatlich": 1, "vierteljährlich": 3, "halbjährlich": 6, "jährlich": 12}.get(v["intervall"].lower(), 1)
            for v in vertraege if v["status"] == "Aktiv"
        ) * mon_faktor
        einnahmen = sum(l["betragMonat"] for l in leistungen if l["status"] == "Bewilligt") * mon_faktor
        ausgaben = round(re_sum + rp_sum + fix, 2)
        einnahmen = round(einnahmen, 2)
        return {
            "tage": days,
            "rechnungen": round(re_sum, 2),
            "raten": round(rp_sum, 2),
            "fixkosten": round(fix, 2),
            "ausgaben": ausgaben,
            "einnahmenLeistungen": einnahmen,
            "netto": round(einnahmen - ausgaben, 2),
            "prognoseSaldo": round(start_saldo + einnahmen - ausgaben, 2),
        }

    return {"startSaldo": start_saldo, "horizonte": [_window(30), _window(60), _window(90)]}


# ---------------------------------------------------------------------------
# PDF-Berichtszentrale & Audit-Protokoll & Nummernkreise
# ---------------------------------------------------------------------------
@app.get("/api/berichte/rechnungen.pdf")
def api_bericht_rechnungen_pdf(person_id: int = Query(0, alias="personId")):
    pmap, bmap = _person_map(), _beteiligte_map()
    rows = [_ser_rechnung(r, pmap, bmap) for r in _items("Rechnungen") if _match_person(r, person_id)]
    pdf = berichte.rechnungen_pdf(rows, pmap.get(person_id, ""))
    return Response(content=pdf, media_type="application/pdf", headers={"Content-Disposition": 'inline; filename="Rechnungseingangsbuch.pdf"'})


@app.get("/api/berichte/forderungen.pdf")
def api_bericht_forderungen_pdf(person_id: int = Query(0, alias="personId")):
    pmap = _person_map()
    rows = [_ser_zahlung(r, pmap) for r in _items("Zahlungen_Forderungen") if _match_person(r, person_id)]
    pdf = berichte.forderungen_pdf(rows, pmap.get(person_id, ""))
    return Response(content=pdf, media_type="application/pdf", headers={"Content-Disposition": 'inline; filename="Forderungen_Uebersicht.pdf"'})


@app.get("/api/audit")
def api_audit_list(modul: str = Query("")):
    rows = []
    for r in _items("Protokoll_Audit"):
        if modul and str(r.get("Modul") or "") != modul:
            continue
        rows.append({
            "id": r["_id"],
            "zeitpunkt": str(r.get("Zeitpunkt") or r.get("_created") or ""),
            "modul": str(r.get("Modul") or ""),
            "aktion": str(r.get("Aktion") or ""),
            "objektTyp": str(r.get("ObjektTyp") or ""),
            "objektNr": str(r.get("ObjektNr") or ""),
            "benutzer": str(r.get("Benutzer") or ""),
            "details": str(r.get("Details") or ""),
        })
    rows.sort(key=lambda x: x["zeitpunkt"], reverse=True)
    return rows[:300]


@app.get("/api/berichte/audit.pdf")
def api_bericht_audit_pdf():
    rows = api_audit_list("")
    pdf = berichte.audit_pdf(rows, "")
    return Response(content=pdf, media_type="application/pdf", headers={"Content-Disposition": 'inline; filename="Audit_Protokoll.pdf"'})


@app.get("/api/nummernkreise")
def api_nummernkreise_list():
    return [
        {
            "id": r["_id"],
            "name": str(r.get("Title") or ""),
            "praefix": str(r.get("Praefix") or ""),
            "jahr": int(r.get("Jahr") or 0),
            "aktuell": int(r.get("AktuelleNummer") or 0),
            "stellen": int(r.get("Stellen") or 4),
        }
        for r in _items("Nummernkreise")
    ]


# ---------------------------------------------------------------------------
# Frontend SPA Static Hosting
# ---------------------------------------------------------------------------
if (STATIC_DIR / "assets").exists():
    app.mount("/assets", StaticFiles(directory=str(STATIC_DIR / "assets")), name="assets")


@app.get("/{full_path:path}")
def spa_catch_all(full_path: str):
    if full_path.startswith("api/"):
        raise HTTPException(status_code=404, detail="API-Endpunkt nicht gefunden.")
    index = STATIC_DIR / "index.html"
    if index.exists():
        return FileResponse(str(index))
    return HTMLResponse("<h1>InvoiceDesk &amp; Leistungsakten</h1><p>Frontend-Build (frontend/dist) noch nicht vorhanden.</p>")

"""Kostenfreie M365 Business Premium & Azure Free Tier Integrationen:
- Microsoft Entra ID (Azure Container Apps Easy Auth Header-Parsing + RBAC)
- Exchange Online / Outlook (Postfach-Import & Fristenkalender-Sync)
- Microsoft To Do (Aufgaben- & Fristen-Sync)
- Microsoft Teams (Incoming Webhook / Adaptive Card Benachrichtigung)
- Azure AI Document Intelligence F0 (500 Seiten/Monat dauerhaft kostenlos; automatischer Fallback)
"""
from __future__ import annotations

import base64
import json
import logging
import os
import re
from datetime import date, datetime, timedelta
from typing import Any
from urllib.parse import quote

import requests

from .domain import safe_filename

log = logging.getLogger("portal.m365")


# ---------------------------------------------------------------------------
# Microsoft Entra ID Easy Auth (Azure Container Apps built-in auth, 0 €)
# ---------------------------------------------------------------------------
def parse_easy_auth_user(headers: dict[str, str]) -> dict[str, Any]:
    """Liest den authentifizierten Benutzer aus Azure-Container-Apps Easy-Auth-Headern."""
    low = {k.lower(): v for k, v in headers.items()}
    raw_b64 = low.get("x-ms-client-principal")
    auth_mode = os.environ.get("AUTH_MODE", "easyauth").strip().lower()

    if raw_b64:
        try:
            data = json.loads(base64.b64decode(raw_b64).decode("utf-8"))
            claims = {c.get("typ", ""): c.get("val", "") for c in data.get("claims", [])}
            name = (
                claims.get("name")
                or claims.get("http://schemas.xmlsoap.org/ws/2005/05/identity/claims/name")
                or low.get("x-ms-client-principal-name")
                or "M365-Benutzer"
            )
            email = (
                claims.get("preferred_username")
                or claims.get("http://schemas.xmlsoap.org/ws/2005/05/identity/claims/emailaddress")
                or low.get("x-ms-client-principal-name")
                or ""
            )
            roles = [c.get("val", "") for c in data.get("claims", []) if c.get("typ", "").endswith("/role") or c.get("typ") == "roles"]
            return {
                "authenticated": True,
                "mode": "entra-easyauth",
                "name": name,
                "email": email,
                "roles": roles or ["Admin"],
            }
        except Exception as exc:  # noqa: BLE001
            log.warning("Easy-Auth-Header konnte nicht geparst werden: %s", exc)

    if auth_mode in ("basic", "password"):
        auth_header = low.get("authorization", "")
        if auth_header.lower().startswith("basic "):
            try:
                decoded = base64.b64decode(auth_header[6:].strip()).decode("utf-8")
                user, sep, _ = decoded.partition(":")
                if sep and user:
                    return {"authenticated": True, "mode": "basic", "name": user, "email": "", "roles": ["Admin"]}
            except Exception:  # noqa: BLE001
                pass
        return {"authenticated": False, "mode": "basic", "name": "", "email": "", "roles": []}

    if auth_mode == "off":
        return {"authenticated": True, "mode": "dev-off", "name": "Lokal (AUTH_MODE=off)", "email": "", "roles": ["Admin"]}
    return {"authenticated": False, "mode": auth_mode, "name": "", "email": "", "roles": []}


def integration_status() -> dict[str, Any]:
    """Zeigt den Aktivierungsstand aller kostenfreien M365- & Azure-Dienste."""
    mailbox = os.environ.get("M365_MAILBOX", "").strip()
    teams_hook = os.environ.get("TEAMS_WEBHOOK_URL", "").strip()
    docintel_ep = os.environ.get("AZURE_DOCINTEL_ENDPOINT", "").strip()
    docintel_key = os.environ.get("AZURE_DOCINTEL_KEY", "").strip()
    appinsights = os.environ.get("APPLICATIONINSIGHTS_CONNECTION_STRING", "").strip()
    return {
        "entraEasyAuth": os.environ.get("AUTH_MODE", "easyauth").strip().lower() == "easyauth",
        "sharepoint": bool(os.environ.get("GRAPH_TENANT_ID") and os.environ.get("GRAPH_CLIENT_ID")),
        "outlookMailbox": bool(mailbox),
        "outlookMailboxLabel": mailbox or "nicht konfiguriert (M365_MAILBOX)",
        "outlookCalendar": bool(mailbox),
        "microsoftTodo": bool(mailbox),
        "teamsWebhook": bool(teams_hook),
        "azureDocIntelF0": bool(docintel_ep and docintel_key),
        "azureMonitor": bool(appinsights),
        "purviewRetention": True,
    }


# ---------------------------------------------------------------------------
# Azure AI Document Intelligence F0 (500 Seiten/Monat dauerhaft gratis)
# ---------------------------------------------------------------------------
def azure_docintel_analyze(data: bytes, content_type: str = "application/pdf") -> dict[str, Any] | None:
    """Analysiert Rechnungen/Quittungen/Scans per Azure AI Document Intelligence F0 (prebuilt-invoice).
    Gibt None zurück, falls Endpoint/Key nicht gesetzt sind (nahtloser Fallback auf lokalen Parser).
    """
    ep = os.environ.get("AZURE_DOCINTEL_ENDPOINT", "").rstrip("/")
    key = os.environ.get("AZURE_DOCINTEL_KEY", "").strip()
    if not ep or not key:
        return None
    try:
        url = f"{ep}/documentintelligence/documentModels/prebuilt-invoice:analyze?api-version=2024-11-30"
        r = requests.post(
            url,
            data=data,
            headers={"Ocp-Apim-Subscription-Key": key, "Content-Type": content_type},
            timeout=30,
        )
        if r.status_code not in (200, 202):
            log.warning("Azure DocIntel HTTP %s: %s", r.status_code, r.text[:250])
            return None
        op_url = r.headers.get("Operation-Location")
        if not op_url:
            return None
        import time
        for _ in range(15):
            time.sleep(1.5)
            pr = requests.get(op_url, headers={"Ocp-Apim-Subscription-Key": key}, timeout=20)
            body = pr.json()
            st = body.get("status")
            if st == "succeeded":
                ar = body.get("analyzeResult") or {}
                docs = ar.get("documents") or []
                fields = (docs[0].get("fields") or {}) if docs else {}
                def _val(k: str) -> Any:
                    f = fields.get(k) or {}
                    if "valueCurrency" in f:
                        return f["valueCurrency"].get("amount")
                    return f.get("valueString") or f.get("valueDate") or f.get("valueNumber") or f.get("content")
                return {
                    "engine": "azure-docintel-f0",
                    "text": str(ar.get("content") or "")[:40000],
                    "vendor": str(_val("VendorName") or ""),
                    "invoiceId": str(_val("InvoiceId") or ""),
                    "invoiceDate": str(_val("InvoiceDate") or "")[:10],
                    "dueDate": str(_val("DueDate") or "")[:10],
                    "total": _val("InvoiceTotal"),
                    "iban": re.sub(r"\s+", "", str(_val("PaymentDetails") or "")),
                }
            if st == "failed":
                return None
    except Exception as exc:  # noqa: BLE001
        log.warning("Azure DocIntel fehlgeschlagen (lokaler Fallback aktiv): %s", exc)
    return None


# ---------------------------------------------------------------------------
# Exchange Online / Outlook: Postfach-Import -> Ablage/Posteingang
# ---------------------------------------------------------------------------
def import_outlook_attachments(site, mailbox: str, top: int = 15) -> dict[str, Any]:
    """Liest ungelesene E-Mails mit Anhängen aus dem konfigurierten M365-Postfach
    und legt die Anhänge OHNE Dateinamen-Änderung in Ablage/Posteingang ab.
    """
    mb = quote(mailbox.strip())
    msgs = site.g.get(
        f"/users/{mb}/mailFolders/inbox/messages",
        params={
            "$filter": "isRead eq false and hasAttachments eq true",
            "$top": str(max(1, min(50, top))),
            "$select": "id,subject,from,receivedDateTime",
        },
    ).get("value", [])
    saved: list[str] = []
    for msg in msgs:
        mid = msg["id"]
        atts = site.g.get(f"/users/{mb}/messages/{mid}/attachments").get("value", [])
        for att in atts:
            if att.get("@odata.type") != "#microsoft.graph.fileAttachment":
                continue
            name = safe_filename(att.get("name") or "Anhang.pdf")
            raw_b64 = att.get("contentBytes") or ""
            if not raw_b64:
                continue
            data = base64.b64decode(raw_b64)
            site.upload("Posteingang", name, data)
            saved.append(name)
        try:
            site.g.patch(f"/users/{mb}/messages/{mid}", json={"isRead": True})
        except Exception:  # noqa: BLE001
            pass
    return {"checkedMessages": len(msgs), "importedFiles": len(saved), "files": saved}


# ---------------------------------------------------------------------------
# Exchange Online / Outlook: Fristenkalender-Sync
# ---------------------------------------------------------------------------
def sync_outlook_calendar(site, mailbox: str, fristen: list[dict[str, Any]]) -> dict[str, Any]:
    """Synchronisiert offene Fristen in einen dedizierten Outlook-Kalender (ID-Frist / LA-Bescheid)."""
    mb = quote(mailbox.strip())
    cal_name = os.environ.get("M365_CALENDAR_NAME", "InvoiceDesk & Leistungsakten Fristen")
    cals = site.g.get(f"/users/{mb}/calendars", params={"$select": "id,name"}).get("value", [])
    cal = next((c for c in cals if c.get("name") == cal_name), None)
    if not cal:
        cal = site.g.post(f"/users/{mb}/calendars", json={"name": cal_name})
    cal_id = cal["id"]
    existing = site.g.get(
        f"/users/{mb}/calendars/{cal_id}/events",
        params={"$top": "200", "$select": "subject,start"},
    ).get("value", [])
    existing_keys = {(e.get("subject", ""), str((e.get("start") or {}).get("dateTime", ""))[:10]) for e in existing}

    created = 0
    for f in fristen:
        if f.get("status") != "Offen" or not f.get("faelligAm"):
            continue
        subj = f"[{f.get('modul', 'Frist')}] {f.get('titel', 'Frist')}"[:200]
        d_iso = str(f["faelligAm"])[:10]
        if (subj, d_iso) in existing_keys:
            continue
        try:
            end_iso = (date.fromisoformat(d_iso) + timedelta(days=1)).isoformat()
        except ValueError:
            continue
        cat = "LA-Bescheid" if "Leistung" in str(f.get("modul", "")) else ("ID-Steuer" if "Steuer" in str(f.get("modul", "")) else "ID-Frist")
        site.g.post(
            f"/users/{mb}/calendars/{cal_id}/events",
            json={
                "subject": subj,
                "start": {"dateTime": f"{d_iso}T00:00:00", "timeZone": "Europe/Berlin"},
                "end": {"dateTime": f"{end_iso}T00:00:00", "timeZone": "Europe/Berlin"},
                "isAllDay": True,
                "isReminderOn": True,
                "reminderMinutesBeforeStart": 1440 * 3,
                "categories": [cat],
                "body": {"contentType": "text", "content": f"Priorität: {f.get('prioritaet', 'Normal')}\nBezug: {f.get('bezugNr', '-')}\n{f.get('notizen', '')}"},
            },
        )
        created += 1
    return {"calendar": cal_name, "createdEvents": created}


# ---------------------------------------------------------------------------
# Microsoft To Do: Aufgaben- & Fristen-Sync
# ---------------------------------------------------------------------------
def sync_microsoft_todo(site, mailbox: str, fristen: list[dict[str, Any]]) -> dict[str, Any]:
    """Synchronisiert offene Fristen in eine Microsoft-To-Do-Liste (in M365 Business Premium enthalten)."""
    mb = quote(mailbox.strip())
    list_name = os.environ.get("M365_TODO_LIST_NAME", "InvoiceDesk & Leistungsakten")
    lists = site.g.get(f"/users/{mb}/todo/lists").get("value", [])
    lst = next((x for x in lists if x.get("displayName") == list_name), None)
    if not lst:
        lst = site.g.post(f"/users/{mb}/todo/lists", json={"displayName": list_name})
    lid = lst["id"]
    existing = {t.get("title", "") for t in site.g.get(f"/users/{mb}/todo/lists/{lid}/tasks", params={"$top": "200"}).get("value", [])}
    created = 0
    for f in fristen:
        if f.get("status") != "Offen":
            continue
        title = f"[{f.get('modul', 'Frist')}] {f.get('titel', '')}"[:240]
        if title in existing:
            continue
        payload: dict[str, Any] = {
            "title": title,
            "importance": "high" if f.get("prioritaet") in ("Hoch", "Kritisch") else "normal",
        }
        if f.get("faelligAm"):
            payload["dueDateTime"] = {"dateTime": f"{str(f['faelligAm'])[:10]}T09:00:00", "timeZone": "Europe/Berlin"}
        site.g.post(f"/users/{mb}/todo/lists/{lid}/tasks", json=payload)
        created += 1
    return {"todoList": list_name, "createdTasks": created}


# ---------------------------------------------------------------------------
# Microsoft Teams: Adaptive-Card-Webhook
# ---------------------------------------------------------------------------
def send_teams_alert(title: str, facts: list[tuple[str, str]], summary: str = "") -> bool:
    """Sendet eine kompakte Statuskarte an einen Microsoft-Teams-Kanal-Webhook."""
    hook = os.environ.get("TEAMS_WEBHOOK_URL", "").strip()
    if not hook:
        return False
    card = {
        "type": "message",
        "attachments": [{
            "contentType": "application/vnd.microsoft.card.adaptive",
            "content": {
                "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
                "type": "AdaptiveCard",
                "version": "1.4",
                "body": [
                    {"type": "TextBlock", "size": "Medium", "weight": "Bolder", "text": title},
                    {"type": "TextBlock", "text": summary or f"Stand: {datetime.now().strftime('%d.%m.%Y %H:%M')}", "isSubtle": True, "wrap": True},
                    {"type": "FactSet", "facts": [{"title": k, "value": v} for k, v in facts]},
                ],
            },
        }],
    }
    try:
        r = requests.post(hook, json=card, timeout=15)
        return r.status_code < 300
    except Exception as exc:  # noqa: BLE001
        log.warning("Teams-Webhook fehlgeschlagen: %s", exc)
        return False

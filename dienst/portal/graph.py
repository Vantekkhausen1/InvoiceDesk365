"""Schlanker Microsoft-Graph-Client (App-only, Client-Credentials)."""
from __future__ import annotations

import logging
import time
from urllib.parse import quote

import msal
import requests

GRAPH = "https://graph.microsoft.com/v1.0"
log = logging.getLogger("portal.graph")


class GraphError(RuntimeError):
    def __init__(self, status: int, body: str, url: str):
        super().__init__(f"Graph {status} bei {url}: {body[:500]}")
        self.status = status


class Graph:
    def __init__(self, tenant_id: str, client_id: str, client_secret: str):
        self._app = msal.ConfidentialClientApplication(
            client_id, authority=f"https://login.microsoftonline.com/{tenant_id}", client_credential=client_secret)
        self._s = requests.Session()

    def _token(self) -> str:
        r = self._app.acquire_token_for_client(scopes=["https://graph.microsoft.com/.default"])
        if "access_token" not in r:
            raise RuntimeError(f"Token-Fehler: {r.get('error')}: {r.get('error_description')}")
        return r["access_token"]

    def request(self, method: str, url: str, *, json=None, data=None, headers=None, params=None,
                raw: bool = False, ok404: bool = False):
        full = url if url.startswith("http") else GRAPH + url
        for attempt in range(5):
            h = {"Authorization": f"Bearer {self._token()}"}
            if headers:
                h.update(headers)
            r = self._s.request(method, full, json=json, data=data, headers=h, params=params, timeout=120)
            if r.status_code in (429, 503, 504):
                wait = int(r.headers.get("Retry-After", 2 ** attempt * 2))
                log.warning("Graph drosselt (%s) – warte %ss", r.status_code, wait)
                time.sleep(min(wait, 30))
                continue
            if r.status_code == 404 and ok404:
                return None
            if r.status_code >= 400:
                raise GraphError(r.status_code, r.text, full)
            if raw:
                return r
            return r.json() if r.content and "json" in r.headers.get("Content-Type", "") else {}
        raise GraphError(429, "Zu viele Wiederholungen", full)

    def get(self, url, **kw):
        return self.request("GET", url, **kw)

    def post(self, url, json=None, **kw):
        return self.request("POST", url, json=json, **kw)

    def patch(self, url, json=None, **kw):
        return self.request("PATCH", url, json=json, **kw)

    def get_all(self, url, params=None):
        out, nxt = [], url
        while nxt:
            res = self.get(nxt, params=params if nxt == url else None)
            out.extend(res.get("value", []))
            nxt = res.get("@odata.nextLink")
        return out


def gdate(d) -> str | None:
    """Datum für SharePoint-Datumsfelder (Mittag UTC -> kein Tagesversatz)."""
    return f"{d.isoformat()}T12:00:00Z" if d else None


class Site:
    """Zugriff auf Listen und Bibliothek der Portal-Website."""

    LISTS = (
        "Personen_Haushalte", "Beteiligte_Kontakte", "Nummernkreise",
        "Rechnungen", "Ratenplaene", "Kontoumsaetze", "SEPA_Zahlungslaeufe",
        "Vertragsakten", "Leistungsakten", "Bescheide", "Rechtsbehelfe",
        "Fristen_Aufgaben", "Zahlungen_Forderungen", "Schriftverkehr_Journal",
        "Steuerakten", "Protokoll_Audit", "Ablage",
    )
    OPTIONAL_LISTS = (
        "System",
        "Lohnabrechnungen", "Abwesenheiten", "Kredite",
        "Versicherungen_Schaeden", "Gesundheit", "Zaehler",
        "Nebenkostenabrechnungen", "Inventar", "Budgets_Kostenstellen",
        "BG_Mitglieder", "Checkliste_Mitwirkung", "Anhoerungen_Sanktionen",
        "Steuer_Vorgaenge",
    )
    # Microsoft Graph v1.0 liefert für SharePoint-URL-Spalten (Type="URL") teils kein hyperlinkOrPicture-Facet
    # und wirft beim POST mit String-Wert HTTP 500 generalException.
    KNOWN_URL_COLS: dict[str, set[str]] = {
        "Vertragsakten": {"AkteOrdnerUrl"},
        "Leistungsakten": {"AkteOrdnerUrl"},
        "Steuerakten": {"AkteOrdnerUrl"},
        "Schriftverkehr_Journal": {"DateiLink", "VersandnachweisLink"},
        "Rechnungen": {"BelegLink"},
    }

    def __init__(self, g: Graph, host: str, path: str):
        self.g = g
        site = g.get(f"/sites/{host}:{path}")
        self.id = site["id"]
        self.web_url = site["webUrl"]
        self.list_ids: dict[str, str] = {}
        all_lists = g.get_all(f"/sites/{self.id}/lists", params={"$select": "id,name,displayName"})
        all_known = set(self.LISTS) | set(self.OPTIONAL_LISTS)
        for lst in all_lists:
            if lst["name"] in all_known:
                self.list_ids[lst["name"]] = lst["id"]
            elif lst.get("displayName") in all_known:
                self.list_ids[lst["displayName"]] = lst["id"]
        self.drive_id = g.get(f"/sites/{self.id}/lists/{self.list_ids['Ablage']}/drive")["id"] if "Ablage" in self.list_ids else ""
        self._folder_cache: dict[str, str] = {}
        sys_list = next((x for x in all_lists if x["name"] == "System" or x.get("displayName") == "System"), None)
        self.system_drive_id = g.get(f"/sites/{self.id}/lists/{sys_list['id']}/drive")["id"] if sys_list else None

    def has_list(self, name: str) -> bool:
        return name in self.list_ids

    def read_system_file(self, name: str) -> bytes | None:
        """Liest eine Datei aus der Bibliothek 'Systemdateien' (z. B. rules.yaml)."""
        if not self.system_drive_id:
            return None
        r = self.g.request("GET", f"/drives/{self.system_drive_id}/root:/{quote(name)}:/content", raw=True, ok404=True)
        return r.content if r is not None else None

    # ------------------------------------------------------------ Listen
    def items(self, name: str, expand_drive: bool = False) -> list[dict]:
        if name not in self.list_ids:
            if name in self.OPTIONAL_LISTS:
                return []
            raise KeyError(f"Unbekannte Liste: {name}")
        exp = "fields,driveItem" if expand_drive else "fields"
        res = self.g.get_all(f"/sites/{self.id}/lists/{self.list_ids[name]}/items",
                             params={"$expand": exp, "$top": "500"})
        out = []
        for it in res:
            f = dict(it.get("fields", {}))
            f["_id"] = int(it["id"])
            f["_created"] = it.get("createdDateTime")
            f["_webUrl"] = it.get("webUrl")
            if expand_drive:
                f["_drive"] = it.get("driveItem") or {}
            out.append(f)
        return out

    def columns(self, name: str) -> set[str]:
        """Interne Spaltennamen einer Liste (zwischengespeichert)."""
        if not hasattr(self, "_cols"):
            self._cols: dict[str, set[str]] = {}
            self._url_cols: dict[str, set[str]] = {}
            self._choices: dict[str, dict[str, tuple[set[str], bool]]] = {}
        if name not in self._cols:
            res = self.g.get_all(f"/sites/{self.id}/lists/{self.list_ids[name]}/columns",
                                 params={"$select": "name,hyperlinkOrPicture,choice"})
            self._cols[name] = {c["name"] for c in res}
            detected_urls = {c["name"] for c in res if c.get("hyperlinkOrPicture") is not None}
            known_urls = self.KNOWN_URL_COLS.get(name, set()) & self._cols[name]
            self._url_cols[name] = detected_urls | known_urls
            ch: dict[str, tuple[set[str], bool]] = {}
            for c in res:
                spec = c.get("choice")
                if isinstance(spec, dict) and spec.get("choices") is not None:
                    ch[c["name"]] = (set(spec.get("choices") or []), bool(spec.get("allowTextEntry")))
            self._choices[name] = ch
        return self._cols[name]

    def choice_allowed(self, name: str, col: str, value: str) -> bool:
        """Prüft, ob ein Auswahlwert in einer SharePoint-Choice-Spalte erlaubt ist."""
        self.columns(name)
        info = getattr(self, "_choices", {}).get(name, {}).get(col)
        if not info:
            return True
        allowed, allow_text = info
        return allow_text or (value in allowed)

    def choice_values(self, name: str, col: str) -> set[str] | None:
        """Gibt die erlaubten Auswahlwerte einer festen Choice-Spalte zurück (oder None)."""
        self.columns(name)
        info = getattr(self, "_choices", {}).get(name, {}).get(col)
        if not info:
            return None
        allowed, allow_text = info
        return None if allow_text else allowed

    def _url_keys(self, name: str) -> set[str]:
        return getattr(self, "_url_cols", {}).get(name, set()) | (self.KNOWN_URL_COLS.get(name, set()))

    def _known(self, name: str, fields: dict) -> dict:
        """Felder ohne passende Spalte weglassen; Lookups, URL- & Choice-Spalten absichern."""
        cols = self.columns(name)
        url_cols = self._url_keys(name)
        choices_map = getattr(self, "_choices", {}).get(name, {})
        out = {}
        for k, v in fields.items():
            out_key = k
            base = k[:-8] if k.endswith("LookupId") else k
            # Manche Listen heißen intern "<Name>Lookup" -> Graph erwartet "<Name>LookupLookupId"
            if base not in cols and k.endswith("LookupId") and f"{base}Lookup" in cols:
                base = f"{base}Lookup"
                out_key = f"{base}LookupId"
            if base in cols or k.startswith("@"):
                if base in url_cols and isinstance(v, str) and v.strip():
                    out[out_key] = {"Url": v.strip(), "Description": "Öffnen"}
                elif base in choices_map and isinstance(v, str) and v:
                    allowed, allow_text = choices_map[base]
                    if not allow_text and v not in allowed:
                        log.warning("Auswahlwert %r für %s.%s nicht in SharePoint-Choices – Wert übersprungen", v, name, base)
                        continue
                    out[out_key] = v
                else:
                    out[out_key] = v
            else:
                log.info("Spalte %s.%s fehlt – Wert übersprungen", name, base)
        return out

    def create(self, name: str, fields: dict) -> int:
        if name not in self.list_ids and name in self.OPTIONAL_LISTS:
            log.warning("Optionale Liste %s fehlt auf der Website – Eintrag übersprungen", name)
            return 0
        fields = self._known(name, {k: v for k, v in fields.items() if v is not None})
        url_cols = self._url_keys(name)
        try:
            res = self.g.post(f"/sites/{self.id}/lists/{self.list_ids[name]}/items", json={"fields": fields})
        except GraphError as exc:
            has_url = any(k in url_cols for k in fields)
            if has_url and exc.status in (400, 500):
                clean = {k: v for k, v in fields.items() if k not in url_cols}
                log.warning("Graph %s mit URL-Spalte in %s – wiederhole ohne URL-Spalte (%s)",
                            exc.status, name, sorted(k for k in fields if k in url_cols))
                res = self.g.post(f"/sites/{self.id}/lists/{self.list_ids[name]}/items", json={"fields": clean})
            else:
                raise
        return int(res["id"])

    def update(self, name: str, item_id: int, fields: dict) -> None:
        if name not in self.list_ids and name in self.OPTIONAL_LISTS:
            log.warning("Optionale Liste %s fehlt auf der Website – Aktualisierung übersprungen", name)
            return
        fields = self._known(name, fields) if fields else fields
        if not fields:
            return
        url_cols = self._url_keys(name)
        try:
            self.g.patch(f"/sites/{self.id}/lists/{self.list_ids[name]}/items/{item_id}/fields", json=fields)
        except GraphError as exc:
            has_url = any(k in url_cols for k in fields)
            if has_url and exc.status in (400, 500):
                clean = {k: v for k, v in fields.items() if k not in url_cols}
                log.warning("Graph %s mit URL-Spalte beim Update von %s#%s – wiederhole ohne URL-Spalte",
                            exc.status, name, item_id)
                if clean:
                    self.g.patch(f"/sites/{self.id}/lists/{self.list_ids[name]}/items/{item_id}/fields", json=clean)
            else:
                raise

    def delete(self, name: str, item_id: int) -> None:
        if name not in self.list_ids and name in self.OPTIONAL_LISTS:
            log.warning("Optionale Liste %s fehlt auf der Website – Löschung übersprungen", name)
            return
        self.g.request("DELETE", f"/sites/{self.id}/lists/{self.list_ids[name]}/items/{item_id}", ok404=True)

    def set_folder_fields(self, folder_path: str, fields: dict) -> int | None:
        """Setzt optionale Metadaten (z. B. Vertragsakte-Spalten) auf einen Ordner in Ablage."""
        fid = self.ensure_folder(folder_path)
        item_id = self.list_item_id(fid)
        clean = {k: v for k, v in fields.items() if v is not None}
        if clean:
            self.update("Ablage", item_id, clean)
        return item_id

    # ------------------------------------------------------------ Dateien
    def download(self, drive_item_id: str) -> bytes:
        return self.g.request("GET", f"/drives/{self.drive_id}/items/{drive_item_id}/content", raw=True).content

    def ensure_folder(self, path: str) -> str:
        """Legt einen Ordnerpfad (relativ zur Bibliothek) an und liefert die Item-ID."""
        path = path.strip("/")
        if path in self._folder_cache:
            return self._folder_cache[path]
        parent_id = self.g.get(f"/drives/{self.drive_id}/root", params={"$select": "id"})["id"]
        cur = ""
        for seg in path.split("/"):
            cur = f"{cur}/{seg}" if cur else seg
            if cur in self._folder_cache:
                parent_id = self._folder_cache[cur]
                continue
            item = self.g.get(f"/drives/{self.drive_id}/root:/{quote(cur)}", ok404=True, params={"$select": "id"})
            if item is None:
                item = self.g.post(f"/drives/{self.drive_id}/items/{parent_id}/children",
                                   json={"name": seg, "folder": {}, "@microsoft.graph.conflictBehavior": "replace"})
            parent_id = item["id"]
            self._folder_cache[cur] = parent_id
        return parent_id

    def folder_url(self, path: str) -> str:
        fid = self.ensure_folder(path)
        return self.g.get(f"/drives/{self.drive_id}/items/{fid}", params={"$select": "webUrl"})["webUrl"]

    def move(self, drive_item_id: str, folder_path: str, new_name: str) -> dict:
        target = self.ensure_folder(folder_path)
        body = {"name": new_name, "parentReference": {"id": target}}
        try:
            return self.g.patch(f"/drives/{self.drive_id}/items/{drive_item_id}", json=body)
        except GraphError as e:
            if e.status != 409:
                raise
            stem, dot, ext = new_name.rpartition(".")
            body["name"] = f"{stem}_{int(time.time()) % 100000}.{ext}" if dot else f"{new_name}_{int(time.time())}"
            return self.g.patch(f"/drives/{self.drive_id}/items/{drive_item_id}", json=body)

    def upload(self, folder_path: str, name: str, data: bytes) -> dict:
        self.ensure_folder(folder_path)
        p = quote(f"{folder_path.strip('/')}/{name}")
        if len(data) <= 4 * 1024 * 1024:
            return self.g.request("PUT", f"/drives/{self.drive_id}/root:/{p}:/content",
                                  data=data, headers={"Content-Type": "application/octet-stream"},
                                  params={"@microsoft.graph.conflictBehavior": "rename"})
        sess = self.g.post(f"/drives/{self.drive_id}/root:/{p}:/createUploadSession",
                           json={"item": {"@microsoft.graph.conflictBehavior": "rename"}})
        url, chunk, res = sess["uploadUrl"], 5 * 1024 * 1024, None
        for start in range(0, len(data), chunk):
            part = data[start:start + chunk]
            r = requests.put(url, data=part, timeout=300, headers={
                "Content-Length": str(len(part)),
                "Content-Range": f"bytes {start}-{start + len(part) - 1}/{len(data)}"})
            r.raise_for_status()
            res = r.json() if r.content else res
        return res

    def list_item_id(self, drive_item_id: str) -> int:
        return int(self.g.get(f"/drives/{self.drive_id}/items/{drive_item_id}/listItem", params={"$select": "id"})["id"])

    def delete_drive_item(self, drive_item_id: str) -> None:
        self.g.request("DELETE", f"/drives/{self.drive_id}/items/{drive_item_id}", ok404=True)

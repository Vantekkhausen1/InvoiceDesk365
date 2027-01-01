"""Minimale In-Memory-Simulation für SharePoint Site (inkl. Ablage/Drive für eAkten-Tests)."""
from __future__ import annotations

from typing import Any


class FakeGraphError(RuntimeError):
    def __init__(self, status: int, body: str = "err", url: str = "/mock"):
        super().__init__(f"Graph {status} bei {url}: {body}")
        self.status = status


class FakeSite:
    def __init__(self, fail_url_once: bool = False):
        self.lists: dict[str, list[dict[str, Any]]] = {}
        self.uploads: list[tuple[str, str, bytes]] = []
        self._drive_bytes: dict[str, bytes] = {}
        self.fail_url_once = fail_url_once
        self.web_url = "https://familiefreiheit.sharepoint.com/sites/invoicedesk-portal"
        self.list_ids: dict[str, str] = {}

    def items(self, name: str, expand_drive: bool = False) -> list[dict[str, Any]]:
        return list(self.lists.get(name, []))

    def create(self, name: str, fields: dict[str, Any]) -> int:
        rows = self.lists.setdefault(name, [])
        nid = (max((r["_id"] for r in rows), default=0) + 1)
        row = dict(fields)
        row["_id"] = nid
        self.list_ids.setdefault(name, name)
        rows.append(row)
        return nid

    def update(self, name: str, item_id: int, fields: dict[str, Any]) -> None:
        for r in self.lists.get(name, []):
            if r["_id"] == item_id:
                r.update(fields)
                return

    def delete(self, name: str, item_id: int) -> None:
        rows = self.lists.get(name, [])
        self.lists[name] = [r for r in rows if r["_id"] != item_id]

    def choice_values(self, name: str, col: str) -> set[str] | None:
        return None

    def ensure_folder(self, path: str) -> str:
        return f"folder:{path.strip('/')}"

    def folder_url(self, path: str) -> str:
        return f"{self.web_url}/Freigegebene%20Dokumente/{path.strip('/')}"

    def upload(self, folder_path: str, name: str, data: bytes) -> dict[str, Any]:
        self.uploads.append((folder_path, name, data))
        drv_id = f"drv-{len(self.uploads)}"
        self._drive_bytes[drv_id] = data
        clean_folder = folder_path.strip("/")
        web_url = f"{self.web_url}/Freigegebene%20Dokumente/{clean_folder}/{name}"
        li_id = self.create("Ablage", {
            "Title": name,
            "FileLeafRef": name,
            "_created": "2026-12-31T12:00:00Z",
            "_drive": {
                "id": drv_id,
                "name": name,
                "size": len(data),
                "webUrl": web_url,
                "createdDateTime": "2026-12-31T12:00:00Z",
                "lastModifiedDateTime": "2026-12-31T12:00:00Z",
                "parentReference": {"path": f"/drives/b!demo/root:/{clean_folder}"},
            },
        })
        return {"id": drv_id, "name": name, "webUrl": web_url, "_listItemId": li_id}

    def list_item_id(self, drive_item_id: str) -> int:
        for r in self.lists.get("Ablage", []):
            if (r.get("_drive") or {}).get("id") == drive_item_id:
                return r["_id"]
        return 0

    def download(self, drive_item_id: str) -> bytes:
        return self._drive_bytes.get(drive_item_id, b"%PDF-1.4 Demo")

    def delete_drive_item(self, drive_item_id: str) -> None:
        rows = self.lists.get("Ablage", [])
        self.lists["Ablage"] = [r for r in rows if (r.get("_drive") or {}).get("id") != drive_item_id]

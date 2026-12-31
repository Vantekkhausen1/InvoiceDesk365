"""Minimale In-Memory-Simulation für SharePoint Site (für Offline-Tests)."""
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
        self.fail_url_once = fail_url_once
        self.web_url = "https://familiefreiheit.sharepoint.com/sites/invoicedesk-portal"

    def items(self, name: str, expand_drive: bool = False) -> list[dict[str, Any]]:
        return list(self.lists.get(name, []))

    def create(self, name: str, fields: dict[str, Any]) -> int:
        rows = self.lists.setdefault(name, [])
        nid = len(rows) + 1
        row = dict(fields)
        row["_id"] = nid
        rows.append(row)
        return nid

    def update(self, name: str, item_id: int, fields: dict[str, Any]) -> None:
        for r in self.lists.get(name, []):
            if r["_id"] == item_id:
                r.update(fields)
                return

    def upload(self, folder_path: str, name: str, data: bytes) -> dict[str, Any]:
        self.uploads.append((folder_path, name, data))
        return {
            "id": f"drv-{len(self.uploads)}",
            "name": name,
            "webUrl": f"{self.web_url}/Freigegebene%20Dokumente/{folder_path}/{name}",
        }

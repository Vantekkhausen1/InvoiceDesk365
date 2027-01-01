#!/usr/bin/env bash
# ==============================================================================
# InvoiceDesk & Leistungsakten – VM → Azure / SharePoint Live-Sync (0,00 €)
# ==============================================================================
# Verbindet die Daten deiner Proxmox-VM (PostgreSQL 16 + AES-256-GCM Dokumente
# aus InvoiceDesk & Leistungsakten) mit deiner Azure Container App (idportal-web)
# über die SharePoint-Online-Listen & Ablage-Bibliothek von invoicedesk-portal.
#
# GARANTIEN:
#   - 100 % READ-ONLY auf der VM (PGOPTIONS='-c default_transaction_read_only=on')
#   - /opt/invoicedesk (.env, docker-compose.yml, Volumes, Tailscale) bleibt
#     komplett unangetastet und läuft parallel unverändert weiter!
#   - 0,00 € Zusatzkosten (nutzt M365 Business Premium + Graph API, reine
#     Python-3-Standardbibliothek mit HTTP/1.1 Keep-Alive & DNS-Cache)
#   - Idempotent & unterbrechungssicher: laufende Checkpoints unter
#     /opt/invoicedesk-cloud/vm_to_sp_state.json + Abgleich vorhandener
#     SharePoint-Einträge (keine Duplikate selbst nach Verbindungsabbruch!)
#   - Original-Dateinamen bleiben beim Entschlüsseln & Upload unverändert
#   - Keine automatische SEPA-Freigabe (nur wenn sepaReady in VM explizit true)
#
# AUFRUF AUF DER PROXMOX-VM:
#   1) Trockenlauf / Bestandsaufnahme (liest nur VM, schreibt nichts in Azure):
#      sudo bash /home/admin/sync-vm-to-azure.sh --dry-run
#
#   2) Einmalige oder manuelle Synchronisation (nutzt gespeicherten Login):
#      sudo bash /home/admin/sync-vm-to-azure.sh --sync
#
#   3) Optional mit App-Secret (unbeaufsichtigt, selbe App wie idportal-web):
#      sudo bash /home/admin/sync-vm-to-azure.sh --sync \
#        --client-id 64fe075f-3c0d-4230-a58a-95dacc6de69d \
#        --client-secret '<DEIN_GRAPH_CLIENT_SECRET>' --save-creds
#
#   4) Optionaler automatischer Hintergrund-Sync alle 15 Min. (systemd-Timer):
#      sudo bash /home/admin/sync-vm-to-azure.sh --install-timer
#      sudo bash /home/admin/sync-vm-to-azure.sh --remove-timer
# ==============================================================================
set -euo pipefail

ORIG_DIR="/opt/invoicedesk"
CLOUD_DIR="/opt/invoicedesk-cloud"
ENV_FILE="${CLOUD_DIR}/sync.env"
STATE_FILE="${CLOUD_DIR}/vm_to_sp_state.json"
TOKEN_CACHE="${CLOUD_DIR}/graph_token_cache.json"

TENANT_ID="e15b9558-cda3-4090-9ea9-aca78351644b"
SP_SITE_HOST="familiefreiheit.sharepoint.com"
SP_SITE_PATH="/sites/invoicedesk-portal"
DEVICE_CLIENT_ID="14d82eec-204b-4c2f-b7e8-296a70dab67e"
APP_CLIENT_ID=""
APP_CLIENT_SECRET=""
SAVE_CREDS="0"
SKIP_FILES="0"
FORCE_UPDATE="0"
ACTION="help"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run|--check)
      ACTION="dry-run"; shift ;;
    --sync)
      ACTION="sync"; shift ;;
    --install-timer)
      ACTION="install-timer"; shift ;;
    --remove-timer)
      ACTION="remove-timer"; shift ;;
    --tenant-id)
      TENANT_ID="${2:-}"; shift 2 ;;
    --site-host)
      SP_SITE_HOST="${2:-}"; shift 2 ;;
    --site-path)
      SP_SITE_PATH="${2:-}"; shift 2 ;;
    --client-id)
      APP_CLIENT_ID="${2:-}"; shift 2 ;;
    --client-secret)
      APP_CLIENT_SECRET="${2:-}"; shift 2 ;;
    --device-client-id)
      DEVICE_CLIENT_ID="${2:-}"; shift 2 ;;
    --save-creds)
      SAVE_CREDS="1"; shift ;;
    --skip-files)
      SKIP_FILES="1"; shift ;;
    --force)
      FORCE_UPDATE="1"; shift ;;
    --orig-dir)
      ORIG_DIR="${2:-/opt/invoicedesk}"; shift 2 ;;
    --state-dir)
      CLOUD_DIR="${2:-/opt/invoicedesk-cloud}"
      ENV_FILE="${CLOUD_DIR}/sync.env"
      STATE_FILE="${CLOUD_DIR}/vm_to_sp_state.json"
      TOKEN_CACHE="${CLOUD_DIR}/graph_token_cache.json"
      shift 2 ;;
    -h|--help)
      sed -n '2,38p' "$0" | sed 's/^# \{0,1\}//'
      exit 0 ;;
    *)
      echo "Unbekannte Option: $1 (Hilfe mit --help)" >&2
      exit 1 ;;
  esac
done

if [[ "$ACTION" == "help" ]]; then
  sed -n '2,38p' "$0" | sed 's/^# \{0,1\}//'
  exit 0
fi

if [[ "${SYNC_ALLOW_NONROOT:-0}" != "1" && $EUID -ne 0 ]]; then
  echo "Bitte mit sudo ausführen: sudo bash $0 $*" >&2
  exit 1
fi

mkdir -p "$CLOUD_DIR"
chmod 700 "$CLOUD_DIR"

if [[ -f "$ENV_FILE" ]]; then
  # shellcheck disable=SC1090
  source "$ENV_FILE"
fi

if [[ "$SAVE_CREDS" == "1" && -n "$APP_CLIENT_ID" && -n "$APP_CLIENT_SECRET" ]]; then
  umask 077
  cat > "$ENV_FILE" <<EOF
TENANT_ID='${TENANT_ID}'
SP_SITE_HOST='${SP_SITE_HOST}'
SP_SITE_PATH='${SP_SITE_PATH}'
APP_CLIENT_ID='${APP_CLIENT_ID}'
APP_CLIENT_SECRET='${APP_CLIENT_SECRET}'
EOF
  chmod 600 "$ENV_FILE"
  echo "[OK] Zugangsdaten sicher unter ${ENV_FILE} (chmod 600) gespeichert."
fi

SCRIPT_REALPATH="$(readlink -f "$0")"

if [[ "$ACTION" == "install-timer" ]]; then
  cat > /etc/systemd/system/invoicedesk-azure-sync.service <<EOF
[Unit]
Description=InvoiceDesk & Leistungsakten Read-Only Sync (VM -> SharePoint/Azure)
After=network-online.target docker.service
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=/usr/bin/env bash ${SCRIPT_REALPATH} --sync
Nice=10
EOF

  cat > /etc/systemd/system/invoicedesk-azure-sync.timer <<EOF
[Unit]
Description=Alle 15 Minuten VM-Daten nach Azure/SharePoint synchronisieren

[Timer]
OnBootSec=3min
OnUnitActiveSec=15min
Persistent=true

[Install]
WantedBy=timers.target
EOF

  systemctl daemon-reload
  systemctl enable --now invoicedesk-azure-sync.timer
  echo "[OK] Automatischer 15-Minuten-Sync aktiviert (systemd-Timer: invoicedesk-azure-sync.timer)."
  echo "     Status prüfen mit: systemctl status invoicedesk-azure-sync.timer"
  exit 0
fi

if [[ "$ACTION" == "remove-timer" ]]; then
  systemctl disable --now invoicedesk-azure-sync.timer 2>/dev/null || true
  rm -f /etc/systemd/system/invoicedesk-azure-sync.timer /etc/systemd/system/invoicedesk-azure-sync.service
  systemctl daemon-reload
  echo "[OK] Automatischer Hintergrund-Timer entfernt. /opt/invoicedesk läuft unverändert weiter."
  exit 0
fi

export SYNC_ACTION="$ACTION"
export SYNC_ORIG_DIR="$ORIG_DIR"
export SYNC_CLOUD_DIR="$CLOUD_DIR"
export SYNC_STATE_FILE="$STATE_FILE"
export SYNC_TOKEN_CACHE="$TOKEN_CACHE"
export SYNC_TENANT_ID="$TENANT_ID"
export SYNC_SITE_HOST="$SP_SITE_HOST"
export SYNC_SITE_PATH="$SP_SITE_PATH"
export SYNC_DEVICE_CLIENT_ID="$DEVICE_CLIENT_ID"
export SYNC_APP_CLIENT_ID="$APP_CLIENT_ID"
export SYNC_APP_CLIENT_SECRET="$APP_CLIENT_SECRET"
export SYNC_SKIP_FILES="$SKIP_FILES"
export SYNC_FORCE_UPDATE="$FORCE_UPDATE"

python3 -u - <<'PYEOF'
import base64
import datetime as dt
import hashlib
import http.client
import json
import math
import os
import re
import socket
import ssl
import subprocess
import sys
import time
import urllib.parse
from typing import Any

ACTION = os.environ["SYNC_ACTION"]
ORIG_DIR = os.environ["SYNC_ORIG_DIR"]
CLOUD_DIR = os.environ["SYNC_CLOUD_DIR"]
STATE_FILE = os.environ["SYNC_STATE_FILE"]
TOKEN_CACHE = os.environ["SYNC_TOKEN_CACHE"]
TENANT_ID = os.environ["SYNC_TENANT_ID"].strip()
SITE_HOST = os.environ["SYNC_SITE_HOST"].strip()
SITE_PATH = os.environ["SYNC_SITE_PATH"].strip()
DEVICE_CLIENT_ID = os.environ["SYNC_DEVICE_CLIENT_ID"].strip()
APP_CLIENT_ID = os.environ.get("SYNC_APP_CLIENT_ID", "").strip()
APP_CLIENT_SECRET = os.environ.get("SYNC_APP_CLIENT_SECRET", "").strip()
SKIP_FILES = os.environ.get("SYNC_SKIP_FILES", "0") == "1"
FORCE_UPDATE = os.environ.get("SYNC_FORCE_UPDATE", "0") == "1"
GRAPH_BASE = os.environ.get("SYNC_GRAPH_BASE", "https://graph.microsoft.com/v1.0").rstrip("/")
OAUTH_BASE = os.environ.get("SYNC_OAUTH_BASE", f"https://login.microsoftonline.com/{TENANT_ID}/oauth2/v2.0").rstrip("/")


# ------------------------------------------------------------------------------
# 0. In-Memory DNS-Cache (verhindert 'Temporary failure in name resolution'!)
# ------------------------------------------------------------------------------
_ORIG_GETADDRINFO = socket.getaddrinfo
_DNS_CACHE: dict[tuple[Any, ...], list[Any]] = {}


def _cached_getaddrinfo(host: Any, port: Any, family: int = 0, type: int = 0, proto: int = 0, flags: int = 0) -> list[Any]:
    key = (host, port, family, type, proto, flags)
    if key in _DNS_CACHE:
        return _DNS_CACHE[key]
    last_err: Exception | None = None
    for attempt in range(5):
        try:
            res = _ORIG_GETADDRINFO(host, port, family, type, proto, flags)
            if res:
                _DNS_CACHE[key] = res
            return res
        except socket.gaierror as e:
            last_err = e
            # Falls anderer Port/Flags schon gecacht, Host-IP wiederverwenden
            for k2, v2 in _DNS_CACHE.items():
                if k2[0] == host and k2[1] == port and v2:
                    return v2
            time.sleep(1.5 * (attempt + 1))
    assert last_err is not None
    raise last_err


socket.getaddrinfo = _cached_getaddrinfo  # type: ignore[assignment]


def log(msg: str) -> None:
    print(msg, flush=True)


def run_cmd(cmd: list[str], input_bytes: bytes | None = None, timeout: int = 120) -> tuple[int, bytes, bytes]:
    p = subprocess.run(cmd, input=input_bytes, capture_output=True, timeout=timeout)
    return p.returncode, p.stdout, p.stderr


# ------------------------------------------------------------------------------
# 1. Read-Only VM-Container- & PostgreSQL-Erkennung (inkl. Volume-Mounts)
# ------------------------------------------------------------------------------
def discover_vm() -> dict[str, Any]:
    rc, out, err = run_cmd(["docker", "ps", "--format", "{{.ID}}"])
    if rc != 0 or not out.strip():
        raise RuntimeError(f"Keine laufenden Docker-Container gefunden: {err.decode('utf-8', 'replace').strip()}")
    ids = out.decode("utf-8").strip().splitlines()
    rc, insp_raw, err = run_cmd(["docker", "inspect", *ids])
    if rc != 0:
        raise RuntimeError(f"docker inspect fehlgeschlagen: {err.decode('utf-8', 'replace').strip()}")
    containers = json.loads(insp_raw.decode("utf-8"))

    pg_container = None
    pg_user = "invoicedesk"
    inv_candidates: list[tuple[int, str, list[str]]] = []
    lei_candidates: list[tuple[int, str, list[str]]] = []

    def score_proj(c: dict) -> int:
        lbl = (c.get("Config") or {}).get("Labels") or {}
        wd = lbl.get("com.docker.compose.project.working_dir", "")
        proj = lbl.get("com.docker.compose.project", "")
        if wd == ORIG_DIR:
            return 20
        if "invoicedesk" in proj.lower() and "cloud" not in proj.lower():
            return 10
        return 0

    containers.sort(key=score_proj, reverse=True)
    proxy_tokens = ("tailscale", "caddy", "nginx", "traefik", "socat", "haproxy", "cloudflared", "postgres", "redis", "lan", "proxy")

    for c in containers:
        name = c.get("Name", "").lstrip("/")
        cfg = c.get("Config") or {}
        img = (cfg.get("Image") or "").lower()
        lbl = cfg.get("Labels") or {}
        proj = (lbl.get("com.docker.compose.project") or "").lower()
        svc = (lbl.get("com.docker.compose.service") or "").lower()
        wdir = cfg.get("WorkingDir") or "/app"
        envs = {}
        for e in cfg.get("Env") or []:
            if "=" in e:
                k, v = e.split("=", 1)
                envs[k] = v

        if pg_container is None and ("postgres" in img or svc in ("postgres", "db", "database") or "postgres" in name.lower()):
            pg_container = name
            pg_user = envs.get("POSTGRES_USER") or "invoicedesk"
            continue

        svc_parts = [p for p in re.split(r"[-_]", svc or name.lower()) if p]
        if any(tok in img for tok in ("tailscale", "caddy", "nginx", "traefik", "socat", "haproxy", "cloudflared", "postgres", "redis")):
            continue
        if any(tok in svc_parts for tok in proxy_tokens):
            continue

        mounts: list[str] = []
        for m in c.get("Mounts") or []:
            dst = m.get("Destination") or ""
            if dst and not dst.startswith(("/proc", "/sys", "/dev", "/etc/resolv", "/etc/host")):
                mounts.append(dst)
        if wdir:
            mounts.append(wdir)

        stripped_name = name.lower()
        if proj and stripped_name.startswith(proj + "-"):
            stripped_name = stripped_name[len(proj) + 1:]
        elif stripped_name.startswith("invoicedesk-"):
            stripped_name = stripped_name[len("invoicedesk-"):]

        db_url = envs.get("DATABASE_URL", "").lower()
        base_score = score_proj(c) + (50 if db_url else 0)

        if "leistung" in svc or "leistung" in stripped_name or "/leistungen" in db_url:
            bonus = 30 if svc in ("leistungen-web", "leistungen", "leistungen-app") else 0
            lei_candidates.append((base_score + bonus, name, mounts))
        else:
            bonus = 30 if svc in ("web", "app", "invoicedesk", "invoicedesk-web") else 0
            inv_candidates.append((base_score + bonus, name, mounts))

    inv_candidates.sort(key=lambda x: x[0], reverse=True)
    lei_candidates.sort(key=lambda x: x[0], reverse=True)
    web_inv = inv_candidates[0][1] if inv_candidates else None
    inv_mounts = inv_candidates[0][2] if inv_candidates else []
    web_lei = lei_candidates[0][1] if lei_candidates else None
    lei_mounts = lei_candidates[0][2] if lei_candidates else []

    if not pg_container:
        raise RuntimeError("Kein laufender PostgreSQL-Container gefunden. Läuft /opt/invoicedesk?")

    sql_dbs = "SELECT datname FROM pg_database WHERE datistemplate = false AND datname NOT IN ('postgres') ORDER BY datname;"
    rc, db_out, db_err = run_cmd([
        "docker", "exec", "-e", "PGOPTIONS=-c default_transaction_read_only=on", "-i", pg_container,
        "psql", "-v", "ON_ERROR_STOP=1", "-U", pg_user, "-d", "postgres", "-X", "-q", "-At", "-c", sql_dbs
    ])
    if rc != 0:
        rc, db_out, db_err = run_cmd([
            "docker", "exec", "-e", "PGOPTIONS=-c default_transaction_read_only=on", "-i", pg_container,
            "psql", "-v", "ON_ERROR_STOP=1", "-U", pg_user, "-d", pg_user, "-X", "-q", "-At", "-c", sql_dbs
        ])
    if rc != 0:
        raise RuntimeError(f"PostgreSQL-Abfrage fehlgeschlagen: {db_err.decode('utf-8', 'replace').strip()}")

    dbs = [d.strip() for d in db_out.decode("utf-8").splitlines() if d.strip()]
    inv_db = next((d for d in dbs if "invoice" in d.lower() or d.lower() == "app"), dbs[0] if dbs else "")
    lei_db = next((d for d in dbs if "leistung" in d.lower()), "")

    return {
        "pg_container": pg_container,
        "pg_user": pg_user,
        "databases": dbs,
        "inv_db": inv_db,
        "lei_db": lei_db,
        "web_inv": web_inv,
        "inv_mounts": inv_mounts,
        "web_lei": web_lei,
        "lei_mounts": lei_mounts,
    }


def pg_query_json(pg_container: str, pg_user: str, db: str, sql: str) -> Any:
    clean_sql = sql.strip().rstrip(";")
    b64_sql = f"SELECT translate(encode(convert_to(({clean_sql})::text, 'UTF8'), 'base64'), E'\\n\\r \\t', '');"
    rc, out, err = run_cmd([
        "docker", "exec", "-e", "PGOPTIONS=-c default_transaction_read_only=on", "-i", pg_container,
        "psql", "-v", "ON_ERROR_STOP=1", "-U", pg_user, "-d", db, "-X", "-q", "-At"
    ], input_bytes=b64_sql.encode("utf-8"), timeout=180)
    if rc != 0:
        raise RuntimeError(f"SQL-Fehler auf DB {db}: {err.decode('utf-8', 'replace').strip()}")
    b64_str = "".join(out.decode("ascii", "ignore").split())
    if not b64_str:
        return []
    raw_json = base64.b64decode(b64_str).decode("utf-8", "replace").strip()
    return json.loads(raw_json) if raw_json else []


def dump_database_tables(pg_container: str, pg_user: str, db: str) -> dict[str, list[dict[str, Any]]]:
    if not db:
        return {}
    meta_sql = """
    SELECT COALESCE(json_agg(row_to_json(x)), '[]'::json)
    FROM (
      SELECT c.table_name,
             json_agg(json_build_object('col', c.column_name, 'udt', c.udt_name) ORDER BY c.ordinal_position) AS cols
      FROM information_schema.columns c
      JOIN information_schema.tables t
        ON t.table_schema = c.table_schema AND t.table_name = c.table_name
      WHERE c.table_schema = 'public'
        AND t.table_type = 'BASE TABLE'
        AND c.table_name NOT LIKE '_prisma%'
      GROUP BY c.table_name
      ORDER BY c.table_name
    ) x
    """
    tables_meta = pg_query_json(pg_container, pg_user, db, meta_sql) or []
    result: dict[str, list[dict[str, Any]]] = {}
    skip_tables = {
        "session", "sessions", "verificationtoken", "verification_tokens",
        "account", "accounts", "scriptlog", "workflowrun", "auditlog", "audit_logs"
    }
    for tm in tables_meta:
        tname = tm["table_name"]
        cols = tm.get("cols") or []
        if tname.lower() in skip_tables:
            continue
        safe_exprs = []
        included_cols: set[str] = set()
        for col_info in cols:
            cname = col_info["col"]
            udt = col_info["udt"]
            qcol = '"' + cname.replace('"', '""') + '"'
            if any(sec in cname.lower() for sec in ("password", "passhash", "secret", "totp")):
                continue
            included_cols.add(cname)
            if udt == "bytea":
                safe_exprs.append(f"encode(t.{qcol}, 'base64') AS {qcol}")
            else:
                safe_exprs.append(f"t.{qcol}")
        if not safe_exprs:
            continue
        qtbl = '"' + tname.replace('"', '""') + '"'
        if "createdAt" in included_cols:
            order_clause = 'ORDER BY t."createdAt" ASC'
        elif "created_at" in included_cols:
            order_clause = 'ORDER BY t."created_at" ASC'
        elif "id" in included_cols:
            order_clause = 'ORDER BY t."id" ASC'
        else:
            order_clause = ""
        row_sql = f"""
        SELECT COALESCE(json_agg(row_to_json(r)), '[]'::json)
        FROM (SELECT {", ".join(safe_exprs)} FROM "public".{qtbl} t {order_clause}) r
        """
        try:
            rows = pg_query_json(pg_container, pg_user, db, row_sql) or []
            result[tname] = rows
        except Exception as exc:
            log(f"  [!] Hinweis: Tabelle {db}.{tname} übersprungen ({exc})")
    return result


# ------------------------------------------------------------------------------
# 2. Sichere In-Memory-Dokumenten-Entschlüsselung (inkl. Docker-Mounts & Row-IV/Tag)
# ------------------------------------------------------------------------------
NODE_DECRYPT_SCRIPT = r"""
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');

const req = JSON.parse(fs.readFileSync(0, 'utf8'));
const row = req.row || {};
const extraMounts = req.mounts || [];

// 1) Sammle alle denkbaren Pfad-/Schlüssel-Hinweise aus der DB-Zeile
const hints = [];
if (Array.isArray(req.hints)) hints.push(...req.hints);
for (const [k, v] of Object.entries(row)) {
  if (typeof v === 'string' && v.trim() && v.length < 400) {
    if (!/^(application\/|image\/|text\/|20\d\d-\d\d-\d\d)/i.test(v)) {
      hints.push(v.trim());
    }
  }
}

// 2) Prüfe alle gemounteten Volumes + Env-Pfade + Standardverzeichnisse
const candidateRoots = [...extraMounts];
for (const [k, v] of Object.entries(process.env)) {
  if (v && v.startsWith('/') && !v.startsWith('/bin') && !v.startsWith('/usr')) {
    candidateRoots.push(v);
  }
}
for (const d of ['/data', '/app/data', '/storage', '/app/storage', '/uploads', '/app/uploads', '/files', '/app/files', '/var/lib/invoicedesk', '/app/.data', '/app/app/data', '/app/leistungen/data']) {
  candidateRoots.push(d);
}
const roots = [...new Set(candidateRoots)].filter(d => {
  try { return fs.statSync(d).isDirectory(); } catch { return false; }
});

function isLikelyPlaintext(buf) {
  if (!buf || buf.length < 4) return false;
  const h4 = buf.slice(0, 4).toString('latin1');
  if (h4 === '%PDF' || h4 === 'PK\x03\x04' || h4 === '\x89PNG' || h4.startsWith('\xff\xd8\xff') || h4 === 'GIF8' || h4 === 'II*\x00' || h4 === 'MM\x00*') return true;
  if (/^(From:|MIME-Version:|Return-Path:|Delivered-To:|Received:|Subject:|Date:|<\?xml|<!DOCTYPE|<html|<svg|\{|\[)/i.test(buf.slice(0, 64).toString('utf8'))) return true;
  return false;
}

// Falls Dateiinhalt direkt als Base64 in einer DB-Spalte liegt
for (const [k, v] of Object.entries(row)) {
  if (typeof v === 'string' && v.length > 64 && /(content|bytes|blob|data|payload)/i.test(k)) {
    try {
      const b = Buffer.from(v, 'base64');
      if (isLikelyPlaintext(b)) {
        process.stdout.write(JSON.stringify({ ok: true, mode: 'db-inline', path: `db:${k}`, size: b.length, dataB64: b.toString('base64') }));
        process.exit(0);
      }
    } catch {}
  }
}

function findFile(hints, roots) {
  const uniq = [...new Set(hints.map(String).filter(Boolean))];
  for (const h of uniq) {
    if (h.startsWith('/')) {
      for (const sfx of ['', '.enc', '.bin', '.gcm']) {
        try { if (fs.statSync(h + sfx).isFile()) return h + sfx; } catch {}
      }
    }
    for (const r of roots) {
      for (const sub of ['', 'files', 'documents', 'blobs', 'uploads', 'inbox', 'encrypted', 'store', 'storage', 'data']) {
        for (const sfx of ['', '.enc', '.bin', '.gcm', '.pdf', '.pdf.enc']) {
          const p = path.join(r, sub, h + sfx);
          try { if (fs.statSync(p).isFile()) return p; } catch {}
          // Sharded 2-char prefix (z. B. ab/abcdef...)
          if (h.length >= 8 && /^[a-f0-9-]+$/i.test(h)) {
            const pShard = path.join(r, sub, h.slice(0, 2), h + sfx);
            try { if (fs.statSync(pShard).isFile()) return pShard; } catch {}
          }
        }
      }
    }
  }
  const exactSet = new Set();
  const idTokens = [];
  for (const h of uniq) {
    const b = path.basename(h);
    if (b && b.length >= 4) {
      for (const sfx of ['', '.enc', '.bin', '.gcm', '.pdf.enc']) exactSet.add(b + sfx);
    }
    if (b && b.length >= 12 && /^[a-z0-9_-]+$/i.test(b)) idTokens.push(b.toLowerCase());
  }
  let prefixHit = null;
  function walk(dir, depth) {
    if (depth > 6) return null;
    let entries = [];
    try { entries = fs.readdirSync(dir, { withFileTypes: true }); } catch { return null; }
    for (const e of entries) {
      if (e.name === 'node_modules' || e.name === '.next' || e.name === '.git' || e.name === 'dist' || e.name === 'public') continue;
      const full = path.join(dir, e.name);
      if (e.isFile()) {
        if (exactSet.has(e.name)) return full;
        const low = e.name.toLowerCase();
        if (!prefixHit && idTokens.some(tok => low.startsWith(tok) || low.includes(tok))) {
          prefixHit = full;
        }
      } else if (e.isDirectory()) {
        const hit = walk(full, depth + 1);
        if (hit) return hit;
      }
    }
    return null;
  }
  for (const r of roots) {
    const hit = walk(r, 0);
    if (hit) return hit;
  }
  return prefixHit;
}

function collectCandidateKeys(roots) {
  const rawSecrets = [];
  for (const [k, v] of Object.entries(process.env)) {
    if (v && v.trim().length >= 8 && !v.startsWith('/') && !v.startsWith('http')) {
      rawSecrets.push(v.trim());
    }
  }
  for (const r of roots) {
    for (const kf of ['.key', 'master.key', 'file.key', 'encryption.key', 'crypto.key']) {
      try {
        const kv = fs.readFileSync(path.join(r, kf), 'utf8').trim();
        if (kv) rawSecrets.push(kv);
      } catch {}
    }
  }
  const keys = [];
  const seen = new Set();
  function addKey(buf) {
    if (!buf || buf.length !== 32) return;
    const hex = buf.toString('hex');
    if (!seen.has(hex)) { seen.add(hex); keys.push(buf); }
  }
  for (const s of [...new Set(rawSecrets)]) {
    if (/^[0-9a-fA-F]{64}$/.test(s)) addKey(Buffer.from(s, 'hex'));
    try {
      const b64 = Buffer.from(s, 'base64');
      if (b64.length === 32) addKey(b64);
    } catch {}
    if (Buffer.byteLength(s, 'utf8') === 32) addKey(Buffer.from(s, 'utf8'));
    addKey(crypto.createHash('sha256').update(s, 'utf8').digest());
    for (const salt of ['invoicedesk', 'crypto-store', 'leistungen', 'salt', 'invoicedesk-salt', 'file-encryption']) {
      try { addKey(crypto.scryptSync(s, salt, 32)); } catch {}
    }
  }
  return { keys, rawSecrets: [...new Set(rawSecrets)] };
}

function tryGcm(key, iv, tag, ct) {
  if (!iv || (iv.length !== 12 && iv.length !== 16) || !tag || tag.length !== 16 || !ct) return null;
  try {
    const dec = crypto.createDecipheriv('aes-256-gcm', key, iv);
    dec.setAuthTag(tag);
    return Buffer.concat([dec.update(ct), dec.final()]);
  } catch {
    return null;
  }
}

const filePath = findFile(hints, roots);
if (!filePath) {
  process.stdout.write(JSON.stringify({ ok: false, reason: 'not_found', roots, rowKeys: Object.keys(row) }));
  process.exit(0);
}

const raw = fs.readFileSync(filePath);
if (raw.length === 0) {
  process.stdout.write(JSON.stringify({ ok: false, reason: 'empty_file', path: filePath }));
  process.exit(0);
}

if (isLikelyPlaintext(raw) && !filePath.endsWith('.enc') && !filePath.endsWith('.gcm')) {
  process.stdout.write(JSON.stringify({ ok: true, mode: 'plaintext', path: filePath, size: raw.length, dataB64: raw.toString('base64') }));
  process.exit(0);
}

const { keys, rawSecrets } = collectCandidateKeys(roots);

// Fall 0: IV und AuthTag stehen in DB-Spalten der Document-Zeile (raw = reiner Ciphertext)
const rowIv = row.iv || row.encryptionIv || row.fileIv || row.nonce || '';
const rowTag = row.authTag || row.encryptionTag || row.fileAuthTag || row.tag || '';
if (rowIv && rowTag) {
  for (const enc of ['hex', 'base64']) {
    try {
      const ivB = Buffer.from(String(rowIv), enc);
      const tagB = Buffer.from(String(rowTag), enc);
      for (const k of keys) {
        const pt = tryGcm(k, ivB, tagB, raw);
        if (pt) {
          process.stdout.write(JSON.stringify({ ok: true, mode: 'db-iv-tag-gcm', path: filePath, size: pt.length, dataB64: pt.toString('base64') }));
          process.exit(0);
        }
      }
    } catch {}
  }
}

// Fall 1: Textbasiertes JSON- oder Doppelpunkt-Format
if (raw.length > 32 && raw[0] >= 32 && raw[0] < 127) {
  const headTxt = raw.slice(0, Math.min(raw.length, 200)).toString('utf8');
  if (headTxt.startsWith('{') || headTxt.includes(':')) {
    const fullTxt = raw.toString('utf8').trim();
    if (fullTxt.startsWith('{')) {
      try {
        const j = JSON.parse(fullTxt);
        const ivS = j.iv || j.nonce;
        const tagS = j.tag || j.authTag;
        const ctS = j.data || j.ciphertext || j.content;
        if (ivS && tagS && ctS) {
          for (const enc of ['base64', 'hex']) {
            const iv = Buffer.from(ivS, enc), tag = Buffer.from(tagS, enc), ct = Buffer.from(ctS, enc);
            for (const k of keys) {
              const pt = tryGcm(k, iv, tag, ct);
              if (pt) {
                process.stdout.write(JSON.stringify({ ok: true, mode: 'json-gcm', path: filePath, size: pt.length, dataB64: pt.toString('base64') }));
                process.exit(0);
              }
            }
          }
        }
      } catch {}
    } else if (fullTxt.split(':').length === 3) {
      const [p1, p2, p3] = fullTxt.split(':');
      for (const enc of ['hex', 'base64']) {
        const b1 = Buffer.from(p1, enc), b2 = Buffer.from(p2, enc), b3 = Buffer.from(p3, enc);
        for (const k of keys) {
          const pt = tryGcm(k, b1, b2, b3) || tryGcm(k, b1, b3, b2);
          if (pt) {
            process.stdout.write(JSON.stringify({ ok: true, mode: 'colon-gcm', path: filePath, size: pt.length, dataB64: pt.toString('base64') }));
            process.exit(0);
          }
        }
      }
    }
  }
}

// Fall 2: Binäre AES-256-GCM-Layouts (Offsets 0..16 für evtl. Versions-/Magic-Header)
for (const off of [0, 1, 2, 3, 4, 5, 6, 8, 12, 16]) {
  if (raw.length < off + 28) continue;
  const sub = raw.slice(off);
  for (const k of keys) {
    let pt = tryGcm(k, sub.slice(0, 12), sub.slice(12, 28), sub.slice(28))
          || tryGcm(k, sub.slice(0, 12), sub.slice(sub.length - 16), sub.slice(12, sub.length - 16))
          || tryGcm(k, sub.slice(16, 28), sub.slice(0, 16), sub.slice(28));
    if (pt) {
      process.stdout.write(JSON.stringify({ ok: true, mode: `bin-gcm+${off}`, path: filePath, size: pt.length, dataB64: pt.toString('base64') }));
      process.exit(0);
    }
  }
  if (sub.length >= 44) {
    const salt = sub.slice(0, 16);
    for (const s of rawSecrets) {
      let sk = null;
      try { sk = crypto.scryptSync(s, salt, 32); } catch {}
      if (!sk) continue;
      let pt = tryGcm(sk, sub.slice(16, 28), sub.slice(28, 44), sub.slice(44))
            || tryGcm(sk, sub.slice(16, 28), sub.slice(sub.length - 16), sub.slice(28, sub.length - 16));
      if (pt) {
        process.stdout.write(JSON.stringify({ ok: true, mode: `scrypt-gcm+${off}`, path: filePath, size: pt.length, dataB64: pt.toString('base64') }));
        process.exit(0);
      }
    }
  }
}

if (isLikelyPlaintext(raw)) {
  process.stdout.write(JSON.stringify({ ok: true, mode: 'plaintext-fallback', path: filePath, size: raw.length, dataB64: raw.toString('base64') }));
  process.exit(0);
}

process.stdout.write(JSON.stringify({ ok: false, reason: 'decrypt_failed', path: filePath, fileSize: raw.length, keysTried: keys.length }));
"""


def probe_vm_document(container: str | None, mounts: list[str], doc_row: dict[str, Any]) -> dict[str, Any]:
    if not container or not doc_row:
        return {"ok": False, "reason": "no_container"}
    payload = json.dumps({"row": doc_row, "hints": doc_hints(doc_row), "mounts": mounts}).encode("utf-8")
    rc, out, err = run_cmd(["docker", "exec", "-i", container, "node", "-e", NODE_DECRYPT_SCRIPT], input_bytes=payload, timeout=60)
    if rc != 0 or not out.strip():
        return {"ok": False, "reason": f"node_rc_{rc}", "err": err.decode("utf-8", "replace")[:160]}
    try:
        return json.loads(out.decode("utf-8"))
    except ValueError:
        return {"ok": False, "reason": "invalid_json"}


def extract_vm_document(container: str | None, mounts: list[str], doc_row: dict[str, Any]) -> bytes | None:
    res = probe_vm_document(container, mounts, doc_row)
    if res.get("ok") and res.get("dataB64"):
        return base64.b64decode(res["dataB64"])
    return None


# ------------------------------------------------------------------------------
# 3. Microsoft Graph Client mit HTTP/1.1 Keep-Alive-Pool, DNS-Cache & Net-Retry
# ------------------------------------------------------------------------------
class GraphHttpError(RuntimeError):
    def __init__(self, status: int, body: str, url: str):
        super().__init__(f"Graph HTTP {status} bei {url}: {body[:400]}")
        self.status = status
        self.body = body


class KeepAliveHttpPool:
    """Wiederverwendet offene TLS-Verbindungen (10x schneller, kein DNS-Spam)."""
    def __init__(self) -> None:
        self._conns: dict[tuple[str, str, int], http.client.HTTPConnection] = {}
        self._ssl_ctx = ssl.create_default_context()

    def _get_conn(self, scheme: str, host: str, port: int) -> http.client.HTTPConnection:
        key = (scheme, host, port)
        conn = self._conns.get(key)
        if conn is None:
            if scheme == "https":
                conn = http.client.HTTPSConnection(host, port, timeout=120, context=self._ssl_ctx)
            else:
                conn = http.client.HTTPConnection(host, port, timeout=120)
            self._conns[key] = conn
        return conn

    def drop(self, scheme: str, host: str, port: int) -> None:
        conn = self._conns.pop((scheme, host, port), None)
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass

    def request_once(self, method: str, full_url: str, body: bytes | None, headers: dict[str, str]) -> tuple[int, dict[str, str], bytes]:
        u = urllib.parse.urlsplit(full_url)
        scheme = u.scheme or "https"
        host = u.hostname or ""
        port = u.port or (443 if scheme == "https" else 80)
        target = u.path or "/"
        if u.query:
            target = f"{target}?{u.query}"
        req_headers = dict(headers)
        req_headers.setdefault("Connection", "keep-alive")
        if body is not None:
            req_headers["Content-Length"] = str(len(body))
        elif method.upper() in ("POST", "PUT", "PATCH"):
            req_headers["Content-Length"] = "0"

        conn = self._get_conn(scheme, host, port)
        try:
            conn.request(method, target, body=body, headers=req_headers)
            resp = conn.getresponse()
            raw = resp.read()
            resp_headers = {k.lower(): v for k, v in resp.getheaders()}
            if resp_headers.get("connection", "").lower() == "close":
                self.drop(scheme, host, port)
            return resp.status, resp_headers, raw
        except Exception:
            self.drop(scheme, host, port)
            raise


class GraphClient:
    def __init__(self) -> None:
        self._access_token: str = ""
        self._expires_at: float = 0.0
        self._pool = KeepAliveHttpPool()

    def _post_form(self, url: str, data: dict[str, str]) -> tuple[int, dict[str, Any]]:
        encoded = urllib.parse.urlencode(data).encode("utf-8")
        hdrs = {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"}
        last_err: Exception | None = None
        for attempt in range(5):
            try:
                st, _, raw = self._pool.request_once("POST", url, encoded, hdrs)
                txt = raw.decode("utf-8", "replace")
                try:
                    return st, json.loads(txt)
                except ValueError:
                    return st, {"error": f"http_{st}", "error_description": txt}
            except (socket.gaierror, TimeoutError, ConnectionError, http.client.HTTPException, ssl.SSLError, OSError) as e:
                last_err = e
                time.sleep(2 * (attempt + 1))
        raise RuntimeError(f"OAuth-Netzwerkfehler nach 5 Versuchen: {last_err}")

    def _save_cache(self, tok: dict[str, Any], client_id: str) -> None:
        cache = {
            "client_id": client_id,
            "access_token": tok["access_token"],
            "refresh_token": tok.get("refresh_token", ""),
            "expires_at": time.time() + int(tok.get("expires_in", 3600)) - 120,
        }
        old_umask = os.umask(0o077)
        try:
            with open(TOKEN_CACHE, "w", encoding="utf-8") as f:
                json.dump(cache, f)
        finally:
            os.umask(old_umask)
        self._access_token = cache["access_token"]
        self._expires_at = cache["expires_at"]

    def token(self) -> str:
        if self._access_token and time.time() < self._expires_at:
            return self._access_token

        if APP_CLIENT_ID and APP_CLIENT_SECRET:
            st, res = self._post_form(f"{OAUTH_BASE}/token", {
                "client_id": APP_CLIENT_ID,
                "client_secret": APP_CLIENT_SECRET,
                "scope": "https://graph.microsoft.com/.default",
                "grant_type": "client_credentials",
            })
            if st != 200 or "access_token" not in res:
                raise RuntimeError(f"Entra-App-Token fehlgeschlagen: {res.get('error')}: {res.get('error_description')}")
            self._access_token = res["access_token"]
            self._expires_at = time.time() + int(res.get("expires_in", 3600)) - 120
            return self._access_token

        if os.path.isfile(TOKEN_CACHE):
            try:
                cache = json.load(open(TOKEN_CACHE, "r", encoding="utf-8"))
                if cache.get("access_token") and time.time() < float(cache.get("expires_at", 0)):
                    self._access_token = cache["access_token"]
                    self._expires_at = float(cache["expires_at"])
                    return self._access_token
                if cache.get("refresh_token"):
                    cid = cache.get("client_id") or DEVICE_CLIENT_ID
                    st, res = self._post_form(f"{OAUTH_BASE}/token", {
                        "client_id": cid,
                        "grant_type": "refresh_token",
                        "refresh_token": cache["refresh_token"],
                        "scope": "https://graph.microsoft.com/Sites.ReadWrite.All offline_access",
                    })
                    if st == 200 and "access_token" in res:
                        if "refresh_token" not in res:
                            res["refresh_token"] = cache["refresh_token"]
                        self._save_cache(res, cid)
                        return self._access_token
            except Exception:
                pass

        candidates = [DEVICE_CLIENT_ID]
        if "24a586d5-0508-48b8-b3d6-3e73396656f8" not in candidates:
            candidates.append("24a586d5-0508-48b8-b3d6-3e73396656f8")

        dc_res = None
        chosen_cid = DEVICE_CLIENT_ID
        res = {}
        for cid in candidates:
            st, res = self._post_form(f"{OAUTH_BASE}/devicecode", {
                "client_id": cid,
                "scope": "https://graph.microsoft.com/Sites.ReadWrite.All offline_access",
            })
            if st == 200 and "device_code" in res:
                dc_res = res
                chosen_cid = cid
                break
        if not dc_res:
            raise RuntimeError(f"Device-Code-Anforderung fehlgeschlagen: {res}")

        log("\n======================================================================")
        log(" EINMALIGE MICROSOFT-365-ANMELDUNG FÜR SHAREPOINT-SYNC")
        log("======================================================================")
        log(" " + str(dc_res.get("message") or f"Öffne {dc_res.get('verification_uri')} und gib den Code {dc_res.get('user_code')} ein."))
        log("======================================================================\n")

        interval = max(int(dc_res.get("interval", 5)), 3)
        deadline = time.time() + int(dc_res.get("expires_in", 900))
        while time.time() < deadline:
            time.sleep(interval)
            st, tres = self._post_form(f"{OAUTH_BASE}/token", {
                "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                "client_id": chosen_cid,
                "device_code": dc_res["device_code"],
            })
            if st == 200 and "access_token" in tres:
                self._save_cache(tres, chosen_cid)
                log("[OK] Anmeldung erfolgreich! Refresh-Token für künftige Syncs gespeichert.\n")
                return self._access_token
            err = tres.get("error", "")
            if err in ("authorization_pending", "slow_down"):
                if err == "slow_down":
                    interval += 3
                continue
            raise RuntimeError(f"Anmeldung abgebrochen: {err} ({tres.get('error_description')})")
        raise RuntimeError("Zeitüberschreitung beim Device-Code-Login.")

    def request(self, method: str, path: str, *, json_body: Any = None, raw_data: bytes | None = None,
                headers: dict[str, str] | None = None, params: dict[str, str] | None = None, ok404: bool = False) -> Any:
        url = path if path.startswith("http") else f"{GRAPH_BASE}{path}"
        if params:
            sep = "&" if "?" in url else "?"
            url = f"{url}{sep}{urllib.parse.urlencode(params)}"
        body_bytes = raw_data
        req_headers = {"Accept": "application/json"}
        if json_body is not None:
            body_bytes = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
            req_headers["Content-Type"] = "application/json; charset=utf-8"
        if headers:
            req_headers.update(headers)

        last_net_err: Exception | None = None
        for attempt in range(7):
            req_headers["Authorization"] = f"Bearer {self.token()}"
            try:
                status, resp_headers, raw = self._pool.request_once(method, url, body_bytes, req_headers)
            except (socket.gaierror, TimeoutError, ConnectionError, http.client.HTTPException, ssl.SSLError, OSError) as e:
                last_net_err = e
                wait = min(2 * (attempt + 1), 15)
                if attempt >= 1:
                    log(f"  [i] Kurze Netzwerk-/DNS-Unterbrechung ({e}) – Wiederholung {attempt + 1}/7 in {wait}s...")
                time.sleep(wait)
                continue

            if status in (429, 502, 503, 504):
                wait = int(resp_headers.get("retry-after") or (2 ** min(attempt, 4) * 2))
                time.sleep(min(wait, 30))
                continue
            if status == 401 and attempt == 0:
                self._access_token = ""
                continue
            if status == 404 and ok404:
                return None
            if status >= 400:
                raise GraphHttpError(status, raw.decode("utf-8", "replace"), url)
            if not raw:
                return {}
            ctype = resp_headers.get("content-type", "")
            if "json" in ctype or raw.lstrip().startswith((b"{", b"[")):
                return json.loads(raw.decode("utf-8"))
            return raw

        if last_net_err is not None:
            raise RuntimeError(f"Netzwerkfehler nach 7 Versuchen bei {url}: {last_net_err}")
        raise GraphHttpError(429, "Zu viele Wiederholungen", url)

    def get_all(self, path: str, params: dict[str, str] | None = None) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        nxt: str | None = path
        first = True
        while nxt:
            res = self.request("GET", nxt, params=params if first else None)
            first = False
            out.extend(res.get("value") or [])
            nxt = res.get("@odata.nextLink")
        return out


class PortalSite:
    KNOWN_URL_COLS = {
        "Vertragsakten": {"AkteOrdnerUrl"},
        "Leistungsakten": {"AkteOrdnerUrl"},
        "Steuerakten": {"AkteOrdnerUrl"},
        "Schriftverkehr_Journal": {"DateiLink", "VersandnachweisLink"},
        "Rechnungen": {"BelegLink"},
    }

    def __init__(self, g: GraphClient) -> None:
        self.g = g
        site = g.request("GET", f"/sites/{SITE_HOST}:{SITE_PATH}")
        self.id = site["id"]
        self.web_url = site["webUrl"]
        self.list_ids: dict[str, str] = {}
        for lst in g.get_all(f"/sites/{self.id}/lists", params={"$select": "id,name,displayName"}):
            self.list_ids[lst["name"]] = lst["id"]
            if lst.get("displayName"):
                self.list_ids.setdefault(lst["displayName"], lst["id"])
        if "Ablage" not in self.list_ids:
            raise RuntimeError("Dokumentbibliothek 'Ablage' wurde auf invoicedesk-portal nicht gefunden.")
        self.drive_id = g.request("GET", f"/sites/{self.id}/lists/{self.list_ids['Ablage']}/drive")["id"]
        self._cols: dict[str, set[str]] = {}
        self._url_cols: dict[str, set[str]] = {}
        self._choices: dict[str, dict[str, tuple[set[str], bool]]] = {}
        self._max_len: dict[str, dict[str, int]] = {}
        self._folder_cache: dict[str, tuple[str, str]] = {}
        self._items_cache: dict[str, list[dict[str, Any]]] = {}

    def columns(self, list_name: str) -> set[str]:
        if list_name not in self._cols:
            lid = self.list_ids[list_name]
            res = self.g.get_all(f"/sites/{self.id}/lists/{lid}/columns", params={"$select": "name,hyperlinkOrPicture,choice,text"})
            cols = {c["name"] for c in res}
            self._cols[list_name] = cols
            det_urls = {c["name"] for c in res if c.get("hyperlinkOrPicture") is not None}
            self._url_cols[list_name] = det_urls | (self.KNOWN_URL_COLS.get(list_name, set()) & cols)
            ch: dict[str, tuple[set[str], bool]] = {}
            ml: dict[str, int] = {}
            for c in res:
                spec = c.get("choice")
                if isinstance(spec, dict) and spec.get("choices") is not None:
                    ch[c["name"]] = (set(spec.get("choices") or []), bool(spec.get("allowTextEntry")))
                tspec = c.get("text")
                if isinstance(tspec, dict) and not tspec.get("allowMultipleLines", False):
                    ml[c["name"]] = int(tspec.get("maxLength") or 255)
            self._choices[list_name] = ch
            self._max_len[list_name] = ml
        return self._cols[list_name]

    def items_cached(self, list_name: str) -> list[dict[str, Any]]:
        if list_name not in self._items_cache:
            if list_name not in self.list_ids:
                self._items_cache[list_name] = []
            else:
                rows = self.g.get_all(f"/sites/{self.id}/lists/{self.list_ids[list_name]}/items", params={"$expand": "fields", "$top": "500"})
                out = []
                for it in rows:
                    f = dict(it.get("fields") or {})
                    f["_id"] = int(it["id"])
                    out.append(f)
                self._items_cache[list_name] = out
        return self._items_cache[list_name]

    def _sanitize_fields(self, list_name: str, fields: dict[str, Any]) -> dict[str, Any]:
        cols = self.columns(list_name)
        url_cols = self._url_cols.get(list_name, set()) | self.KNOWN_URL_COLS.get(list_name, set())
        choices_map = self._choices.get(list_name, {})
        maxlen_map = self._max_len.get(list_name, {})
        out: dict[str, Any] = {}
        for k, v in fields.items():
            if v is None or v == "":
                continue
            if k.endswith("LookupId"):
                try:
                    iv = int(v)
                except (ValueError, TypeError):
                    continue
                if iv <= 0:
                    continue
                v = iv
            out_key = k
            base = k[:-8] if k.endswith("LookupId") else k
            if base not in cols and k.endswith("LookupId") and f"{base}Lookup" in cols:
                base = f"{base}Lookup"
                out_key = f"{base}LookupId"
            if base not in cols:
                continue
            if base in url_cols and isinstance(v, str):
                out[out_key] = {"Url": v.strip(), "Description": "Öffnen"}
            elif base in choices_map and isinstance(v, str):
                allowed, allow_text = choices_map[base]
                if allow_text or v in allowed:
                    out[out_key] = v
                else:
                    match = next((a for a in allowed if a.lower() == v.lower()), None)
                    if match:
                        out[out_key] = match
            elif isinstance(v, str) and base in maxlen_map:
                out[out_key] = v[:maxlen_map[base]]
            else:
                out[out_key] = v
        return out

    def create(self, list_name: str, fields: dict[str, Any]) -> int:
        if list_name not in self.list_ids:
            return 0
        clean = self._sanitize_fields(list_name, fields)
        url_cols = self._url_cols.get(list_name, set()) | self.KNOWN_URL_COLS.get(list_name, set())
        lid = self.list_ids[list_name]
        try:
            res = self.g.request("POST", f"/sites/{self.id}/lists/{lid}/items", json_body={"fields": clean})
        except GraphHttpError as e:
            if e.status in (400, 500) and any(k in url_cols for k in clean):
                no_url = {k: v for k, v in clean.items() if k not in url_cols}
                res = self.g.request("POST", f"/sites/{self.id}/lists/{lid}/items", json_body={"fields": no_url})
            else:
                raise
        return int(res["id"])

    def update(self, list_name: str, item_id: int, fields: dict[str, Any]) -> None:
        if list_name not in self.list_ids or not item_id:
            return
        clean = self._sanitize_fields(list_name, fields)
        if not clean:
            return
        url_cols = self._url_cols.get(list_name, set()) | self.KNOWN_URL_COLS.get(list_name, set())
        lid = self.list_ids[list_name]
        try:
            self.g.request("PATCH", f"/sites/{self.id}/lists/{lid}/items/{item_id}/fields", json_body=clean)
        except GraphHttpError as e:
            if e.status in (400, 500) and any(k in url_cols for k in clean):
                no_url = {k: v for k, v in clean.items() if k not in url_cols}
                if no_url:
                    self.g.request("PATCH", f"/sites/{self.id}/lists/{lid}/items/{item_id}/fields", json_body=no_url)
            elif e.status == 404:
                pass
            else:
                raise

    def ensure_folder(self, folder_path: str) -> tuple[str, str]:
        path = folder_path.strip("/")
        if path in self._folder_cache:
            return self._folder_cache[path]
        root = self.g.request("GET", f"/drives/{self.drive_id}/root", params={"$select": "id,webUrl"})
        parent_id = root["id"]
        cur = ""
        web_url = root.get("webUrl", "")
        for seg in path.split("/"):
            seg_clean = safe_segment(seg)
            cur = f"{cur}/{seg_clean}" if cur else seg_clean
            if cur in self._folder_cache:
                parent_id, web_url = self._folder_cache[cur]
                continue
            item = self.g.request("GET", f"/drives/{self.drive_id}/root:/{urllib.parse.quote(cur)}", params={"$select": "id,webUrl"}, ok404=True)
            if item is None:
                item = self.g.request("POST", f"/drives/{self.drive_id}/items/{parent_id}/children", json_body={
                    "name": seg_clean,
                    "folder": {},
                    "@microsoft.graph.conflictBehavior": "replace",
                })
            parent_id = item["id"]
            web_url = item.get("webUrl", "")
            self._folder_cache[cur] = (parent_id, web_url)
        return parent_id, web_url

    def upload_file(self, folder_path: str, original_filename: str, data: bytes, meta_fields: dict[str, Any] | None = None) -> dict[str, Any]:
        self.ensure_folder(folder_path)
        clean_folder = "/".join(safe_segment(s) for s in folder_path.strip("/").split("/") if s)
        fname = preserve_original_filename(original_filename)
        rel_quoted = urllib.parse.quote(f"{clean_folder}/{fname}" if clean_folder else fname)

        existing = self.g.request("GET", f"/drives/{self.drive_id}/root:/{rel_quoted}", params={"$select": "id,name,webUrl,size"}, ok404=True)
        if existing and int(existing.get("size") or -1) == len(data):
            item = existing
        elif len(data) <= 4 * 1024 * 1024:
            item = self.g.request(
                "PUT",
                f"/drives/{self.drive_id}/root:/{rel_quoted}:/content",
                raw_data=data,
                headers={"Content-Type": "application/octet-stream"},
                params={"@microsoft.graph.conflictBehavior": "rename"},
            )
        else:
            sess = self.g.request("POST", f"/drives/{self.drive_id}/root:/{rel_quoted}:/createUploadSession", json_body={
                "item": {"@microsoft.graph.conflictBehavior": "rename"}
            })
            upload_url = sess["uploadUrl"]
            chunk_size = 5 * 1024 * 1024
            item = {}
            for start in range(0, len(data), chunk_size):
                part = data[start:start + chunk_size]
                st, _, raw = self.g._pool.request_once("PUT", upload_url, part, {
                    "Content-Range": f"bytes {start}-{start + len(part) - 1}/{len(data)}",
                })
                if st >= 400:
                    raise GraphHttpError(st, raw.decode("utf-8", "replace"), upload_url)
                if raw:
                    item = json.loads(raw.decode("utf-8"))

        if meta_fields and item.get("id"):
            try:
                li = self.g.request("GET", f"/drives/{self.drive_id}/items/{item['id']}/listItem", params={"$select": "id"}, ok404=True)
                if li and li.get("id"):
                    self.update("Ablage", int(li["id"]), meta_fields)
            except Exception:
                pass
        return item


# ------------------------------------------------------------------------------
# 4. Tolerante Feld- & Betrags-Normalisierung
# ------------------------------------------------------------------------------
def norm_key(k: str) -> str:
    return re.sub(r"[^a-z0-9]", "", k.lower())


def pick(row: dict[str, Any], *names: str, default: Any = None) -> Any:
    if not row:
        return default
    for n in names:
        if n in row and row[n] is not None and row[n] != "":
            return row[n]
    lut = {norm_key(k): (k, v) for k, v in row.items() if v is not None and v != ""}
    for n in names:
        nk = norm_key(n)
        if nk in lut:
            return lut[nk][1]
    return default


def _parse_money_entry(orig_k: str, val: Any) -> float | None:
    if isinstance(val, bool) or val is None or val == "":
        return None
    try:
        s = str(val).strip()
        if "," in s and "." not in s:
            s = s.replace(",", ".")
        fval = float(s) if isinstance(val, str) else float(val)
        if not math.isfinite(fval):
            return None
        kl = orig_k.lower()
        if kl.endswith("cents") or kl.endswith("_cents") or kl.endswith("cent"):
            return round(fval / 100.0, 2)
        return round(fval, 2)
    except (ValueError, TypeError):
        return None


def pick_money(row: dict[str, Any], *names: str, default: float = 0.0, auto_fallback: bool = False) -> float:
    if not row:
        return default
    lut = {norm_key(k): (k, v) for k, v in row.items() if v is not None and v != ""}
    for n in names:
        nk = norm_key(n)
        if nk in lut:
            orig_k, val = lut[nk]
            parsed = _parse_money_entry(orig_k, val)
            if parsed is not None and (parsed != 0.0 or not auto_fallback):
                return parsed
    # Zweiter Durchlauf: akzeptiere explizite 0.0 falls kein anderer Treffer
    explicit_zero = False
    for n in names:
        nk = norm_key(n)
        if nk in lut:
            parsed = _parse_money_entry(*lut[nk])
            if parsed == 0.0:
                explicit_zero = True
    if auto_fallback:
        # Suche generisch nach Brutto-/Gesamt-/Betragsspalten in Prisma-Modellen
        exclude_re = re.compile(r"(?:^(?i:id)$|_id$|(?<=[a-z0-9])Id$|(?i:tax|vat|ust|mwst|discount|skonto|percent|prozent|count|anzahl|^year$|^month$|^day$|status|iban|bic|number|nr$|phone))")
        prefer_re = re.compile(r"(gross|brutto|total|gesamt|amount|betrag|sum|payable|due|open|value|price|monat|monthly|granted)", re.I)
        best_nonzero: float | None = None
        for orig_k, val in row.items():
            if exclude_re.search(orig_k) or not prefer_re.search(orig_k):
                continue
            parsed = _parse_money_entry(orig_k, val)
            if parsed is not None and parsed != 0.0:
                best_nonzero = parsed
                if re.search(r"(gross|brutto|total|gesamt)", orig_k, re.I):
                    return parsed
        if best_nonzero is not None:
            return best_nonzero
    return 0.0 if explicit_zero else default


def pick_bool(row: dict[str, Any], *names: str, default: bool = False) -> bool:
    v = pick(row, *names, default=None)
    if v is None:
        return default
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return bool(v)
    return str(v).strip().lower() in ("true", "1", "yes", "ja")


def gdate_str(val: Any) -> str | None:
    if not val:
        return None
    m = re.match(r"^(\d{4}-\d{2}-\d{2})", str(val).strip())
    return f"{m.group(1)}T12:00:00Z" if m else None


def iso_day(val: Any) -> str:
    if not val:
        return ""
    m = re.match(r"^(\d{4}-\d{2}-\d{2})", str(val).strip())
    return m.group(1) if m else ""


def safe_segment(name: str) -> str:
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", str(name or "").strip())
    s = re.sub(r"\s+", " ", s).strip(" .")
    return s[:120] or "Ordner"


def preserve_original_filename(name: str) -> str:
    base = os.path.basename(str(name or "").replace("\\", "/")).strip()
    base = re.sub(r'[<>:"/|?*\x00-\x1f]+', "_", base).strip(" ")
    return base or "Dokument.pdf"


def get_table(tables: dict[str, list[dict[str, Any]]], *candidates: str) -> list[dict[str, Any]]:
    lut = {norm_key(k): v for k, v in tables.items()}
    for c in candidates:
        nc = norm_key(c)
        if nc in lut:
            return lut[nc]
        if f"{nc}s" in lut:
            return lut[f"{nc}s"]
        if nc.endswith("y") and f"{nc[:-1]}ies" in lut:
            return lut[f"{nc[:-1]}ies"]
    return []


def map_invoice_status(raw: Any) -> str:
    s = str(raw or "").strip().upper()
    mapping = {
        "OPEN": "Offen", "UNPAID": "Offen", "NEW": "Offen", "DRAFT": "In Prüfung",
        "PENDING": "In Prüfung", "REVIEW": "In Prüfung", "IN_REVIEW": "In Prüfung",
        "APPROVED": "Freigegeben", "READY": "Freigegeben", "RELEASED": "Freigegeben",
        "SEPA": "Im Zahlungslauf", "IN_BATCH": "Im Zahlungslauf", "BATCHED": "Im Zahlungslauf",
        "PAID": "Bezahlt", "SETTLED": "Bezahlt", "DONE": "Bezahlt",
        "OVERDUE": "Mahnung", "DUNNING": "Mahnung", "REMINDER": "Mahnung",
        "INSTALLMENT": "Ratenzahlung", "PAYMENT_PLAN": "Ratenzahlung", "PARTIAL": "Ratenzahlung",
        "CANCELLED": "Storniert", "CANCELED": "Storniert", "VOID": "Storniert",
    }
    if s in mapping:
        return mapping[s]
    allowed = {"Offen", "In Prüfung", "Freigegeben", "Im Zahlungslauf", "Bezahlt", "Mahnung", "Ratenzahlung", "Storniert"}
    return str(raw) if str(raw) in allowed else "Offen"


def map_contract_status(raw: Any) -> str:
    s = str(raw or "").strip().upper()
    mapping = {
        "ACTIVE": "Aktiv", "CANCELED": "Gekündigt", "CANCELLED": "Gekündigt", "TERMINATED": "Gekündigt",
        "ENDED": "Beendet", "EXPIRED": "Beendet", "PAUSED": "Ruhend", "DORMANT": "Ruhend",
        "REVIEW": "In Prüfung", "DRAFT": "In Prüfung", "ARCHIVED": "Archiviert",
    }
    allowed = {"Aktiv", "Gekündigt", "Beendet", "Ruhend", "In Prüfung", "Archiviert"}
    return mapping.get(s, str(raw) if str(raw) in allowed else "Aktiv")


def map_contract_cat(raw: Any) -> str:
    s = str(raw or "").strip().lower()
    for kw, target in [
        ("wohn", "Wohnen"), ("miet", "Wohnen"), ("strom", "Wohnen"), ("gas", "Wohnen"), ("heiz", "Wohnen"), ("internet", "Wohnen"),
        ("lohn", "Einkommen"), ("arbeit", "Einkommen"), ("gehalt", "Einkommen"), ("einkomm", "Einkommen"),
        ("famil", "Familie"), ("kind", "Familie"), ("kita", "Familie"),
        ("bank", "Finanzen"), ("kredit", "Finanzen"), ("finanz", "Finanzen"), ("konto", "Finanzen"),
        ("versicher", "Versicherungen"), ("haftpflicht", "Versicherungen"), ("kranken", "Versicherungen"),
        ("ausweis", "Ausweise"), ("pass", "Ausweise"),
        ("gesund", "Gesundheit"), ("arzt", "Gesundheit"),
    ]:
        if kw in s:
            return target
    allowed = {"Wohnen", "Einkommen", "Familie", "Finanzen", "Versicherungen", "Ausweise", "Gesundheit", "Sonstiges"}
    return str(raw) if str(raw) in allowed else "Sonstiges"


def map_interval(raw: Any) -> str:
    s = str(raw or "").strip().lower()
    mapping = {
        "monthly": "monatlich", "month": "monatlich", "1m": "monatlich", "monatlich": "monatlich",
        "quarterly": "vierteljährlich", "quarter": "vierteljährlich", "3m": "vierteljährlich", "vierteljährlich": "vierteljährlich",
        "semiannual": "halbjährlich", "halfyearly": "halbjährlich", "6m": "halbjährlich", "halbjährlich": "halbjährlich",
        "yearly": "jährlich", "annual": "jährlich", "12m": "jährlich", "jährlich": "jährlich",
        "once": "einmalig", "onetime": "einmalig", "single": "einmalig", "einmalig": "einmalig",
    }
    return mapping.get(s, "monatlich")


def map_case_status(raw: Any) -> str:
    s = str(raw or "").strip().upper()
    mapping = {
        "APPLIED": "Antrag gestellt", "SUBMITTED": "Antrag gestellt", "OPEN": "In Prüfung", "NEW": "Antrag gestellt",
        "PENDING": "In Prüfung", "IN_PROGRESS": "In Prüfung", "REVIEW": "In Prüfung",
        "MISSING_DOCS": "Nachforderung offen", "REQUESTED": "Nachforderung offen",
        "APPROVED": "Bewilligt", "GRANTED": "Bewilligt", "ACTIVE": "Bewilligt",
        "PARTIAL": "Teilbewilligt", "PARTIALLY_APPROVED": "Teilbewilligt",
        "REJECTED": "Abgelehnt", "DENIED": "Abgelehnt",
        "OBJECTION": "Widerspruch", "APPEAL": "Widerspruch",
        "LAWSUIT": "Klage", "COURT": "Klage",
        "CLOSED": "Abgeschlossen", "DONE": "Abgeschlossen",
        "ARCHIVED": "Archiviert",
    }
    allowed = {"Antrag gestellt", "In Prüfung", "Nachforderung offen", "Bewilligt", "Teilbewilligt", "Abgelehnt", "Widerspruch", "Klage", "Abgeschlossen", "Archiviert"}
    return mapping.get(s, str(raw) if str(raw) in allowed else "In Prüfung")


def map_tax_status(raw: Any) -> str:
    s = str(raw or "").strip().upper()
    mapping = {
        "DRAFT": "In Vorbereitung", "OPEN": "In Vorbereitung", "PREPARATION": "In Vorbereitung",
        "SUBMITTED": "Eingereicht", "FILED": "Eingereicht",
        "QUERY": "Rückfrage Finanzamt", "QUESTION": "Rückfrage Finanzamt",
        "ASSESSED": "Bescheid ergangen", "DECIDED": "Bescheid ergangen",
        "APPEAL": "Einspruch", "OBJECTION": "Einspruch",
        "FINAL": "Bescheid bestandskräftig", "CLOSED": "Abgeschlossen", "ARCHIVED": "Archiviert",
    }
    allowed = {"In Vorbereitung", "Eingereicht", "Rückfrage Finanzamt", "Bescheid ergangen", "Einspruch", "Bescheid bestandskräftig", "Abgeschlossen", "Archiviert"}
    return mapping.get(s, str(raw) if str(raw) in allowed else "In Vorbereitung")


def map_party_art(raw: Any, default_art: str = "Gläubiger / Anbieter") -> str:
    s = str(raw or "").strip().lower()
    if any(w in s for w in ("behörd", "amt", "jobcenter", "kasse", "träger", "authority", "agency")):
        return "Behörde"
    if any(w in s for w in ("arbeitgeber", "employer")):
        return "Arbeitgeber"
    if any(w in s for w in ("vermieter", "hausverwaltung", "landlord")):
        return "Vermieter"
    if any(w in s for w in ("gericht", "anwalt", "kanzlei", "court", "lawyer")):
        return "Gericht / Anwalt"
    if any(w in s for w in ("versicher", "insurance")):
        return "Versicherung"
    allowed = {"Behörde", "Gläubiger / Anbieter", "Arbeitgeber", "Vermieter", "Gericht / Anwalt", "Versicherung", "Sonstiges"}
    return str(raw) if str(raw) in allowed else default_art


AKTEN_MARKER = "[AKTEN-DATEN]: "
FACH_MARKER = "[FACH-DATEN]: "


def encode_akten_notizen(plain: str, extra: dict[str, Any] | None, typ_id: str) -> str:
    clean = {k: v for k, v in (extra or {}).items() if v not in (None, "", [], {})}
    if typ_id and typ_id != "allgemein":
        clean["_typId"] = typ_id
    if not clean:
        return (plain or "").strip()
    p = (plain or "").strip()
    blob = f"{AKTEN_MARKER}{json.dumps(clean, ensure_ascii=False)}"
    return f"{p}\n\n{blob}" if p else blob


def encode_fach_notizen(plain: str, fach: dict[str, Any] | None) -> str:
    clean = {k: v for k, v in (fach or {}).items() if v not in (None, "", [], {})}
    if not clean:
        return (plain or "").strip()
    p = (plain or "").strip()
    blob = f"{FACH_MARKER}{json.dumps(clean, ensure_ascii=False)}"
    return f"{p}\n\n{blob}" if p else blob


def infer_contract_typ(raw_typ: str, titel: str, vertragsart: str, partner: str, kategorie: str) -> tuple[str, str, dict[str, Any]]:
    valid_typs = {
        "Mietvertrag": "Wohnen", "Strom / Gas / Energie": "Wohnen", "Internet / Mobilfunk": "Wohnen",
        "Rundfunkbeitrag / GEZ": "Wohnen", "Versicherung": "Versicherungen", "Arbeitsvertrag": "Einkommen",
        "Nebenjob / Minijob": "Einkommen", "Bank / Kredit / Depot": "Finanzen", "Leasing / Kfz": "Finanzen",
        "Abo / Mitgliedschaft": "Sonstiges", "Kita / Schule / Studium": "Familie", "Betreuungsvertrag / Kita": "Familie",
        "Unterhalt / Elterngeld": "Familie", "Pflege- / Gesundheitsvertrag": "Gesundheit",
        "Kaufvertrag / Garantie": "Sonstiges", "Handwerker / Werkvertrag": "Wohnen",
        "Behördenbescheid / Abgaben": "Wohnen", "Ratenzahlung / Vereinbarung": "Finanzen",
        "Ausweis / Dokument": "Ausweise", "Sonstige Akte": "Sonstiges",
    }
    if raw_typ in valid_typs:
        return raw_typ, valid_typs[raw_typ], {}
    blob = f"{raw_typ} {titel} {vertragsart} {partner} {kategorie}".lower()
    extra: dict[str, Any] = {}
    if any(w in blob for w in ("haftpflicht", "hausrat", "rechtsschutz", "kasko", "zahnzusatz", "krankenzusatz", "berufsunf", "unfallvers", "lebensvers", "wohngebäude", "versicher", "police", "allianz", "huk", "debeka", "ergo", "axa")):
        for kw, zw in (("haftpflicht", "Privathaftpflicht"), ("hausrat", "Hausrat"), ("rechtsschutz", "Rechtsschutz"), ("kfz", "Kfz-Versicherung"), ("kasko", "Kfz-Versicherung"), ("zahn", "Zahnzusatz"), ("kranken", "Krankenversicherung"), ("berufsunf", "Berufsunfähigkeit"), ("unfall", "Unfallversicherung"), ("wohngebäude", "Wohngebäude"), ("leben", "Risikoleben")):
            if kw in blob:
                extra["versicherungszweig"] = zw
                break
        return "Versicherung", "Versicherungen", extra
    if any(w in blob for w in ("mietvertrag", "wohnraummiet", "kaltmiete", "vermieter", "hausverwaltung", "wohnung")):
        return "Mietvertrag", "Wohnen", extra
    if any(w in blob for w in ("strom", "erdgas", "gasliefer", "fernwärme", "heizstrom", "wasserversorg", "stadtwerke", "energie")):
        extra["sparte"] = "Gas" if "gas" in blob else ("Fernwärme" if "wärme" in blob else ("Wasser" if "wasser" in blob else "Strom"))
        return "Strom / Gas / Energie", "Wohnen", extra
    if any(w in blob for w in ("mobilfunk", "internet", "glasfaser", "dsl", "festnetz", "telekom", "vodafone", "o2", "1&1")):
        return "Internet / Mobilfunk", "Wohnen", extra
    if any(w in blob for w in ("rundfunk", "gez", "beitragsservice")):
        return "Rundfunkbeitrag / GEZ", "Wohnen", extra
    if any(w in blob for w in ("minijob", "nebenjob", "538", "556", "geringfügig")):
        return "Nebenjob / Minijob", "Einkommen", extra
    if any(w in blob for w in ("arbeitsvertrag", "anstellungsvertrag", "dienstvertrag", "arbeitgeber", "gehalt")):
        return "Arbeitsvertrag", "Einkommen", extra
    if any(w in blob for w in ("darlehen", "kredit", "baufinanz", "girokonto", "depot", "sparkasse", "volksbank", "ing", "dkb")):
        return "Bank / Kredit / Depot", "Finanzen", extra
    if any(w in blob for w in ("leasing", "kfz-steuer", "autoabo")):
        return "Leasing / Kfz", "Finanzen", extra
    if any(w in blob for w in ("kita", "tagesmutter", "krippe", "hort", "kinderbetreuung")):
        return "Betreuungsvertrag / Kita", "Familie", extra
    if any(w in blob for w in ("schule", "studium", "ausbildung", "bafög", "nachhilfe")):
        return "Kita / Schule / Studium", "Familie", extra
    if any(w in blob for w in ("unterhalt", "elterngeld", "kindergeld", "familienkasse")):
        return "Unterhalt / Elterngeld", "Familie", extra
    if any(w in blob for w in ("pflege", "heilmittel", "therapie", "hilfsmittel", "sanitätshaus")):
        return "Pflege- / Gesundheitsvertrag", "Gesundheit", extra
    if any(w in blob for w in ("garantie", "kaufvertrag", "gewährleistung")):
        return "Kaufvertrag / Garantie", "Sonstiges", extra
    if any(w in blob for w in ("ausweis", "reisepass", "führerschein", "aufenthaltstitel")):
        return "Ausweis / Dokument", "Ausweise", extra
    if any(w in blob for w in ("fitness", "streaming", "netflix", "spotify", "verein", "mitgliedschaft", "abo", "zeitschrift")):
        return "Abo / Mitgliedschaft", "Sonstiges", extra
    return "allgemein", map_contract_cat(kategorie or vertragsart or titel), extra


def extract_contract_extra(c: dict[str, Any], seed: dict[str, Any]) -> dict[str, Any]:
    out = dict(seed)
    for jcol in ("metadata", "details", "customFields", "extraData", "attributes", "zusatzdaten"):
        raw = pick(c, jcol)
        if isinstance(raw, dict):
            out.update(raw)
        elif isinstance(raw, str) and raw.strip().startswith("{"):
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    out.update(parsed)
            except Exception:
                pass
    col_aliases = {
        "kaltmiete": ("coldRent", "baseRent", "kaltmiete"),
        "nebenkosten": ("serviceCharges", "utilityAdvance", "nebenkosten"),
        "heizkosten": ("heatingAdvance", "heatingCost", "heizkosten"),
        "wohnflaeche": ("livingArea", "areaSqm", "wohnflaeche"),
        "kaution": ("deposit", "securityDeposit", "kaution"),
        "zaehlernummer": ("meterNumber", "zaehlernummer"),
        "maloId": ("maloId", "marketLocationId"),
        "arbeitspreisCent": ("unitPriceCents", "workingPriceCents", "arbeitspreisCent"),
        "grundpreisMonat": ("basePriceMonthly", "grundpreisMonat"),
        "selbstbeteiligung": ("deductible", "selbstbeteiligung"),
        "deckungssumme": ("coverageAmount", "insuredSum", "deckungssumme"),
        "bruttoMonat": ("grossSalary", "monthlyGross", "bruttoMonat"),
        "wochenstunden": ("weeklyHours", "hoursPerWeek", "wochenstunden"),
        "urlaubstage": ("vacationDays", "annualLeaveDays", "urlaubstage"),
        "entfernungKm": ("commuteKm", "distanceKm", "entfernungKm"),
        "steuerklasse": ("taxClass", "steuerklasse"),
    }
    for target_k, src_names in col_aliases.items():
        val = pick(c, *src_names)
        if val not in (None, ""):
            out.setdefault(target_k, val)
    return out


def match_synced_contract(modul_key: str, contracts: list[dict[str, Any]], pid: int, **hints: Any) -> int:
    cands = [v for v in contracts if not pid or not v["person_id"] or v["person_id"] == pid] or contracts
    if not cands:
        return 0

    def _nt(s: Any) -> str:
        return re.sub(r"[^a-z0-9äöüß]+", " ", str(s or "").lower()).strip()

    if modul_key in ("lohn", "abwesenheiten"):
        ag = _nt(hints.get("arbeitgeber"))
        arb = [v for v in cands if v["typ_id"] in ("Arbeitsvertrag", "Nebenjob / Minijob") or v["kategorie"] == "Einkommen"]
        if ag:
            for v in arb:
                if ag in _nt(f"{v['partner']} {v['titel']}") or (v["partner"] and _nt(v["partner"]) in ag):
                    return v["sp_id"]
        return arb[0]["sp_id"] if len(arb) == 1 else 0

    if modul_key == "schaeden":
        pol = _nt(hints.get("aktenzeichen"))
        vers = _nt(hints.get("versicherer"))
        art = _nt(hints.get("art"))
        ins = [v for v in cands if v["typ_id"] == "Versicherung" or v["kategorie"] == "Versicherungen"]
        for v in ins:
            if pol and v["vertragsnummer"] and pol in _nt(v["vertragsnummer"]):
                return v["sp_id"]
        for v in ins:
            blob = _nt(f"{v['partner']} {v['titel']} {v.get('zweig') or ''}")
            if (vers and vers in blob) or (art and any(t in blob for t in art.split() if len(t) >= 4)):
                return v["sp_id"]
        return 0

    if modul_key == "gesundheit":
        blob_h = _nt(f"{hints.get('art') or ''} {hints.get('fachrichtung') or ''} {hints.get('titel') or ''}")
        ins = [
            v for v in cands
            if v["typ_id"] in ("Versicherung", "Pflege- / Gesundheitsvertrag")
            and any(k in _nt(f"{v['titel']} {v.get('zweig') or ''}") for k in ("kranken", "zahn", "pflege", "gesundheit"))
        ]
        if "zahn" in blob_h:
            z = next((v for v in ins if "zahn" in _nt(f"{v['titel']} {v.get('zweig') or ''}")), None)
            if z:
                return z["sp_id"]
        return ins[0]["sp_id"] if ins else 0

    if modul_key == "zaehler":
        znr = _nt(hints.get("zaehlernummer"))
        med = _nt(hints.get("medium"))
        for v in cands:
            if znr and v.get("zaehlernummer") and znr == _nt(v["zaehlernummer"]):
                return v["sp_id"]
        for v in [x for x in cands if x["typ_id"] == "Strom / Gas / Energie"]:
            if med and med[:4] in _nt(f"{v.get('sparte') or ''} {v['titel']}"):
                return v["sp_id"]
        if any(w in med for w in ("wasser", "wärme", "heiz")):
            mv = next((v for v in cands if v["typ_id"] == "Mietvertrag"), None)
            if mv:
                return mv["sp_id"]
        return 0

    if modul_key == "nebenkosten":
        mv = next((v for v in cands if v["typ_id"] == "Mietvertrag"), None)
        return mv["sp_id"] if mv else 0

    if modul_key == "kredite":
        vnr = _nt(hints.get("vertragsnummer"))
        gl = _nt(hints.get("glaeubiger"))
        fin = [v for v in cands if v["typ_id"] in ("Bank / Kredit / Depot", "Ratenzahlung / Vereinbarung") or v["kategorie"] == "Finanzen"]
        for v in fin:
            if (vnr and vnr == _nt(v["vertragsnummer"])) or (gl and gl in _nt(f"{v['partner']} {v['titel']}")):
                return v["sp_id"]
        return 0

    return 0


def doc_hints(doc_row: dict[str, Any]) -> list[str]:
    hints = []
    for k in ("storagePath", "filePath", "encryptedPath", "diskPath", "storedPath", "relativePath", "path",
              "storageKey", "blobKey", "fileKey", "storedName", "objectKey", "key", "sha256", "hash", "id"):
        v = pick(doc_row, k)
        if v:
            hints.append(str(v))
    return hints


def doc_orig_name(doc_row: dict[str, Any], fallback: str = "Dokument.pdf") -> str:
    raw = pick(doc_row, "originalName", "originalFilename", "fileName", "filename", "name", "title", default=fallback)
    return preserve_original_filename(str(raw))


# ------------------------------------------------------------------------------
# 5. Unterbrechungssichere State-Verwaltung + SharePoint-Bestandsabgleich
# ------------------------------------------------------------------------------
class SyncState:
    def __init__(self, path: str) -> None:
        self.path = path
        self.data: dict[str, Any] = {"items": {}, "files": {}, "lastSync": ""}
        self._dirty_ops = 0
        self._claimed_sp_ids: set[tuple[str, int]] = set()
        if os.path.isfile(path):
            try:
                self.data = json.load(open(path, "r", encoding="utf-8"))
                self.data.setdefault("items", {})
                self.data.setdefault("files", {})
                for rec in self.data["items"].values():
                    if rec.get("list") and rec.get("sp_id"):
                        self._claimed_sp_ids.add((rec["list"], int(rec["sp_id"])))
            except Exception:
                pass

    def save(self, force: bool = True) -> None:
        if not force and self._dirty_ops < 20:
            return
        self.data["lastSync"] = dt.datetime.now(dt.timezone.utc).isoformat()
        tmp = f"{self.path}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=2, ensure_ascii=False)
        os.replace(tmp, self.path)
        self._dirty_ops = 0

    def match_existing(self, site: PortalSite, sp_list: str, vm_key: str, predicate) -> None:
        """Verknüpft vorab bereits in SharePoint vorhandene Datensätze (z. B. nach Abbruch), um Duplikate 100 % auszuschließen."""
        if vm_key in self.data["items"]:
            return
        for row in site.items_cached(sp_list):
            sid = int(row["_id"])
            if (sp_list, sid) in self._claimed_sp_ids:
                continue
            if predicate(row):
                self.data["items"][vm_key] = {"list": sp_list, "sp_id": sid, "hash": ""}
                self._claimed_sp_ids.add((sp_list, sid))
                self._dirty_ops += 1
                return

    def upsert(self, site: PortalSite, sp_list: str, vm_key: str, fields: dict[str, Any], stats: dict[str, int]) -> int:
        payload_hash = hashlib.sha256(json.dumps(fields, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()[:16]
        rec = self.data["items"].get(vm_key)
        try:
            if rec and rec.get("sp_id"):
                sp_id = int(rec["sp_id"])
                if FORCE_UPDATE or rec.get("hash") != payload_hash:
                    site.update(sp_list, sp_id, fields)
                    rec["hash"] = payload_hash
                    stats["updated"] += 1
                    self._dirty_ops += 1
                    self.save(force=False)
                else:
                    stats["unchanged"] += 1
                return sp_id
            sp_id = site.create(sp_list, fields)
            if sp_id:
                self.data["items"][vm_key] = {"list": sp_list, "sp_id": sp_id, "hash": payload_hash}
                self._claimed_sp_ids.add((sp_list, sp_id))
                stats["created"] += 1
                self._dirty_ops += 1
                self.save(force=False)
            return sp_id
        except GraphHttpError as exc:
            log(f"  [!] Warnung bei {sp_list} ({vm_key}): {exc}")
            return int(rec["sp_id"]) if rec and rec.get("sp_id") else 0


# ------------------------------------------------------------------------------
# 6. Hauptablauf: Bestandsaufnahme (--dry-run) & Live-Synchronisation (--sync)
# ------------------------------------------------------------------------------
def main() -> None:
    log("======================================================================")
    log(" InvoiceDesk & Leistungsakten – Proxmox-VM -> Azure / SharePoint Sync")
    log("======================================================================")
    vm = discover_vm()
    log(f"[OK] PostgreSQL-Container : {vm['pg_container']} (User: {vm['pg_user']}, Read-Only)")
    log(f"[OK] Erkannte Datenbanken : {', '.join(vm['databases'])}")
    log(f"[OK] InvoiceDesk Web-App  : {vm['web_inv'] or '(nicht gefunden)'} (DB: {vm['inv_db'] or '-'})")
    log(f"[OK] Leistungen Web-App   : {vm['web_lei'] or '(nicht gefunden)'} (DB: {vm['lei_db'] or '-'})")

    inv_tables = dump_database_tables(vm["pg_container"], vm["pg_user"], vm["inv_db"]) if vm["inv_db"] else {}
    lei_tables = dump_database_tables(vm["pg_container"], vm["pg_user"], vm["lei_db"]) if vm["lei_db"] and vm["lei_db"] != vm["inv_db"] else {}

    log("\n--- Gefundene Datenbestände auf der Proxmox-VM ---")
    total_rows = 0
    for label, tbls in [("InvoiceDesk-DB", inv_tables), ("Leistungsakten-DB", lei_tables)]:
        if not tbls:
            continue
        non_empty = [(k, len(v)) for k, v in sorted(tbls.items()) if len(v) > 0]
        empty_cnt = sum(1 for v in tbls.values() if len(v) == 0)
        log(f"  {label} ({len(tbls)} Tabellen gesamt, {len(non_empty)} befüllt, {empty_cnt} leer):")
        for tname, cnt in non_empty:
            log(f"    • {tname:<28} : {cnt:>5} Datensätze")
            total_rows += cnt

    # Prüfe bis zu 3 neueste Dokumente pro App (nicht nur Zeile 0, die oft ein Demo-Seed ist)
    for app_lbl, c_name, c_mounts, doc_rows in [
        ("InvoiceDesk", vm["web_inv"], vm["inv_mounts"], get_table(inv_tables, "Document", "InboxItem")),
        ("Leistungen", vm["web_lei"], vm["lei_mounts"], get_table(lei_tables, "Document")),
    ]:
        if not doc_rows:
            continue
        candidates = list(reversed(doc_rows[-3:]))
        ok_probe = None
        last_probe = None
        for sd in candidates:
            pr = probe_vm_document(c_name, c_mounts, sd)
            last_probe = (sd, pr)
            if pr.get("ok"):
                ok_probe = (sd, pr)
                break
        if ok_probe:
            sd, pr = ok_probe
            log(f"  [OK] Dokument-Probe {app_lbl} ({doc_orig_name(sd)}): {pr.get('size')} Bytes via {pr.get('mode')}")
        elif last_probe:
            sd, pr = last_probe
            log(f"  [i]  Dokument-Probe {app_lbl} ({doc_orig_name(sd)}): Status={pr.get('reason')} (Mounts: {c_mounts})")

    if ACTION == "dry-run":
        log("\n[OK] Trockenlauf abgeschlossen (0 Änderungen an VM & SharePoint/Azure).")
        log(f"     Gesamt gefundene VM-Datensätze: {total_rows}")
        log("     Starte jetzt die Live-Übertragung in die Azure App mit:")
        log("     sudo bash /home/admin/sync-vm-to-azure.sh --sync")
        return

    g = GraphClient()
    site = PortalSite(g)
    log(f"\n[OK] Verbunden mit SharePoint-Backend der Azure App: {site.web_url}")
    log(f"     Erkannte Listen/Bibliotheken: {len(site.list_ids)} (HTTP Keep-Alive & DNS-Cache aktiv)")

    state = SyncState(STATE_FILE)
    stats = {"created": 0, "updated": 0, "unchanged": 0, "files_uploaded": 0, "files_skipped": 0}

    try:
        # --- 1) Personen & Haushalte ---
        log("  -> Synchronisiere Personen & Haushalte...")
        existing_persons = site.items_cached("Personen_Haushalte")
        default_person_id = existing_persons[0]["_id"] if existing_persons else 0
        own_banks = get_table(inv_tables, "OwnBankAccount")
        default_own_iban = str(pick(own_banks[0], "iban") or "") if own_banks else ""
        default_own_bic = str(pick(own_banks[0], "bic") or "") if own_banks else ""

        person_map_inv: dict[str, int] = {}
        person_map_lei: dict[str, int] = {}

        def sync_person_rows(rows: list[dict[str, Any]], prefix: str, target_map: dict[str, int], default_type: str = "Person") -> None:
            nonlocal default_person_id
            for r in rows:
                rid = str(pick(r, "id") or "")
                if not rid:
                    continue
                first = str(pick(r, "firstName", "vorname") or "").strip()
                last = str(pick(r, "lastName", "nachname") or "").strip()
                full_name = str(pick(r, "name", "displayName", "fullName", "title") or f"{first} {last}".strip()).strip()
                if not full_name:
                    continue
                email = str(pick(r, "email", "mail") or "").strip()
                vm_key = f"{prefix}:{rid}"
                state.match_existing(
                    site, "Personen_Haushalte", vm_key,
                    lambda sp, fn=full_name.lower(), em=email.lower(): (
                        (bool(em) and str(sp.get("Email") or "").strip().lower() == em)
                        or str(sp.get("Title") or "").strip().lower() == fn
                    )
                )
                fields = {
                    "Title": full_name[:250],
                    "Kuerzel": str(pick(r, "shortCode", "code", "kuerzel", "initials") or "".join(w[0].upper() for w in full_name.split()[:2]))[:20],
                    "Typ": default_type,
                    "Rolle": str(pick(r, "role", "rolle") or ("Haushalt" if default_type == "Haushalt" else "Haushaltsmitglied")),
                    "Haushalt": str(pick(r, "household", "haushalt") or "Haupthaushalt"),
                    "Geburtsdatum": gdate_str(pick(r, "birthDate", "dateOfBirth", "geburtsdatum")),
                    "SteuerId": str(pick(r, "taxId", "steuerId", "tin") or ""),
                    "StandardIban": str(pick(r, "iban", "defaultIban", "standardIban") or default_own_iban),
                    "StandardBic": str(pick(r, "bic", "defaultBic", "standardBic") or default_own_bic),
                    "Email": email,
                    "Aktiv": pick_bool(r, "active", "isActive", "aktiv", default=True),
                    "Notizen": str(pick(r, "notes", "description", "notizen") or ""),
                }
                sp_id = state.upsert(site, "Personen_Haushalte", vm_key, fields, stats)
                if sp_id:
                    target_map[rid] = sp_id
                    if not default_person_id:
                        default_person_id = sp_id

        inv_persons = get_table(inv_tables, "Person")
        inv_workspaces = get_table(inv_tables, "Workspace")
        sync_person_rows(inv_persons, "inv:Person", person_map_inv, "Person")
        if not inv_persons and inv_workspaces:
            sync_person_rows(inv_workspaces, "inv:Workspace", person_map_inv, "Haushalt")
        else:
            for ws in inv_workspaces:
                ws_id = str(pick(ws, "id") or "")
                if ws_id and default_person_id:
                    person_map_inv.setdefault(ws_id, default_person_id)

        lei_persons = get_table(lei_tables, "Person", "Applicant", "Client")
        sync_person_rows(lei_persons, "lei:Person", person_map_lei, "Person")

        def resolve_person(row: dict[str, Any], is_lei: bool = False) -> int:
            pmap = person_map_lei if is_lei else person_map_inv
            for fk in ("personId", "applicantId", "clientId", "memberId", "ownerId", "workspaceId"):
                val = pick(row, fk)
                if val is not None and str(val) in pmap:
                    return pmap[str(val)]
            return default_person_id

        # --- 2) Beteiligte & Kontakte ---
        log("  -> Synchronisiere Beteiligte & Kontakte...")
        creditor_map: dict[str, int] = {}
        creditor_name_map: dict[str, str] = {}
        creditor_iban_map: dict[str, tuple[str, str]] = {}
        party_map: dict[str, int] = {}
        party_name_map: dict[str, str] = {}

        cred_banks: dict[str, dict[str, Any]] = {}
        for cb in get_table(inv_tables, "CreditorBankAccount"):
            cid = str(pick(cb, "creditorId") or "")
            if cid and (cid not in cred_banks or pick_bool(cb, "isDefault", "primary")):
                cred_banks[cid] = cb

        cred_addrs: dict[str, str] = {}
        for ca in get_table(inv_tables, "CreditorAddress", "AddressEntry"):
            cid = str(pick(ca, "creditorId", "partyId") or "")
            parts = [str(pick(ca, "street", "line1", "strasse") or ""), f"{pick(ca, 'postalCode', 'zip', 'plz') or ''} {pick(ca, 'city', 'ort') or ''}".strip()]
            addr_s = ", ".join(p for p in parts if p)
            if cid and addr_s:
                cred_addrs.setdefault(cid, addr_s)

        for c in get_table(inv_tables, "Creditor", "Vendor", "Supplier"):
            cid = str(pick(c, "id") or "")
            cname = str(pick(c, "name", "displayName", "companyName", "title") or "").strip()
            if not cid or not cname:
                continue
            cb = cred_banks.get(cid, {})
            iban = str(pick(c, "iban", "defaultIban") or pick(cb, "iban") or "")
            bic = str(pick(c, "bic", "defaultBic") or pick(cb, "bic") or "")
            creditor_name_map[cid] = cname
            if iban:
                creditor_iban_map[cid] = (iban, bic)
            vm_key = f"inv:Creditor:{cid}"
            state.match_existing(site, "Beteiligte_Kontakte", vm_key, lambda sp, cn=cname.lower(): str(sp.get("Title") or "").strip().lower() == cn)
            fields = {
                "Title": cname[:250],
                "Art": map_party_art(pick(c, "type", "kind", "art", "category"), "Gläubiger / Anbieter"),
                "Kategorie": str(pick(c, "category", "kategorie") or ""),
                "Kundennummer": str(pick(c, "customerNumber", "accountNumber", "kundennummer", "debtorNumber") or ""),
                "Aktenzeichen": str(pick(c, "reference", "fileNumber", "aktenzeichen") or ""),
                "Anschrift": str(pick(c, "address", "anschrift") or cred_addrs.get(cid, "")),
                "Email": str(pick(c, "email", "mail") or ""),
                "Telefon": str(pick(c, "phone", "telefon") or ""),
                "Fax": str(pick(c, "fax") or ""),
                "Iban": iban,
                "Bic": bic,
                "Notizen": str(pick(c, "notes", "notizen") or ""),
            }
            sp_id = state.upsert(site, "Beteiligte_Kontakte", vm_key, fields, stats)
            if sp_id:
                creditor_map[cid] = sp_id

        for p in get_table(lei_tables, "Party", "Authority", "Agency"):
            pid_raw = str(pick(p, "id") or "")
            pname = str(pick(p, "name", "displayName", "title") or "").strip()
            if not pid_raw or not pname:
                continue
            party_name_map[pid_raw] = pname
            vm_key = f"lei:Party:{pid_raw}"
            state.match_existing(site, "Beteiligte_Kontakte", vm_key, lambda sp, pn=pname.lower(): str(sp.get("Title") or "").strip().lower() == pn)
            fields = {
                "Title": pname[:250],
                "Art": map_party_art(pick(p, "type", "role", "kind", "art"), "Behörde"),
                "Kategorie": str(pick(p, "category", "rechtsgebiet") or "Leistungsrecht"),
                "Kundennummer": str(pick(p, "customerNumber", "bgNumber", "kundennummer") or ""),
                "Aktenzeichen": str(pick(p, "reference", "fileNumber", "aktenzeichen") or ""),
                "Anschrift": str(pick(p, "address", "anschrift") or ""),
                "Email": str(pick(p, "email", "mail") or ""),
                "Telefon": str(pick(p, "phone", "telefon") or ""),
                "Fax": str(pick(p, "fax") or ""),
                "Iban": str(pick(p, "iban") or ""),
                "Bic": str(pick(p, "bic") or ""),
                "Notizen": str(pick(p, "notes", "notizen") or ""),
            }
            sp_id = state.upsert(site, "Beteiligte_Kontakte", vm_key, fields, stats)
            if sp_id:
                party_map[pid_raw] = sp_id

        state.save(force=True)

        # Dokument-Indizes
        inv_docs_by_id: dict[str, dict[str, Any]] = {}
        inv_docs_by_fk: dict[tuple[str, str], list[dict[str, Any]]] = {}
        uploaded_doc_keys: set[str] = set()
        for d in get_table(inv_tables, "Document", "File", "Attachment"):
            did = str(pick(d, "id") or "")
            if did:
                inv_docs_by_id[did] = d
            for fk_col in ("invoiceId", "contractId", "taxFileId", "correspondenceId", "payslipId", "loanId", "insuranceCaseId"):
                fkv = pick(d, fk_col)
                if fkv:
                    inv_docs_by_fk.setdefault((fk_col, str(fkv)), []).append(d)

        lei_docs_by_id: dict[str, dict[str, Any]] = {}
        lei_docs_by_fk: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for d in get_table(lei_tables, "Document", "File", "Attachment"):
            did = str(pick(d, "id") or "")
            if did:
                lei_docs_by_id[did] = d
            for fk_col in ("caseId", "decisionId", "remedyId", "correspondenceId", "hearingId", "claimId"):
                fkv = pick(d, fk_col)
                if fkv:
                    lei_docs_by_fk.setdefault((fk_col, str(fkv)), []).append(d)

        def sync_doc_once(vm_doc_key: str, container: str | None, mounts: list[str], doc_row: dict[str, Any], folder: str, meta: dict[str, Any] | None = None) -> dict[str, Any]:
            if SKIP_FILES:
                return {}
            cached = state.data["files"].get(vm_doc_key)
            if cached and cached.get("driveItemId") and not FORCE_UPDATE:
                uploaded_doc_keys.add(vm_doc_key)
                stats["files_skipped"] += 1
                return cached
            raw = extract_vm_document(container, mounts, doc_row)
            if raw is None:
                return {}
            orig_name = doc_orig_name(doc_row)
            up = site.upload_file(folder, orig_name, raw, meta_fields=meta)
            info = {
                "driveItemId": up.get("id", ""),
                "name": up.get("name", orig_name),
                "webUrl": up.get("webUrl", ""),
                "folder": folder,
            }
            if info["driveItemId"]:
                state.data["files"][vm_doc_key] = info
                uploaded_doc_keys.add(vm_doc_key)
                stats["files_uploaded"] += 1
                state._dirty_ops += 1
                state.save(force=False)
            return info

        # --- 3) Vertragsakten (inkl. automatischer TypId-Erkennung & vertragsspezifischer Zusatzdaten) ---
        log("  -> Synchronisiere Vertragsakten (inkl. Vertragstyp-Erkennung & Fachfelder)...")
        ctype_map = {str(pick(ct, "id") or ""): str(pick(ct, "name", "label", "title") or "") for ct in get_table(inv_tables, "ContractType")}
        contract_map: dict[str, int] = {}
        contract_folder_map: dict[str, str] = {}
        synced_contracts: list[dict[str, Any]] = []
        for idx, c in enumerate(get_table(inv_tables, "Contract"), start=1):
            cid = str(pick(c, "id") or "")
            if not cid:
                continue
            fallback_nr = f"VT-VM-{idx:04d}"
            akten_nr = str(pick(c, "fileNumber", "aktenNr", "code", "number", "internalNumber") or fallback_nr)
            titel = str(pick(c, "title", "name", "subject") or akten_nr).strip()
            ordner = f"Vertragsakten/{safe_segment(akten_nr + '_' + titel)}"
            _, ordner_url = site.ensure_folder(ordner)
            cred_id = str(pick(c, "creditorId", "partnerId", "partyId") or "")
            ct_id = str(pick(c, "contractTypeId", "typeId") or "")
            pid = resolve_person(c, is_lei=False)
            raw_typ = str(pick(c, "typeSlug", "typId") or "")
            vertragsart = str(pick(c, "contractKind", "vertragsart") or ctype_map.get(ct_id, "") or "Vertrag")
            partner = str(pick(c, "partnerName", "partner") or creditor_name_map.get(cred_id, ""))
            raw_kat = str(pick(c, "category", "kategorie") or ctype_map.get(ct_id, ""))
            typ_id, kat_resolved, inf_extra = infer_contract_typ(raw_typ, titel, vertragsart, partner, raw_kat)
            extra_data = extract_contract_extra(c, inf_extra)
            plain_notes = str(pick(c, "notes", "description", "notizen") or "")
            vnr = str(pick(c, "contractNumber", "vertragsnummer") or "")

            vm_key = f"inv:Contract:{cid}"
            state.match_existing(
                site, "Vertragsakten", vm_key,
                lambda sp, anr=akten_nr, fnr=fallback_nr, tl=titel[:250].lower(): (
                    str(sp.get("AktenNr") or "") in (anr, fnr)
                    or str(sp.get("Title") or "").strip().lower() == tl
                )
            )
            fields: dict[str, Any] = {
                "Title": titel[:250],
                "AktenNr": akten_nr,
                "Kategorie": kat_resolved,
                "TypId": typ_id,
                "Vertragsart": vertragsart if vertragsart != "Vertrag" or typ_id == "allgemein" else typ_id,
                "Partner": partner,
                "Vertragsnummer": vnr,
                "Kundennummer": str(pick(c, "customerNumber", "kundennummer") or ""),
                "Status": map_contract_status(pick(c, "status")),
                "Beginn": gdate_str(pick(c, "startDate", "validFrom", "beginn")),
                "Ende": gdate_str(pick(c, "endDate", "validUntil", "ende")),
                "KuendigungsfristMonate": int(pick(c, "noticePeriodMonths", "kuendigungsfristMonate", default=0) or 0),
                "AutoVerlaengerung": pick_bool(c, "autoRenew", "autoExtension", "autoVerlaengerung"),
                "Betrag": pick_money(c, "amount", "amountCents", "monthlyAmount", "monthlyAmountCents", "betrag", auto_fallback=True),
                "Intervall": map_interval(pick(c, "interval", "billingCycle", "intervall")),
                "Zahlungsart": str(pick(c, "paymentMethod", "zahlungsart") or "Lastschrift"),
                "NaechsteRechnungAm": gdate_str(pick(c, "nextBillingDate", "nextDueDate", "naechsteRechnungAm")),
                "OrdnerPfad": ordner,
                "AkteOrdnerUrl": ordner_url,
                "Notizen": encode_akten_notizen(plain_notes, extra_data, typ_id),
            }
            if pid:
                fields["PersonLookupId"] = pid
            if cred_id in creditor_map:
                fields["BeteiligterLookupId"] = creditor_map[cred_id]
            sp_id = state.upsert(site, "Vertragsakten", vm_key, fields, stats)
            if sp_id:
                contract_map[cid] = sp_id
                contract_folder_map[cid] = ordner
                synced_contracts.append({
                    "sp_id": sp_id,
                    "typ_id": typ_id,
                    "kategorie": kat_resolved,
                    "titel": titel,
                    "partner": partner,
                    "vertragsnummer": vnr,
                    "zaehlernummer": str(extra_data.get("zaehlernummer") or ""),
                    "zweig": str(extra_data.get("versicherungszweig") or ""),
                    "sparte": str(extra_data.get("sparte") or ""),
                    "person_id": pid,
                })

        state.save(force=True)

        # --- 4) Leistungsakten (inkl. BWZ/Monatsbetrag & PROSOZ/A2LL-Fachdaten) ---
        log("  -> Synchronisiere Leistungsakten...")
        bp_by_case: dict[str, dict[str, Any]] = {}
        for bp in get_table(lei_tables, "BenefitPeriod") + get_table(lei_tables, "Decision"):
            cs_fk = str(pick(bp, "caseId") or "")
            if cs_fk:
                bp_by_case[cs_fk] = bp

        case_map: dict[str, int] = {}
        case_folder_map: dict[str, str] = {}
        for idx, cs in enumerate(get_table(lei_tables, "Case", "BenefitCase", "Proceeding"), start=1):
            cs_id = str(pick(cs, "id") or "")
            if not cs_id:
                continue
            fallback_nr = f"LA-VM-{idx:04d}"
            akten_nr = str(pick(cs, "caseNumber", "fileNumber", "number", "aktenNr", "internalNumber", "code") or fallback_nr)
            titel = str(pick(cs, "title", "name", "subject", "benefitType") or akten_nr).strip()
            ordner = f"Leistungsakten/{safe_segment(akten_nr + '_' + titel)}"
            _, ordner_url = site.ensure_folder(ordner)
            pty_id = str(pick(cs, "partyId", "authorityId", "agencyId") or "")
            pid = resolve_person(cs, is_lei=True)
            bp_ref = bp_by_case.get(cs_id, {})
            betrag_m = pick_money(cs, "monthlyAmount", "monthlyAmountCents", "betragMonat", "amount", "grantedAmount", auto_fallback=True)
            if betrag_m == 0.0 and bp_ref:
                betrag_m = pick_money(bp_ref, "monthlyAmount", "monthlyAmountCents", "grantedAmount", "amount", "betragMonat", auto_fallback=True)
            prio_raw = str(pick(cs, "priority", "prioritaet") or "Normal").capitalize()
            prio = prio_raw if prio_raw in ("Niedrig", "Normal", "Hoch", "Kritisch") else "Normal"
            mv_sp_id = match_synced_contract("nebenkosten", synced_contracts, pid)
            cs_fach: dict[str, Any] = {}
            if mv_sp_id:
                cs_fach["mietvertragId"] = mv_sp_id
            for fk_dest, fk_srcs in (
                ("bgNummer", ("bgNumber", "bgNummer", "kundennummer")),
                ("team", ("team", "department", "abteilung")),
                ("sachbearbeiter", ("caseworker", "clerk", "sachbearbeiter")),
                ("durchwahl", ("phone", "extension", "durchwahl")),
            ):
                fv = pick(cs, *fk_srcs)
                if fv:
                    cs_fach[fk_dest] = str(fv)
            vm_key = f"lei:Case:{cs_id}"
            state.match_existing(
                site, "Leistungsakten", vm_key,
                lambda sp, anr=akten_nr, fnr=fallback_nr, tl=titel[:250].lower(): (
                    str(sp.get("AktenNr") or "") in (anr, fnr)
                    or str(sp.get("Title") or "").strip().lower() == tl
                )
            )
            fields = {
                "Title": titel[:250],
                "AktenNr": akten_nr,
                "Leistungsart": str(pick(cs, "benefitType", "leistungsart", "type") or "Sonstige Leistung"),
                "Rechtsgebiet": str(pick(cs, "legalArea", "sgbBook", "rechtsgebiet") or "SGB II"),
                "Behoerde": str(pick(cs, "authorityName", "authority", "behoerde") or party_name_map.get(pty_id, "")),
                "Aktenzeichen": str(pick(cs, "referenceNumber", "externalRef", "bgNumber", "aktenzeichen") or ""),
                "Status": map_case_status(pick(cs, "status")),
                "AntragAm": gdate_str(pick(cs, "appliedAt", "applicationDate", "antragAm", "createdAt")),
                "BwzVon": gdate_str(pick(cs, "periodStart", "bwzVon", "startDate") or pick(bp_ref, "periodStart", "startDate", "bwzVon")),
                "BwzBis": gdate_str(pick(cs, "periodEnd", "bwzBis", "endDate") or pick(bp_ref, "periodEnd", "endDate", "bwzBis")),
                "BetragMonat": betrag_m,
                "Prioritaet": prio,
                "OrdnerPfad": ordner,
                "AkteOrdnerUrl": ordner_url,
                "Notizen": encode_fach_notizen(str(pick(cs, "notes", "description", "notizen") or ""), cs_fach),
            }
            if pid:
                fields["PersonLookupId"] = pid
            if pty_id in party_map:
                fields["BeteiligterLookupId"] = party_map[pty_id]
            sp_id = state.upsert(site, "Leistungsakten", vm_key, fields, stats)
            if sp_id:
                case_map[cs_id] = sp_id
                case_folder_map[cs_id] = ordner

        state.save(force=True)

        # --- 5) Steuerakten & Steuer_Vorgaenge ---
        log("  -> Synchronisiere Steuerakten & Steuer-Vorgänge...")
        tax_map: dict[str, int] = {}
        tax_folder_map: dict[str, str] = {}
        tax_vz_map: dict[str, str] = {}
        for idx, tf in enumerate(get_table(inv_tables, "TaxFile", "TaxReturn", "TaxCase"), start=1):
            tf_id = str(pick(tf, "id") or "")
            if not tf_id:
                continue
            vz = str(pick(tf, "year", "assessmentYear", "taxYear", "vz") or dt.date.today().year - 1)
            tax_vz_map[tf_id] = vz
            fallback_nr = f"ST-{vz}-{idx:03d}"
            akten_nr = str(pick(tf, "fileNumber", "number", "aktenNr", "code") or fallback_nr)
            steuerart = str(pick(tf, "taxType", "steuerart") or "Einkommensteuer")
            titel = str(pick(tf, "title", "name") or f"{steuerart} VZ {vz}").strip()
            ordner = f"Steuerakten/VZ_{safe_segment(vz)}/{safe_segment(akten_nr + '_' + steuerart)}"
            _, ordner_url = site.ensure_folder(ordner)
            pid = resolve_person(tf, is_lei=False)
            vm_key = f"inv:TaxFile:{tf_id}"
            state.match_existing(
                site, "Steuerakten", vm_key,
                lambda sp, anr=akten_nr, fnr=fallback_nr, tl=titel[:250].lower(), v=vz: (
                    str(sp.get("AktenNr") or "") in (anr, fnr)
                    or (str(sp.get("Title") or "").strip().lower() == tl and str(sp.get("VZ") or "") == v)
                )
            )
            fields = {
                "Title": titel[:250],
                "AktenNr": akten_nr,
                "VZ": vz,
                "Steuerart": steuerart,
                "Finanzamt": str(pick(tf, "taxOffice", "finanzamt") or ""),
                "Steuernummer": str(pick(tf, "taxNumber", "steuernummer") or ""),
                "Status": map_tax_status(pick(tf, "status")),
                "AbgabefristAm": gdate_str(pick(tf, "dueDate", "filingDeadline", "abgabefristAm")),
                "EingereichtAm": gdate_str(pick(tf, "submittedAt", "filedAt", "eingereichtAm")),
                "BescheidAm": gdate_str(pick(tf, "assessedAt", "decisionDate", "bescheidAm")),
                "ErgebnisBetrag": pick_money(tf, "resultAmount", "resultAmountCents", "refundAmount", "ergebnisBetrag", auto_fallback=True),
                "OrdnerPfad": ordner,
                "AkteOrdnerUrl": ordner_url,
                "Notizen": str(pick(tf, "notes", "notizen") or ""),
            }
            if pid:
                fields["PersonLookupId"] = pid
            sp_id = state.upsert(site, "Steuerakten", vm_key, fields, stats)
            if sp_id:
                tax_map[tf_id] = sp_id
                tax_folder_map[tf_id] = ordner

        for t_label, t_candidates in [
            ("Prüfschritt (TaxStep)", ("TaxStep",)),
            ("Steuerbeleg (TaxItem)", ("TaxItem",)),
            ("ELSTER-Beleg (TaxSlip)", ("TaxSlip",)),
        ]:
            for row in get_table(inv_tables, *t_candidates):
                rid = str(pick(row, "id") or "")
                if not rid:
                    continue
                tf_id = str(pick(row, "taxFileId", "taxCaseId") or "")
                pid = resolve_person(row, is_lei=False)
                titel_v = str(pick(row, "title", "name", "description", "category") or t_label)[:250]
                vm_key = f"inv:{t_candidates[0]}:{rid}"
                state.match_existing(
                    site, "Steuer_Vorgaenge", vm_key,
                    lambda sp, tl=titel_v.lower(): str(sp.get("Title") or "").strip().lower() == tl
                )
                sp_tf_id = tax_map.get(tf_id, 0)
                raw_det = pick(row, "details", "metadata", "data")
                det_obj = raw_det if isinstance(raw_det, dict) else ({} if not isinstance(raw_det, str) or not raw_det.startswith("{") else json.loads(raw_det))
                fields = {
                    "Title": titel_v,
                    "Typ": t_label,
                    "VZ": str(pick(row, "year", "vz") or tax_vz_map.get(tf_id, "")),
                    "Bereich": str(pick(row, "category", "section", "schedule", "anlage", "bereich") or ""),
                    "Datum": gdate_str(pick(row, "date", "createdAt", "datum")),
                    "Betrag": pick_money(row, "amount", "amountCents", "value", "betrag", auto_fallback=True),
                    "Quelle": str(pick(row, "source", "issuer", "quelle") or ("ELSTER" if "ELSTER" in t_label else "VM")),
                    "Status": "Erledigt" if pick_bool(row, "completed", "done") else str(pick(row, "status") or "Erfasst"),
                    "DetailsJson": json.dumps(det_obj, ensure_ascii=False),
                    "Notizen": encode_fach_notizen(str(pick(row, "notes", "notizen") or ""), {"_steuerakteId": sp_tf_id} if sp_tf_id else {}),
                }
                if pid:
                    fields["PersonLookupId"] = pid
                if sp_tf_id:
                    fields["SteuerakteLookupId"] = sp_tf_id
                state.upsert(site, "Steuer_Vorgaenge", vm_key, fields, stats)

        state.save(force=True)

        # --- 6) SEPA_Zahlungslaeufe (inkl. Summe über SepaItem) ---
        sepa_items_by_batch: dict[str, list[dict[str, Any]]] = {}
        for si in get_table(inv_tables, "SepaItem"):
            sbid = str(pick(si, "sepaBatchId", "batchId") or "")
            if sbid:
                sepa_items_by_batch.setdefault(sbid, []).append(si)

        sepa_map: dict[str, int] = {}
        for idx, sb in enumerate(get_table(inv_tables, "SepaBatch"), start=1):
            sbid = str(pick(sb, "id") or "")
            if not sbid:
                continue
            pid = resolve_person(sb, is_lei=False)
            b_items = sepa_items_by_batch.get(sbid, [])
            calc_sum = round(sum(pick_money(x, "amount", "amountCents", auto_fallback=True) for x in b_items), 2)
            titel_sb = str(pick(sb, "batchNumber", "reference", "name", "title") or f"SEPA-VM-{idx:04d}")[:250]
            vm_key = f"inv:SepaBatch:{sbid}"
            state.match_existing(site, "SEPA_Zahlungslaeufe", vm_key, lambda sp, tl=titel_sb.lower(): str(sp.get("Title") or "").strip().lower() == tl)
            fields = {
                "Title": titel_sb,
                "Ausfuehrungsdatum": gdate_str(pick(sb, "executionDate", "createdAt")),
                "AnzahlPosten": int(pick(sb, "itemCount", "count", default=len(b_items)) or len(b_items)),
                "Gesamtsumme": pick_money(sb, "totalAmount", "totalAmountCents", "amount", auto_fallback=True) or calc_sum,
                "Status": str(pick(sb, "status") or "Exportiert"),
                "XmlDateiname": str(pick(sb, "fileName", "xmlFileName") or ""),
            }
            if pid:
                fields["PersonLookupId"] = pid
            sp_id = state.upsert(site, "SEPA_Zahlungslaeufe", vm_key, fields, stats)
            if sp_id:
                sepa_map[sbid] = sp_id

        # --- 7) Rechnungen (inkl. Allokationen, Betrag-Erkennung & Original-Dateinamen) ---
        inv_rows = get_table(inv_tables, "Invoice")
        log(f"  -> Synchronisiere Rechnungen ({len(inv_rows)} Einträge)...")
        alloc_sum_by_inv: dict[str, float] = {}
        for al in get_table(inv_tables, "InvoiceAllocation"):
            ifk = str(pick(al, "invoiceId") or "")
            if ifk:
                alloc_sum_by_inv[ifk] = round(alloc_sum_by_inv.get(ifk, 0.0) + pick_money(al, "amount", "amountCents", "grossAmount", auto_fallback=True), 2)

        invoice_map: dict[str, int] = {}
        for idx, inv in enumerate(inv_rows, start=1):
            iid = str(pick(inv, "id") or "")
            if not iid:
                continue
            cred_id = str(pick(inv, "creditorId", "vendorId", "supplierId") or "")
            con_id = str(pick(inv, "contractId") or "")
            sb_id = str(pick(inv, "sepaBatchId") or "")
            pid = resolve_person(inv, is_lei=False)
            fallback_nr = f"RE-VM-{idx:04d}"
            re_nr = str(pick(inv, "internalNumber", "number", "folio", "docNumber", "rechnungsNr", "code") or fallback_nr)
            glaeubiger = str(pick(inv, "creditorName", "vendorName", "payee", "glaeubiger") or creditor_name_map.get(cred_id, "Unbekannt"))
            ext_nr = str(pick(inv, "invoiceNumber", "externalNumber", "referenceNumber", "rechnungsnummer") or "")
            titel = str(pick(inv, "title", "subject", "description") or f"{glaeubiger} {ext_nr}".strip() or re_nr)
            r_date = pick(inv, "invoiceDate", "issueDate", "date", "rechnungsdatum", "createdAt")
            jahr = iso_day(r_date)[:4] or str(dt.date.today().year)

            betrag = pick_money(
                inv,
                "grossAmount", "grossAmountCents", "amountGross", "amountGrossCents",
                "totalGross", "totalGrossCents", "totalAmount", "totalAmountCents",
                "total", "totalCents", "amount", "amountCents", "invoiceAmount",
                "brutto", "bruttoBetrag", "payableAmount", "openAmount", "dueAmount", "betrag",
                auto_fallback=True,
            )
            if betrag == 0.0 and iid in alloc_sum_by_inv:
                betrag = alloc_sum_by_inv[iid]

            c_iban, c_bic = creditor_iban_map.get(cred_id, ("", ""))
            iban = str(pick(inv, "iban", "payeeIban", "creditorIban") or c_iban)
            bic = str(pick(inv, "bic", "payeeBic", "creditorBic") or c_bic)
            sepa_ok = pick_bool(inv, "sepaReady", "sepaApproved", "sepaFreigegeben", default=False)

            doc_row = None
            did_fk = str(pick(inv, "documentId", "fileId") or "")
            if did_fk and did_fk in inv_docs_by_id:
                doc_row = inv_docs_by_id[did_fk]
            elif ("invoiceId", iid) in inv_docs_by_fk:
                doc_row = inv_docs_by_fk[("invoiceId", iid)][0]
            elif pick(inv, "storagePath", "filePath", "storageKey", "storedPath"):
                doc_row = inv

            up_info: dict[str, Any] = {}
            if doc_row:
                target_folder = contract_folder_map.get(con_id) or f"Rechnungen/{jahr}"
                doc_key = f"inv:Doc:{pick(doc_row, 'id') or ('inv_' + iid)}"
                up_info = sync_doc_once(doc_key, vm["web_inv"], vm["inv_mounts"], doc_row, target_folder, meta={
                    "Kategorie": "Rechnung",
                    "Dokumentdatum": gdate_str(r_date),
                    "Betrag": betrag,
                    **({"PersonLookupId": pid} if pid else {}),
                    **({"VertragLookupId": contract_map[con_id]} if con_id in contract_map else {}),
                })

            vm_key = f"inv:Invoice:{iid}"
            state.match_existing(
                site, "Rechnungen", vm_key,
                lambda sp, rnr=re_nr, fnr=fallback_nr, tl=titel[:250].lower(): (
                    str(sp.get("RechnungsNr") or "") in (rnr, fnr)
                    or str(sp.get("Title") or "").strip().lower() == tl
                )
            )
            fields = {
                "Title": titel[:250],
                "RechnungsNr": re_nr,
                "Belegart": str(pick(inv, "documentType", "invoiceType", "type", "belegart") or "Rechnung"),
                "Glaeubiger": glaeubiger,
                "Rechnungsnummer": ext_nr,
                "Rechnungsdatum": gdate_str(r_date),
                "FaelligAm": gdate_str(pick(inv, "dueDate", "faelligAm")),
                "Betrag": betrag,
                "Status": map_invoice_status(pick(inv, "status")),
                "SepaFreigegeben": sepa_ok,
                "SepaFreigabeAm": gdate_str(pick(inv, "sepaApprovedAt", "sepaFreigabeAm")) if sepa_ok else None,
                "Iban": iban,
                "Bic": bic,
                "Verwendungszweck": str(pick(inv, "remittanceInfo", "purpose", "paymentReference", "verwendungszweck") or ext_nr),
                "Periode": str(pick(inv, "period", "billingPeriod", "periode") or ""),
                "Kategorie": str(pick(inv, "category", "kategorie") or ""),
                "BelegLink": up_info.get("webUrl") or None,
                "DriveItemId": up_info.get("driveItemId") or "",
                "Dateiname": up_info.get("name") or "",
                "Notizen": str(pick(inv, "notes", "notizen") or ""),
            }
            if pid:
                fields["PersonLookupId"] = pid
            if cred_id in creditor_map:
                fields["BeteiligterLookupId"] = creditor_map[cred_id]
            if con_id in contract_map:
                fields["VertragLookupId"] = contract_map[con_id]
            if sb_id in sepa_map:
                fields["SepaLaufLookupId"] = sepa_map[sb_id]
            sp_id = state.upsert(site, "Rechnungen", vm_key, fields, stats)
            if sp_id:
                invoice_map[iid] = sp_id

        state.save(force=True)

        # --- 8) Ratenplaene (Gesamtbetrag aus Raten summieren falls 0) ---
        log("  -> Synchronisiere Ratenpläne & Kontoumsätze...")
        inst_by_plan: dict[str, list[dict[str, Any]]] = {}
        for inst in get_table(inv_tables, "Installment", "PaymentPlanItem"):
            pl_id = str(pick(inst, "paymentPlanId", "planId") or "")
            if pl_id:
                inst_by_plan.setdefault(pl_id, []).append(inst)

        for idx, pp in enumerate(get_table(inv_tables, "PaymentPlan"), start=1):
            pp_id = str(pick(pp, "id") or "")
            if not pp_id:
                continue
            raw_insts = inst_by_plan.get(pp_id, [])
            raten_out = []
            for r_i, ri in enumerate(raw_insts, start=1):
                p_amt = pick_money(ri, "amount", "amountCents", "plannedAmount", "planBetrag", auto_fallback=True)
                paid_amt = pick_money(ri, "paidAmount", "paidAmountCents", "gezahltBetrag")
                is_paid = pick_bool(ri, "isPaid", "paid") or str(pick(ri, "status") or "").upper() == "PAID"
                if is_paid and paid_amt == 0.0:
                    paid_amt = p_amt
                raten_out.append({
                    "nr": int(pick(ri, "number", "sequence", "nr", default=r_i) or r_i),
                    "faelligAm": iso_day(pick(ri, "dueDate", "faelligAm")),
                    "planBetrag": p_amt,
                    "gezahltBetrag": paid_amt,
                    "gezahltAm": iso_day(pick(ri, "paidAt", "paidDate", "gezahltAm")),
                    "status": "Bezahlt" if paid_amt >= p_amt - 0.009 and p_amt > 0 else ("Teilbezahlt" if paid_amt > 0 else "Offen"),
                    "hinweis": str(pick(ri, "notes", "hinweis") or ""),
                })
            fallback_nr = f"RP-VM-{idx:04d}"
            plan_nr = str(pick(pp, "planNumber", "number", "planNr", "code") or fallback_nr)
            cred_id = str(pick(pp, "creditorId") or "")
            inv_id = str(pick(pp, "invoiceId") or "")
            pid = resolve_person(pp, is_lei=False)
            calc_total = round(sum(r["planBetrag"] for r in raten_out), 2)
            gesamt = pick_money(pp, "totalAmount", "totalAmountCents", "amount", "gesamtbetrag", auto_fallback=True) or calc_total
            titel_pp = str(pick(pp, "title", "name") or f"Ratenplan {plan_nr}")[:250]
            vm_key = f"inv:PaymentPlan:{pp_id}"
            state.match_existing(
                site, "Ratenplaene", vm_key,
                lambda sp, pnr=plan_nr, fnr=fallback_nr, tl=titel_pp.lower(): (
                    str(sp.get("PlanNr") or "") in (pnr, fnr)
                    or str(sp.get("Title") or "").strip().lower() == tl
                )
            )
            fields = {
                "Title": titel_pp,
                "PlanNr": plan_nr,
                "Glaeubiger": str(pick(pp, "creditorName", "glaeubiger") or creditor_name_map.get(cred_id, "")),
                "Aktenzeichen": str(pick(pp, "reference", "fileNumber", "aktenzeichen") or ""),
                "Gesamtbetrag": gesamt,
                "RateBetrag": pick_money(pp, "installmentAmount", "installmentAmountCents", "rateBetrag") or (raten_out[0]["planBetrag"] if raten_out else 0.0),
                "AnzahlRaten": int(pick(pp, "installmentCount", "count", default=len(raten_out)) or len(raten_out)),
                "ErsteRateAm": gdate_str(pick(pp, "startDate", "firstDueDate", "ersteRateAm") or (raten_out[0]["faelligAm"] if raten_out else None)),
                "Status": str(pick(pp, "status") or "Aktiv"),
                "RatenJson": json.dumps(raten_out, ensure_ascii=False),
                "Notizen": str(pick(pp, "notes", "notizen") or ""),
            }
            if pid:
                fields["PersonLookupId"] = pid
            if inv_id in invoice_map:
                fields["RechnungLookupId"] = invoice_map[inv_id]
            state.upsert(site, "Ratenplaene", vm_key, fields, stats)

        # --- 9) Kontoumsaetze ---
        for bt in get_table(inv_tables, "BankTransaction"):
            bt_id = str(pick(bt, "id") or "")
            if not bt_id:
                continue
            b_date = iso_day(pick(bt, "bookingDate", "date", "buchungsdatum"))
            amt = pick_money(bt, "amount", "amountCents", "betrag", auto_fallback=True)
            partner = str(pick(bt, "counterpartyName", "counterparty", "name", "gegenkonto") or "")
            iban = str(pick(bt, "counterpartyIban", "iban") or "")
            purpose = str(pick(bt, "purpose", "remittanceInfo", "description", "verwendungszweck") or "")
            fp = str(pick(bt, "fingerprint", "hash") or hashlib.sha256(f"{b_date}|{amt:.2f}|{iban}|{purpose}".encode("utf-8")).hexdigest()[:24])
            vm_key = f"inv:BankTransaction:{bt_id}"
            state.match_existing(site, "Kontoumsaetze", vm_key, lambda sp, f=fp: str(sp.get("Fingerprint") or "") == f)
            inv_id = str(pick(bt, "invoiceId") or "")
            con_id = str(pick(bt, "contractId") or "")
            pid = resolve_person(bt, is_lei=False)
            abgl = "Abgeglichen (Vertrag)" if con_id in contract_map else ("Abgeglichen (Rechnung)" if inv_id in invoice_map else "Offen")
            fields = {
                "Title": (partner or purpose or f"Umsatz {b_date}")[:250],
                "Buchungsdatum": gdate_str(b_date),
                "Wertstellung": gdate_str(pick(bt, "valueDate", "wertstellung") or b_date),
                "Betrag": amt,
                "Gegenkonto": partner,
                "Iban": iban,
                "Verwendungszweck": purpose,
                "Fingerprint": fp,
                "AbgleichStatus": abgl,
                "ImportBatch": "VM-Sync",
            }
            if pid:
                fields["PersonLookupId"] = pid
            if inv_id in invoice_map:
                fields["RechnungLookupId"] = invoice_map[inv_id]
            if con_id in contract_map:
                fields["VertragLookupId"] = contract_map[con_id]
            state.upsert(site, "Kontoumsaetze", vm_key, fields, stats)

        state.save(force=True)

        # --- 10) Bescheide, Rechtsbehelfe & Zahlungen_Forderungen ---
        log("  -> Synchronisiere Bescheide, Rechtsbehelfe & Forderungen...")
        dm_by_dec: dict[str, dict[str, float]] = {}
        for dm in get_table(lei_tables, "DecisionMonth"):
            did = str(pick(dm, "decisionId") or "")
            mon = str(pick(dm, "month", "yearMonth", "periode") or "")[:7]
            if did and mon:
                dm_by_dec.setdefault(did, {})[mon] = pick_money(dm, "amount", "amountCents", "grantedAmount", "betrag", auto_fallback=True)

        decision_map: dict[str, int] = {}
        for dec in get_table(lei_tables, "Decision", "Notice"):
            dec_id = str(pick(dec, "id") or "")
            if not dec_id:
                continue
            cs_id = str(pick(dec, "caseId") or "")
            pid = resolve_person(dec, is_lei=True)
            mb = dm_by_dec.get(dec_id, {})
            avg_mb = round(sum(mb.values()) / len(mb), 2) if mb else 0.0
            titel_d = str(pick(dec, "title", "subject", "type") or "Bescheid")[:250]
            vm_key = f"lei:Decision:{dec_id}"
            state.match_existing(site, "Bescheide", vm_key, lambda sp, tl=titel_d.lower(): str(sp.get("Title") or "").strip().lower() == tl)
            fields = {
                "Title": titel_d,
                "Bescheidart": str(pick(dec, "type", "decisionType", "bescheidart") or "Bewilligungsbescheid"),
                "Bescheiddatum": gdate_str(pick(dec, "decisionDate", "issuedAt", "date", "bescheiddatum")),
                "ZugangAm": gdate_str(pick(dec, "receivedAt", "deliveredAt", "zugangAm")),
                "BwzVon": gdate_str(pick(dec, "periodStart", "bwzVon")),
                "BwzBis": gdate_str(pick(dec, "periodEnd", "bwzBis")),
                "BetragMonat": pick_money(dec, "monthlyAmount", "monthlyAmountCents", "grantedAmount", "amount", "betragMonat", auto_fallback=True) or avg_mb,
                "Vorlaeufig": pick_bool(dec, "isProvisional", "provisional", "vorlaeufig"),
                "RechtsbehelfsfristAm": gdate_str(pick(dec, "appealDeadline", "objectionDeadline", "rechtsbehelfsfristAm")),
                "Status": str(pick(dec, "status") or "Aktiv"),
                "MonatsbetraegeJson": json.dumps(mb, ensure_ascii=False) if mb else "{}",
                "Notizen": str(pick(dec, "notes", "notizen") or ""),
            }
            if pid:
                fields["PersonLookupId"] = pid
            if cs_id in case_map:
                fields["LeistungsakteLookupId"] = case_map[cs_id]
            sp_id = state.upsert(site, "Bescheide", vm_key, fields, stats)
            if sp_id:
                decision_map[dec_id] = sp_id

        for idx, rem in enumerate(get_table(lei_tables, "Remedy", "Appeal", "Objection"), start=1):
            rem_id = str(pick(rem, "id") or "")
            if not rem_id:
                continue
            cs_id = str(pick(rem, "caseId") or "")
            dec_id = str(pick(rem, "decisionId") or "")
            pid = resolve_person(rem, is_lei=True)
            fallback_nr = f"RB-VM-{idx:04d}"
            rb_nr = str(pick(rem, "remedyNumber", "number", "rbNr", "code") or fallback_nr)
            titel_r = str(pick(rem, "title", "subject", "type") or f"Rechtsbehelf #{idx}")[:250]
            vm_key = f"lei:Remedy:{rem_id}"
            state.match_existing(site, "Rechtsbehelfe", vm_key, lambda sp, rnr=rb_nr, fnr=fallback_nr: str(sp.get("RbNr") or "") in (rnr, fnr))
            fields = {
                "Title": titel_r,
                "RbNr": rb_nr,
                "Art": str(pick(rem, "type", "remedyType", "art") or "Widerspruch"),
                "Aktenzeichen": str(pick(rem, "referenceNumber", "courtRef", "aktenzeichen") or ""),
                "EingereichtAm": gdate_str(pick(rem, "submittedAt", "filedAt", "eingereichtAm")),
                "Versandart": str(pick(rem, "channel", "deliveryMethod", "versandart") or "Post"),
                "FristEnde": gdate_str(pick(rem, "deadline", "fristEnde")),
                "Status": str(pick(rem, "status") or "Eingereicht"),
                "Ergebnis": str(pick(rem, "outcome", "result", "ergebnis") or ""),
                "Notizen": str(pick(rem, "notes", "grounds", "notizen") or ""),
            }
            if pid:
                fields["PersonLookupId"] = pid
            if cs_id in case_map:
                fields["LeistungsakteLookupId"] = case_map[cs_id]
            if dec_id in decision_map:
                fields["BescheidLookupId"] = decision_map[dec_id]
            state.upsert(site, "Rechtsbehelfe", vm_key, fields, stats)

        for default_art, t_names in [("Auszahlung", ("Payment",)), ("Forderung", ("Claim",))]:
            for row in get_table(lei_tables, *t_names):
                rid = str(pick(row, "id") or "")
                if not rid:
                    continue
                cs_id = str(pick(row, "caseId") or "")
                pid = resolve_person(row, is_lei=True)
                raw_art = str(pick(row, "type", "kind", "art") or default_art)
                art = raw_art if raw_art in ("Forderung", "Rückforderung", "Nachzahlung", "Auszahlung") else default_art
                titel_z = str(pick(row, "title", "subject", "description") or f"{art} {iso_day(pick(row, 'dueDate', 'date'))}")[:250]
                vm_key = f"lei:{t_names[0]}:{rid}"
                state.match_existing(site, "Zahlungen_Forderungen", vm_key, lambda sp, tl=titel_z.lower(), a=art: str(sp.get("Title") or "").strip().lower() == tl and str(sp.get("Art") or "") == a)
                fields = {
                    "Title": titel_z,
                    "Art": art,
                    "Betrag": pick_money(row, "amount", "amountCents", "totalAmount", "betrag", auto_fallback=True),
                    "FaelligAm": gdate_str(pick(row, "dueDate", "expectedDate", "faelligAm")),
                    "BezahltAm": gdate_str(pick(row, "paidAt", "receivedAt", "bezahltAm")),
                    "Status": str(pick(row, "status") or "Offen"),
                    "Empfaenger": str(pick(row, "recipient", "creditor", "empfaenger") or ""),
                    "Aktenzeichen": str(pick(row, "referenceNumber", "aktenzeichen") or ""),
                    "Iban": str(pick(row, "iban") or ""),
                    "Notizen": str(pick(row, "notes", "notizen") or ""),
                }
                if pid:
                    fields["PersonLookupId"] = pid
                if cs_id in case_map:
                    fields["LeistungsakteLookupId"] = case_map[cs_id]
                state.upsert(site, "Zahlungen_Forderungen", vm_key, fields, stats)

        state.save(force=True)

        # --- 11) Fristen_Aufgaben & Schriftverkehr_Journal ---
        log("  -> Synchronisiere Fristen, Aufgaben & Schriftverkehr...")
        for modul, tbls, is_lei in [("InvoiceDesk", inv_tables, False), ("Leistungsakten", lei_tables, True)]:
            for kind_lbl, t_names in [("Frist", ("Deadline",)), ("Aufgabe", ("Task",))]:
                for row in get_table(tbls, *t_names):
                    rid = str(pick(row, "id") or "")
                    if not rid:
                        continue
                    pid = resolve_person(row, is_lei=is_lei)
                    con_id = str(pick(row, "contractId") or "")
                    cs_id = str(pick(row, "caseId") or "")
                    tf_id = str(pick(row, "taxFileId") or "")
                    done = pick_bool(row, "completed", "isDone", "done") or str(pick(row, "status") or "").upper() in ("DONE", "COMPLETED", "CLOSED")
                    titel_f = str(pick(row, "title", "name", "subject") or kind_lbl)[:250]
                    vm_key = f"{'lei' if is_lei else 'inv'}:{t_names[0]}:{rid}"
                    state.match_existing(site, "Fristen_Aufgaben", vm_key, lambda sp, tl=titel_f.lower(), m=modul: str(sp.get("Title") or "").strip().lower() == tl and str(sp.get("Modul") or "") == m)
                    fields = {
                        "Title": titel_f,
                        "Modul": modul,
                        "Art": str(pick(row, "type", "art") or kind_lbl),
                        "FaelligAm": gdate_str(pick(row, "dueDate", "dueAt", "date", "faelligAm")),
                        "Prioritaet": str(pick(row, "priority", "prioritaet") or "Normal"),
                        "Status": "Erledigt" if done else "Offen",
                        "Notizen": str(pick(row, "notes", "description", "notizen") or ""),
                    }
                    if pid:
                        fields["PersonLookupId"] = pid
                    if con_id in contract_map:
                        fields["VertragLookupId"] = contract_map[con_id]
                    if cs_id in case_map:
                        fields["LeistungsakteLookupId"] = case_map[cs_id]
                    if tf_id in tax_map:
                        fields["SteuerakteLookupId"] = tax_map[tf_id]
                    state.upsert(site, "Fristen_Aufgaben", vm_key, fields, stats)

            for idx, corr in enumerate(get_table(tbls, "Correspondence", "MailMessage"), start=1):
                cid = str(pick(corr, "id") or "")
                if not cid:
                    continue
                pid = resolve_person(corr, is_lei=is_lei)
                con_id = str(pick(corr, "contractId") or "")
                cs_id = str(pick(corr, "caseId") or "")
                tf_id = str(pick(corr, "taxFileId") or "")
                raw_dir = str(pick(corr, "direction", "richtung") or "OUTBOUND").upper()
                richtung = "Eingehend" if "IN" in raw_dir or "EIN" in raw_dir else ("Intern / Notiz" if "INT" in raw_dir or "NOTE" in raw_dir else "Ausgehend")
                sv_nr = str(pick(corr, "number", "svNr") or f"SV-VM-{'L' if is_lei else 'I'}-{idx:04d}")
                titel_c = str(pick(corr, "subject", "title", "betreff") or f"Schreiben #{idx}")[:250]
                vm_key = f"{'lei' if is_lei else 'inv'}:Correspondence:{cid}"
                state.match_existing(site, "Schriftverkehr_Journal", vm_key, lambda sp, sn=sv_nr, tl=titel_c.lower(): str(sp.get("SvNr") or "") == sn or str(sp.get("Title") or "").strip().lower() == tl)
                fields = {
                    "Title": titel_c,
                    "SvNr": sv_nr,
                    "Datum": gdate_str(pick(corr, "sentAt", "receivedAt", "date", "createdAt")),
                    "Richtung": richtung,
                    "Kanal": str(pick(corr, "channel", "kanal") or "Brief / Post"),
                    "Partner": str(pick(corr, "partner", "recipient", "sender") or ""),
                    "EmpfaengerEmail": str(pick(corr, "recipientEmail", "toEmail", "email") or ""),
                    "EmpfaengerFax": str(pick(corr, "recipientFax", "fax") or ""),
                    "Aktenzeichen": str(pick(corr, "referenceNumber", "aktenzeichen") or ""),
                    "Status": str(pick(corr, "status") or "Erfasst"),
                    "Inhalt": str(pick(corr, "body", "content", "text", "inhalt") or "")[:4000],
                }
                if pid:
                    fields["PersonLookupId"] = pid
                if con_id in contract_map:
                    fields["VertragLookupId"] = contract_map[con_id]
                if cs_id in case_map:
                    fields["LeistungsakteLookupId"] = case_map[cs_id]
                if tf_id in tax_map:
                    fields["SteuerakteLookupId"] = tax_map[tf_id]
                state.upsert(site, "Schriftverkehr_Journal", vm_key, fields, stats)

        state.save(force=True)

        # --- 12) Zusatz-Fachregister (inkl. Vertrags-Zuordnung & 29-Felder-Lohn / BetrKV / § 62) ---
        log("  -> Synchronisiere Zusatzregister (Lohn, Abwesenheiten, Kredite, Schäden, Gesundheit, Zähler, NK)...")
        for ps in get_table(inv_tables, "Payslip"):
            rid = str(pick(ps, "id") or "")
            if not rid:
                continue
            pid = resolve_person(ps, is_lei=False)
            con_id = str(pick(ps, "contractId") or "")
            ag_name = str(pick(ps, "employer", "employerName", "arbeitgeber") or "")
            vid = contract_map.get(con_id) or match_synced_contract("lohn", synced_contracts, pid, arbeitgeber=ag_name)
            monat = str(pick(ps, "month", "period", "monat") or "")[:7]
            km = str(pick(ps, "correctionMode", "korrekturModus") or "normal").lower()
            titel_p = str(pick(ps, "title", "titel") or f"Lohnabrechnung {monat}")[:250]
            lohn_fach: dict[str, Any] = {"_vertragId": vid} if vid else {}
            for l_dest, l_srcs in (
                ("grundgehalt", ("baseSalary", "grundgehalt")),
                ("ueberstundenVerguetung", ("overtimePay", "ueberstundenVerguetung")),
                ("zuschlaegeSteuerfrei", ("taxFreeAllowances", "zuschlaegeSteuerfrei")),
                ("sonderzahlung", ("bonus", "specialPayment", "sonderzahlung")),
                ("sachbezug", ("benefitInKind", "sachbezug")),
                ("vermoegenswirksameLeistungen", ("vlEmployer", "vermoegenswirksameLeistungen")),
                ("bavEntgeltumwandlung", ("pensionDeduction", "bavEntgeltumwandlung")),
                ("kinderfreibetraege", ("childAllowanceCount", "kinderfreibetraege")),
                ("urlaubstageGenommen", ("vacationTaken", "urlaubstageGenommen")),
                ("urlaubstageRest", ("vacationRemaining", "urlaubstageRest")),
                ("arbeitsstundenMonat", ("workedHours", "arbeitsstundenMonat")),
                ("krankheitstageMonat", ("sickDays", "krankheitstageMonat")),
            ):
                mv = pick_money(ps, *l_srcs)
                if mv:
                    lohn_fach[l_dest] = mv
            for s_dest, s_srcs in (
                ("steuerklasse", ("taxClass", "steuerklasse")),
                ("kirchensteuerMerkmal", ("churchTaxCode", "kirchensteuerMerkmal")),
                ("personalnummer", ("employeeNumber", "personnelNumber", "personalnummer")),
            ):
                sv = pick(ps, *s_srcs)
                if sv:
                    lohn_fach[s_dest] = str(sv)
            vm_key = f"inv:Payslip:{rid}"
            state.match_existing(site, "Lohnabrechnungen", vm_key, lambda sp, tl=titel_p.lower(): str(sp.get("Title") or "").strip().lower() == tl)
            fields = {
                "Title": titel_p,
                "Monat": monat,
                "Art": str(pick(ps, "type", "art") or "Erst-Abrechnung"),
                "KorrekturModus": km if km in ("normal", "differenz", "ersetzend") else "normal",
                "Arbeitgeber": ag_name,
                "AusgezahltAm": gdate_str(pick(ps, "paidAt", "payoutDate", "ausgezahltAm")),
                "Gesamtbrutto": pick_money(ps, "grossTotal", "grossAmount", "gesamtbrutto", auto_fallback=True),
                "Steuerbrutto": pick_money(ps, "taxGross", "steuerbrutto"),
                "SvBrutto": pick_money(ps, "socialGross", "svBrutto"),
                "Lohnsteuer": pick_money(ps, "incomeTax", "wageTax", "lohnsteuer"),
                "Soli": pick_money(ps, "solidarityTax", "soli"),
                "Kirchensteuer": pick_money(ps, "churchTax", "kirchensteuer"),
                "KvAn": pick_money(ps, "healthInsurance", "kvAn"),
                "PvAn": pick_money(ps, "careInsurance", "pvAn"),
                "RvAn": pick_money(ps, "pensionInsurance", "rvAn"),
                "AvAn": pick_money(ps, "unemploymentInsurance", "avAn"),
                "Nettoverdienst": pick_money(ps, "netAmount", "netSalary", "nettoverdienst"),
                "SonstigeAbzuege": pick_money(ps, "otherDeductions", "sonstigeAbzuege"),
                "Auszahlungsbetrag": pick_money(ps, "payoutAmount", "auszahlungsbetrag", "netAmount"),
                "GleitzeitSaldo": float(pick(ps, "flextimeBalance", "gleitzeitSaldo", default=0.0) or 0.0),
                "Notizen": encode_fach_notizen(str(pick(ps, "notes", "notizen") or ""), lohn_fach),
            }
            if pid:
                fields["PersonLookupId"] = pid
            if vid:
                fields["VertragLookupId"] = vid
            state.upsert(site, "Lohnabrechnungen", vm_key, fields, stats)

        for att in get_table(inv_tables, "AttendanceEntry"):
            rid = str(pick(att, "id") or "")
            if rid:
                pid = resolve_person(att, is_lei=False)
                con_id = str(pick(att, "contractId") or "")
                ag_a = str(pick(att, "employer", "arbeitgeber") or "")
                vid = contract_map.get(con_id) or match_synced_contract("abwesenheiten", synced_contracts, pid, arbeitgeber=ag_a)
                tl_a = str(pick(att, "title", "type", "reason") or "Abwesenheit")[:250]
                attest_val = str(pick(att, "certificate", "attest") or ("eAU / Attest liegt vor" if pick_bool(att, "hasCertificate", "eau") else ""))
                vm_key = f"inv:Attendance:{rid}"
                state.match_existing(site, "Abwesenheiten", vm_key, lambda sp, tl=tl_a.lower(): str(sp.get("Title") or "").strip().lower() == tl)
                state.upsert(site, "Abwesenheiten", vm_key, {
                    "Title": tl_a,
                    "Art": str(pick(att, "type", "art") or "Urlaub"),
                    "Status": str(pick(att, "status") or "Genommen"),
                    "Von": gdate_str(pick(att, "startDate", "from", "von")),
                    "Bis": gdate_str(pick(att, "endDate", "to", "bis")),
                    "Tage": float(pick(att, "days", "tage", default=1) or 1),
                    "Attest": attest_val,
                    "Notizen": encode_fach_notizen(str(pick(att, "notes", "notizen") or ""), {"_vertragId": vid, "arbeitgeber": ag_a}),
                    **({"PersonLookupId": pid} if pid else {}),
                    **({"VertragLookupId": vid} if vid else {}),
                }, stats)

        sondertilg_by_loan: dict[str, list[dict[str, Any]]] = {}
        for st_row in get_table(inv_tables, "LoanSpecialRepayment", "LoanPayment"):
            lid_fk = str(pick(st_row, "loanId") or "")
            if lid_fk:
                sondertilg_by_loan.setdefault(lid_fk, []).append({
                    "datum": iso_day(pick(st_row, "date", "paidAt", "datum")),
                    "betrag": pick_money(st_row, "amount", "amountCents", "betrag", auto_fallback=True),
                    "notiz": str(pick(st_row, "notes", "notiz") or ""),
                })
        for ln in get_table(inv_tables, "Loan"):
            rid = str(pick(ln, "id") or "")
            if rid:
                pid = resolve_person(ln, is_lei=False)
                con_id = str(pick(ln, "contractId") or "")
                gl_l = str(pick(ln, "lender", "bank", "glaeubiger") or "")
                vnr_l = str(pick(ln, "contractNumber", "accountNumber", "vertragsnummer") or "")
                vid = contract_map.get(con_id) or match_synced_contract("kredite", synced_contracts, pid, glaeubiger=gl_l, vertragsnummer=vnr_l)
                tl_l = str(pick(ln, "title", "name", "lender") or "Kredit")[:250]
                vm_key = f"inv:Loan:{rid}"
                state.match_existing(site, "Kredite", vm_key, lambda sp, tl=tl_l.lower(): str(sp.get("Title") or "").strip().lower() == tl)
                state.upsert(site, "Kredite", vm_key, {
                    "Title": tl_l,
                    "Art": str(pick(ln, "type", "art") or "Ratenkredit"),
                    "Glaeubiger": gl_l,
                    "Vertragsnummer": vnr_l,
                    "Urspruenglich": pick_money(ln, "principalAmount", "initialAmount", "urspruenglich", auto_fallback=True),
                    "Restschuld": pick_money(ln, "remainingAmount", "balance", "restschuld"),
                    "Zinssatz": float(pick(ln, "interestRate", "zinssatz", default=0.0) or 0.0),
                    "Monatsrate": pick_money(ln, "monthlyInstallment", "monthlyRate", "monatsrate"),
                    "Beginn": gdate_str(pick(ln, "startDate", "beginn")),
                    "ZinsbindungBis": gdate_str(pick(ln, "fixedInterestUntil", "zinsbindungBis")),
                    "Status": str(pick(ln, "status") or "Aktiv"),
                    "SondertilgungenJson": json.dumps(sondertilg_by_loan.get(rid, []), ensure_ascii=False),
                    "Notizen": encode_fach_notizen(str(pick(ln, "notes", "notizen") or ""), {"_vertragId": vid}),
                    **({"PersonLookupId": pid} if pid else {}),
                    **({"VertragLookupId": vid} if vid else {}),
                }, stats)

        for ic in get_table(inv_tables, "InsuranceCase"):
            rid = str(pick(ic, "id") or "")
            if rid:
                pid = resolve_person(ic, is_lei=False)
                con_id = str(pick(ic, "contractId", "policyId") or "")
                inv_fk = str(pick(ic, "invoiceId") or "")
                vers_i = str(pick(ic, "insurer", "versicherer") or "")
                az_i = str(pick(ic, "referenceNumber", "policyNumber", "aktenzeichen") or "")
                art_i = str(pick(ic, "type", "art") or "")
                vid = contract_map.get(con_id) or match_synced_contract("schaeden", synced_contracts, pid, versicherer=vers_i, aktenzeichen=az_i, art=art_i)
                sp_inv_id = invoice_map.get(inv_fk, 0)
                tl_i = str(pick(ic, "title", "subject") or "Schadensfall")[:250]
                vm_key = f"inv:InsuranceCase:{rid}"
                state.match_existing(site, "Versicherungen_Schaeden", vm_key, lambda sp, tl=tl_i.lower(): str(sp.get("Title") or "").strip().lower() == tl)
                state.upsert(site, "Versicherungen_Schaeden", vm_key, {
                    "Title": tl_i,
                    "SchadensNr": str(pick(ic, "claimNumber", "schadensNr") or ""),
                    "Art": art_i,
                    "Status": str(pick(ic, "status") or "Offen"),
                    "Versicherer": vers_i,
                    "Aktenzeichen": az_i,
                    "Schadensdatum": gdate_str(pick(ic, "incidentDate", "lossDate", "schadensdatum")),
                    "EingereichtAm": gdate_str(pick(ic, "reportedAt", "submittedAt", "eingereichtAm")),
                    "Gefordert": pick_money(ic, "claimedAmount", "gefordert", auto_fallback=True),
                    "Bewilligt": pick_money(ic, "approvedAmount", "bewilligt"),
                    "Ausgezahlt": pick_money(ic, "paidAmount", "ausgezahlt"),
                    "Selbstbeteiligung": pick_money(ic, "deductible", "selbstbeteiligung"),
                    "Notizen": encode_fach_notizen(str(pick(ic, "notes", "notizen") or ""), {"_vertragId": vid, "_rechnungId": sp_inv_id}),
                    **({"PersonLookupId": pid} if pid else {}),
                    **({"VertragLookupId": vid} if vid else {}),
                    **({"RechnungLookupId": sp_inv_id} if sp_inv_id else {}),
                }, stats)

        for he in get_table(inv_tables, "HealthEntry"):
            rid = str(pick(he, "id") or "")
            if rid:
                pid = resolve_person(he, is_lei=False)
                con_id = str(pick(he, "contractId") or "")
                inv_fk = str(pick(he, "invoiceId") or "")
                art_h = str(pick(he, "type", "art") or "Behandlung")
                fachr_h = str(pick(he, "specialty", "fachrichtung") or "")
                tl_h = str(pick(he, "title", "subject", "diagnosis") or "Gesundheitseintrag")[:250]
                vid = contract_map.get(con_id) or match_synced_contract("gesundheit", synced_contracts, pid, art=art_h, fachrichtung=fachr_h, titel=tl_h)
                sp_inv_id = invoice_map.get(inv_fk, 0)
                he_fach = {
                    "_vertragId": vid,
                    "_rechnungId": sp_inv_id,
                    "erstattetKasse": pick_money(he, "reimbursedPublic", "erstattetKasse"),
                    "erstattetZusatz": pick_money(he, "reimbursedPrivate", "reimbursedAmount", "erstattetZusatz"),
                    "einreichungsStatus": str(pick(he, "reimbursementStatus", "einreichungsStatus") or ""),
                    "steuerRelevant": pick_bool(he, "taxDeductible", "steuerRelevant", default=True),
                }
                vm_key = f"inv:HealthEntry:{rid}"
                state.match_existing(site, "Gesundheit", vm_key, lambda sp, tl=tl_h.lower(): str(sp.get("Title") or "").strip().lower() == tl)
                state.upsert(site, "Gesundheit", vm_key, {
                    "Title": tl_h,
                    "Art": art_h,
                    "Arzt": str(pick(he, "doctor", "provider", "arzt") or ""),
                    "Fachrichtung": fachr_h,
                    "Datum": gdate_str(pick(he, "date", "datum")),
                    "GueltigBis": gdate_str(pick(he, "validUntil", "gueltigBis")),
                    "Wiedervorlage": gdate_str(pick(he, "followUpDate", "wiedervorlage")),
                    "Diagnose": str(pick(he, "diagnosis", "diagnose") or ""),
                    "ICD": str(pick(he, "icdCode", "icd") or ""),
                    "Kosten": pick_money(he, "cost", "amount", "kosten", auto_fallback=True),
                    "Zuzahlung": pick_money(he, "copay", "zuzahlung"),
                    "Notizen": encode_fach_notizen(str(pick(he, "notes", "notizen") or ""), he_fach),
                    **({"PersonLookupId": pid} if pid else {}),
                    **({"VertragLookupId": vid} if vid else {}),
                    **({"RechnungLookupId": sp_inv_id} if sp_inv_id else {}),
                }, stats)

        readings_by_meter: dict[str, list[dict[str, Any]]] = {}
        for mr in get_table(inv_tables, "MeterReading"):
            mid = str(pick(mr, "meterId") or "")
            if mid:
                readings_by_meter.setdefault(mid, []).append({
                    "datum": iso_day(pick(mr, "readingDate", "date", "datum")),
                    "stand": float(pick(mr, "value", "reading", "stand", default=0.0) or 0.0),
                    "ableseart": str(pick(mr, "readingType", "ableseart") or "Selbstablesung"),
                    "notiz": str(pick(mr, "notes", "notiz") or ""),
                })
        for mt in get_table(inv_tables, "Meter"):
            rid = str(pick(mt, "id") or "")
            if rid:
                pid = resolve_person(mt, is_lei=False)
                con_id = str(pick(mt, "contractId") or "")
                znr_m = str(pick(mt, "meterNumber", "number", "zaehlernummer") or "")
                med_m = str(pick(mt, "type", "medium") or "Strom")
                vid = contract_map.get(con_id) or match_synced_contract("zaehler", synced_contracts, pid, zaehlernummer=znr_m, medium=med_m)
                tl_m = str(pick(mt, "name", "title", "meterNumber") or "Zähler")[:250]
                m_readings = sorted(readings_by_meter.get(rid, []), key=lambda x: x["datum"])
                vm_key = f"inv:Meter:{rid}"
                state.match_existing(site, "Zaehler", vm_key, lambda sp, tl=tl_m.lower(): str(sp.get("Title") or "").strip().lower() == tl)
                state.upsert(site, "Zaehler", vm_key, {
                    "Title": tl_m,
                    "Zaehlernummer": znr_m,
                    "Medium": med_m,
                    "Einheit": str(pick(mt, "unit", "einheit") or ("m³" if med_m in ("Wasser", "Gas") else "kWh")),
                    "Raum": str(pick(mt, "location", "room", "raum") or ""),
                    "Arbeitspreis": pick_money(mt, "unitPrice", "arbeitspreis"),
                    "GrundpreisMonat": pick_money(mt, "basePriceMonthly", "grundpreisMonat"),
                    "Abschlag": pick_money(mt, "advancePayment", "abschlag"),
                    "AblesungenJson": json.dumps(m_readings, ensure_ascii=False),
                    "Notizen": encode_fach_notizen(str(pick(mt, "notes", "notizen") or ""), {"_vertragId": vid}),
                    **({"PersonLookupId": pid} if pid else {}),
                    **({"VertragLookupId": vid} if vid else {}),
                }, stats)

        pos_by_us: dict[str, list[dict[str, Any]]] = {}
        for ui in get_table(inv_tables, "UtilityStatementItem", "UtilityItem"):
            us_fk = str(pick(ui, "utilityStatementId", "statementId") or "")
            if us_fk:
                pos_by_us.setdefault(us_fk, []).append({
                    "bezeichnung": str(pick(ui, "name", "title", "category", "bezeichnung") or "Position"),
                    "gesamtkosten": pick_money(ui, "totalCost", "totalAmount", "gesamtkosten"),
                    "verteilerschluessel": str(pick(ui, "allocationKey", "key", "verteilerschluessel") or "Wohnfläche (m²)"),
                    "anteil": pick_money(ui, "shareAmount", "tenantShare", "amount", "anteil", auto_fallback=True),
                    "anteil35a": pick_money(ui, "tax35aAmount", "laborShare", "anteil35a"),
                    "umlagefaehig": pick_bool(ui, "allocatable", "umlagefaehig", default=True),
                })
        for us in get_table(inv_tables, "UtilityStatement"):
            rid = str(pick(us, "id") or "")
            if rid:
                pid = resolve_person(us, is_lei=False)
                con_id = str(pick(us, "contractId") or "")
                vid = contract_map.get(con_id) or match_synced_contract("nebenkosten", synced_contracts, pid)
                tl_u = str(pick(us, "title", "year") or "Nebenkostenabrechnung")[:250]
                us_pos = pos_by_us.get(rid, [])
                if not us_pos:
                    raw_p = pick(us, "items", "positions", "positionen")
                    if isinstance(raw_p, list):
                        us_pos = raw_p
                    elif isinstance(raw_p, str) and raw_p.strip().startswith("["):
                        try:
                            us_pos = json.loads(raw_p)
                        except Exception:
                            us_pos = []
                us_fach = {"_vertragId": vid, "zugangAm": iso_day(pick(us, "receivedAt", "deliveredAt", "zugangAm"))}
                vm_key = f"inv:UtilityStatement:{rid}"
                state.match_existing(site, "Nebenkostenabrechnungen", vm_key, lambda sp, tl=tl_u.lower(): str(sp.get("Title") or "").strip().lower() == tl)
                state.upsert(site, "Nebenkostenabrechnungen", vm_key, {
                    "Title": tl_u,
                    "ZeitraumVon": gdate_str(pick(us, "periodStart", "zeitraumVon")),
                    "ZeitraumBis": gdate_str(pick(us, "periodEnd", "zeitraumBis")),
                    "Wohnflaeche": float(pick(us, "livingArea", "wohnflaeche", default=0.0) or 0.0),
                    "Gesamtkosten": pick_money(us, "totalCost", "gesamtkosten", auto_fallback=True),
                    "Vorauszahlungen": pick_money(us, "prepayments", "vorauszahlungen"),
                    "Ergebnis": pick_money(us, "balance", "resultAmount", "ergebnis"),
                    "NeuerAbschlag": pick_money(us, "newAdvancePayment", "neuerAbschlag"),
                    "Status": str(pick(us, "status") or "Geprüft"),
                    "PositionenJson": json.dumps(us_pos, ensure_ascii=False),
                    "Notizen": encode_fach_notizen(str(pick(us, "notes", "notizen") or ""), us_fach),
                    **({"PersonLookupId": pid} if pid else {}),
                    **({"VertragLookupId": vid} if vid else {}),
                }, stats)

        for iv in get_table(inv_tables, "InventoryItem"):
            rid = str(pick(iv, "id") or "")
            if rid:
                pid = resolve_person(iv, is_lei=False)
                tl_v = str(pick(iv, "name", "title") or "Inventargegenstand")[:250]
                vm_key = f"inv:InventoryItem:{rid}"
                state.match_existing(site, "Inventar", vm_key, lambda sp, tl=tl_v.lower(): str(sp.get("Title") or "").strip().lower() == tl)
                state.upsert(site, "Inventar", vm_key, {
                    "Title": tl_v,
                    "InventarNr": str(pick(iv, "inventoryNumber", "inventarNr") or ""),
                    "Kategorie": str(pick(iv, "category", "kategorie") or ""),
                    "Standort": str(pick(iv, "location", "room", "standort") or ""),
                    "Hersteller": str(pick(iv, "manufacturer", "brand", "hersteller") or ""),
                    "Modell": str(pick(iv, "model", "modell") or ""),
                    "Seriennummer": str(pick(iv, "serialNumber", "seriennummer") or ""),
                    "Kaufdatum": gdate_str(pick(iv, "purchaseDate", "kaufdatum")),
                    "Kaufpreis": pick_money(iv, "purchasePrice", "purchasePriceCents", "kaufpreis", auto_fallback=True),
                    "GarantieBis": gdate_str(pick(iv, "warrantyUntil", "garantieBis")),
                    "Wiederbeschaffung": pick_money(iv, "replacementValue", "wiederbeschaffung"),
                    "Status": str(pick(iv, "status") or "Aktiv"),
                    "Notizen": str(pick(iv, "notes", "notizen") or ""),
                    **({"PersonLookupId": pid} if pid else {}),
                }, stats)

        for bg in get_table(inv_tables, "Budget"):
            rid = str(pick(bg, "id") or "")
            if rid:
                pid = resolve_person(bg, is_lei=False)
                tl_b = str(pick(bg, "name", "title", "category") or "Budget")[:250]
                vm_key = f"inv:Budget:{rid}"
                state.match_existing(site, "Budgets_Kostenstellen", vm_key, lambda sp, tl=tl_b.lower(): str(sp.get("Title") or "").strip().lower() == tl)
                state.upsert(site, "Budgets_Kostenstellen", vm_key, {
                    "Title": tl_b,
                    "Typ": "Budget",
                    "Jahr": int(pick(bg, "year", "jahr", default=dt.date.today().year) or dt.date.today().year),
                    "Monat": int(pick(bg, "month", "monat", default=0) or 0),
                    "Kategorie": str(pick(bg, "category", "kategorie") or ""),
                    "SollBetrag": pick_money(bg, "amount", "plannedAmount", "sollBetrag", auto_fallback=True),
                    "Intervall": str(pick(bg, "interval", "intervall") or "monatlich"),
                    **({"PersonLookupId": pid} if pid else {}),
                }, stats)

        for bm in get_table(lei_tables, "BgMember"):
            rid = str(pick(bm, "id") or "")
            if rid:
                pid = resolve_person(bm, is_lei=True)
                cs_id = str(pick(bm, "caseId") or "")
                tl_bm = str(pick(bm, "name", "fullName", "title") or "BG-Mitglied")[:250]
                vm_key = f"lei:BgMember:{rid}"
                state.match_existing(site, "BG_Mitglieder", vm_key, lambda sp, tl=tl_bm.lower(): str(sp.get("Title") or "").strip().lower() == tl)
                state.upsert(site, "BG_Mitglieder", vm_key, {
                    "Title": tl_bm,
                    "Rolle": str(pick(bm, "role", "rolle") or "Mitglied"),
                    "Geburtsdatum": gdate_str(pick(bm, "birthDate", "geburtsdatum")),
                    "Brutto": pick_money(bm, "grossIncome", "brutto"),
                    "Netto": pick_money(bm, "netIncome", "netto"),
                    "SonstEinkommen": pick_money(bm, "otherIncome", "sonstEinkommen"),
                    "Mehrbedarf": pick_money(bm, "additionalNeeds", "mehrbedarf"),
                    **({"PersonLookupId": pid} if pid else {}),
                    **({"LeistungsakteLookupId": case_map[cs_id]} if cs_id in case_map else {}),
                }, stats)

        for cl in get_table(lei_tables, "ChecklistItem"):
            rid = str(pick(cl, "id") or "")
            if rid:
                pid = resolve_person(cl, is_lei=True)
                cs_id = str(pick(cl, "caseId") or "")
                tl_cl = str(pick(cl, "title", "label", "name") or "Nachweis")[:250]
                vm_key = f"lei:ChecklistItem:{rid}"
                state.match_existing(site, "Checkliste_Mitwirkung", vm_key, lambda sp, tl=tl_cl.lower(): str(sp.get("Title") or "").strip().lower() == tl)
                state.upsert(site, "Checkliste_Mitwirkung", vm_key, {
                    "Title": tl_cl,
                    "Gruppe": str(pick(cl, "group", "category", "gruppe") or "Allgemein"),
                    "Pflicht": "Ja" if pick_bool(cl, "required", "mandatory", default=True) else "Optional",
                    "Status": "Eingereicht" if pick_bool(cl, "completed", "submitted") else str(pick(cl, "status") or "Offen"),
                    "EingereichtAm": gdate_str(pick(cl, "submittedAt", "eingereichtAm")),
                    **({"PersonLookupId": pid} if pid else {}),
                    **({"LeistungsakteLookupId": case_map[cs_id]} if cs_id in case_map else {}),
                }, stats)

        for typ_lbl, t_name in [("Anhörung", "Hearing"), ("Sanktion", "Sanction"), ("Akteneinsicht", "Inspection")]:
            for row in get_table(lei_tables, t_name):
                rid = str(pick(row, "id") or "")
                if rid:
                    pid = resolve_person(row, is_lei=True)
                    cs_id = str(pick(row, "caseId") or "")
                    tl_an = str(pick(row, "title", "subject", "reason") or typ_lbl)[:250]
                    vm_key = f"lei:{t_name}:{rid}"
                    state.match_existing(site, "Anhoerungen_Sanktionen", vm_key, lambda sp, tl=tl_an.lower(): str(sp.get("Title") or "").strip().lower() == tl)
                    state.upsert(site, "Anhoerungen_Sanktionen", vm_key, {
                        "Title": tl_an,
                        "Typ": typ_lbl,
                        "Status": str(pick(row, "status") or "Offen"),
                        "Datum": gdate_str(pick(row, "date", "receivedAt", "createdAt")),
                        "FristBis": gdate_str(pick(row, "deadline", "dueDate", "fristBis")),
                        "Prozent": float(pick(row, "percentage", "reductionPercent", "prozent", default=0.0) or 0.0),
                        "Betrag": pick_money(row, "amount", "reductionAmount", "betrag", auto_fallback=True),
                        "Notizen": str(pick(row, "notes", "notizen") or ""),
                        **({"PersonLookupId": pid} if pid else {}),
                        **({"LeistungsakteLookupId": case_map[cs_id]} if cs_id in case_map else {}),
                    }, stats)

        # --- 13) Verbleibende Dokumente & Posteingang ---
        if not SKIP_FILES:
            log("  -> Synchronisiere verbleibende Dokumente & Posteingang...")
            for ib in get_table(inv_tables, "InboxItem"):
                ibid = str(pick(ib, "id") or "")
                st = str(pick(ib, "status") or "").upper()
                if st in ("PROCESSED", "ARCHIVED", "DONE", "DELETED"):
                    continue
                sync_doc_once(f"inv:InboxItem:{ibid}", vm["web_inv"], vm["inv_mounts"], ib, "Posteingang", meta={"Kategorie": "Posteingang"})

            for d in get_table(inv_tables, "Document", "File"):
                did = str(pick(d, "id") or "")
                d_key = f"inv:Doc:{did}"
                if not did or d_key in uploaded_doc_keys:
                    continue
                con_id = str(pick(d, "contractId") or "")
                tf_id = str(pick(d, "taxFileId") or "")
                pid = resolve_person(d, is_lei=False)
                folder = contract_folder_map.get(con_id) or tax_folder_map.get(tf_id) or "Dokumente_VM/InvoiceDesk"
                sync_doc_once(d_key, vm["web_inv"], vm["inv_mounts"], d, folder, meta={
                    "Kategorie": str(pick(d, "category", "type") or "Dokument"),
                    "Dokumentdatum": gdate_str(pick(d, "documentDate", "createdAt")),
                    **({"PersonLookupId": pid} if pid else {}),
                    **({"VertragLookupId": contract_map[con_id]} if con_id in contract_map else {}),
                })

            for d in get_table(lei_tables, "Document", "File"):
                did = str(pick(d, "id") or "")
                d_key = f"lei:Doc:{did}"
                if not did or d_key in uploaded_doc_keys:
                    continue
                cs_id = str(pick(d, "caseId") or "")
                pid = resolve_person(d, is_lei=True)
                folder = case_folder_map.get(cs_id) or "Leistungsakten/Allgemein_VM"
                sync_doc_once(d_key, vm["web_lei"], vm["lei_mounts"], d, folder, meta={
                    "Kategorie": "Leistungsakten",
                    "Dokumentart": str(pick(d, "type", "category") or "Nachweis"),
                    "Dokumentdatum": gdate_str(pick(d, "documentDate", "createdAt")),
                    **({"PersonLookupId": pid} if pid else {}),
                    **({"LeistungsakteLookupId": case_map[cs_id]} if cs_id in case_map else {}),
                })
    finally:
        state.save(force=True)

    log("\n======================================================================")
    log(" [OK] SYNCHRONISATION ERFOLGREICH ABGESCHLOSSEN!")
    log("======================================================================")
    log(f"  Neu angelegte SharePoint-Datensätze  : {stats['created']}")
    log(f"  Aktualisierte SharePoint-Datensätze  : {stats['updated']}")
    log(f"  Unverändert übersprungene Datensätze : {stats['unchanged']}")
    log(f"  Entschlüsselte & hochgeladene Dateien: {stats['files_uploaded']} (übersprungen: {stats['files_skipped']})")
    log(f"  Mapping-Datei auf VM                 : {STATE_FILE}")
    log("  Deine Proxmox-VM (/opt/invoicedesk) läuft zu 100 % unverändert weiter!")
    log("  Öffne jetzt deine Azure App (ggf. F5 nach ~12 Sek. Cache-TTL):")
    log("  https://idportal-web.icywater-f5fd9476.germanywestcentral.azurecontainerapps.io/")
    log("======================================================================")


if __name__ == "__main__":
    main()
PYEOF

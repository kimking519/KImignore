"""Official Baidu Netdisk (Pan) Open Platform API client & two-way Vault sync service.

Docs: https://pan.baidu.com/union/doc/
- OAuth2 Authorization Code + automatic refresh_token renewal
- Recursive listing (listall), dlink download (filemetas), 3-step upload (precreate -> superfile2 -> create)
- Reuses CloudSyncService reconciliation so remote Markdown cards, topics, assets & mobile inbox_drop
  merge cleanly into local SQLite without ever syncing live WAL database files.
"""

from __future__ import annotations

import hashlib
import json
import logging
import tempfile
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx

from app.config import ConfigManager
from app.db.database import utc_now_iso
from app.services.vault_sync import CloudSyncService

logger = logging.getLogger(__name__)

OAUTH_AUTHORIZE_URL = "https://openapi.baidu.com/oauth/2.0/authorize"
OAUTH_TOKEN_URL = "https://openapi.baidu.com/oauth/2.0/token"
XPAN_MULTIMEDIA_URL = "https://pan.baidu.com/rest/2.0/xpan/multimedia"
XPAN_FILE_URL = "https://pan.baidu.com/rest/2.0/xpan/file"
PCS_UPLOAD_URL = "https://d.pcs.baidu.com/rest/2.0/pcs/superfile2"
SLICE_SIZE = 4 * 1024 * 1024  # 4MB standard slice for Baidu Pan API


def _file_md5(path: Path) -> str:
    h = hashlib.md5()
    with path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def _slice_md5s(path: Path) -> list[str]:
    hashes: list[str] = []
    with path.open("rb") as f:
        while chunk := f.read(SLICE_SIZE):
            hashes.append(hashlib.md5(chunk).hexdigest())
    if not hashes:
        hashes.append(hashlib.md5(b"").hexdigest())
    return hashes


class BaiduPanAuthError(RuntimeError):
    """Raised when Baidu Pan credentials or OAuth tokens are missing/expired."""


class BaiduPanClient:
    """Async HTTP client for official Baidu Netdisk Open Platform REST APIs."""

    def __init__(self, config_manager: ConfigManager) -> None:
        self.config_manager = config_manager

    @property
    def cfg(self):
        return self.config_manager.config.sync.baidu_pan

    def callback_url(self) -> str:
        # Official Baidu Pan OAuth2 Out-Of-Band (oob) mode for local/desktop apps:
        # avoids `redirect_uri_mismatch` when users haven't configured a custom callback domain.
        return "oob"

    def build_authorize_url(self, app_key_override: str | None = None) -> str:
        app_key = (app_key_override or self.cfg.app_key).strip()
        if not app_key:
            raise BaiduPanAuthError("请先填写百度网盘开放平台的 AppKey")
        params = {
            "response_type": "code",
            "client_id": app_key,
            "redirect_uri": self.callback_url(),
            "scope": "basic,netdisk",
            "display": "page",
        }
        return f"{OAUTH_AUTHORIZE_URL}?{urlencode(params)}"

    async def exchange_code(self, code: str) -> dict[str, Any]:
        if not self.cfg.app_key or not self.cfg.secret_key:
            raise BaiduPanAuthError("请先在设置中保存 AppKey 与 SecretKey")

        params = {
            "grant_type": "authorization_code",
            "code": code.strip(),
            "client_id": self.cfg.app_key.strip(),
            "client_secret": self.cfg.secret_key.strip(),
            "redirect_uri": self.callback_url(),
        }
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.get(OAUTH_TOKEN_URL, params=params)
        data = resp.json()
        if "access_token" not in data:
            raise BaiduPanAuthError(f"换取授权令牌失败: {data.get('error_description') or data}")

        expires_at = int(time.time()) + int(data.get("expires_in", 2592000)) - 300
        self.config_manager.update(
            {
                "sync": {
                    "baidu_pan": {
                        "access_token": data["access_token"],
                        "refresh_token": data.get("refresh_token", ""),
                        "expires_at": expires_at,
                    }
                }
            }
        )
        return {"authorized": True, "expires_at": expires_at}

    async def ensure_access_token(self) -> str:
        bp = self.cfg
        if not bp.access_token:
            raise BaiduPanAuthError("尚未授权绑定百度网盘账号，请先点击「授权百度网盘」")

        # Auto-refresh if within 1 day of expiration
        if bp.expires_at and int(time.time()) >= bp.expires_at - 86400 and bp.refresh_token:
            await self.refresh_access_token()
        return self.cfg.access_token

    async def refresh_access_token(self) -> str:
        bp = self.cfg
        if not bp.refresh_token or not bp.app_key or not bp.secret_key:
            raise BaiduPanAuthError("刷新令牌缺失，请重新授权百度网盘")

        params = {
            "grant_type": "refresh_token",
            "refresh_token": bp.refresh_token,
            "client_id": bp.app_key.strip(),
            "client_secret": bp.secret_key.strip(),
        }
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.get(OAUTH_TOKEN_URL, params=params)
        data = resp.json()
        if "access_token" not in data:
            raise BaiduPanAuthError(f"自动续期失败，请重新授权: {data.get('error_description') or data}")

        expires_at = int(time.time()) + int(data.get("expires_in", 2592000)) - 300
        self.config_manager.update(
            {
                "sync": {
                    "baidu_pan": {
                        "access_token": data["access_token"],
                        "refresh_token": data.get("refresh_token") or bp.refresh_token,
                        "expires_at": expires_at,
                    }
                }
            }
        )
        return str(data["access_token"])

    async def list_all_files(self, remote_dir: str) -> list[dict[str, Any]]:
        token = await self.ensure_access_token()
        all_items: list[dict[str, Any]] = []
        start = 0

        async with httpx.AsyncClient(timeout=30.0) as client:
            while True:
                params = {
                    "method": "listall",
                    "access_token": token,
                    "path": remote_dir,
                    "recursion": 1,
                    "limit": 1000,
                    "start": start,
                }
                resp = await client.get(XPAN_MULTIMEDIA_URL, params=params)
                data = resp.json()
                errno = int(data.get("errno", 0))
                if errno == -9 or errno == 31066:
                    # Remote directory doesn't exist yet -> treat as empty
                    return []
                if errno != 0:
                    raise RuntimeError(f"百度网盘 listall 错误 (errno={errno}): {data}")

                items = data.get("list") or []
                all_items.extend(items)
                if not data.get("has_more"):
                    break
                start = int(data.get("cursor", start + len(items)))

        return [it for it in all_items if int(it.get("isdir", 0)) == 0]

    async def download_file(self, fs_id: int, dest_path: Path) -> None:
        token = await self.ensure_access_token()
        async with httpx.AsyncClient(timeout=60.0, follow_redirects=True) as client:
            meta_resp = await client.get(
                XPAN_MULTIMEDIA_URL,
                params={
                    "method": "filemetas",
                    "access_token": token,
                    "fsids": json.dumps([fs_id]),
                    "dlink": 1,
                },
            )
            meta = meta_resp.json()
            items = meta.get("list") or []
            if not items or not items[0].get("dlink"):
                raise RuntimeError(f"无法获取文件下载链接 (fs_id={fs_id}): {meta}")

            dlink = items[0]["dlink"]
            dl_resp = await client.get(
                dlink,
                params={"access_token": token},
                headers={"User-Agent": "pan.baidu.com"},
            )
            if dl_resp.status_code >= 400:
                raise RuntimeError(f"下载失败 HTTP {dl_resp.status_code}")
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            dest_path.write_bytes(dl_resp.content)

    async def upload_file(self, local_path: Path, remote_path: str) -> dict[str, Any]:
        token = await self.ensure_access_token()
        size = local_path.stat().st_size
        block_list = _slice_md5s(local_path)
        block_json = json.dumps(block_list)

        async with httpx.AsyncClient(timeout=90.0) as client:
            # Step 1: precreate
            pre_resp = await client.post(
                XPAN_FILE_URL,
                params={"method": "precreate", "access_token": token},
                data={
                    "path": remote_path,
                    "size": str(size),
                    "isdir": "0",
                    "autoinit": "1",
                    "rtype": "3",  # overwrite cleanly
                    "block_list": block_json,
                },
            )
            pre = pre_resp.json()
            if int(pre.get("errno", -1)) != 0:
                raise RuntimeError(f"百度网盘 precreate 失败 ({remote_path}): {pre}")

            uploadid = str(pre.get("uploadid") or "")
            if int(pre.get("return_type", 1)) == 2:
                return pre  # rapid upload hit

            # Step 2: superfile2 chunk upload
            with local_path.open("rb") as f:
                for idx in range(len(block_list)):
                    chunk = f.read(SLICE_SIZE)
                    up_resp = await client.post(
                        PCS_UPLOAD_URL,
                        params={
                            "method": "upload",
                            "access_token": token,
                            "type": "tmpfile",
                            "path": remote_path,
                            "uploadid": uploadid,
                            "partseq": str(idx),
                        },
                        files={"file": (local_path.name, chunk)},
                    )
                    up_data = up_resp.json()
                    if "md5" not in up_data:
                        raise RuntimeError(f"百度网盘分片上传失败 ({remote_path}#{idx}): {up_data}")

            # Step 3: create
            create_resp = await client.post(
                XPAN_FILE_URL,
                params={"method": "create", "access_token": token},
                data={
                    "path": remote_path,
                    "size": str(size),
                    "isdir": "0",
                    "rtype": "3",
                    "uploadid": uploadid,
                    "block_list": block_json,
                },
            )
            created = create_resp.json()
            if int(created.get("errno", -1)) != 0:
                raise RuntimeError(f"百度网盘 create 失败 ({remote_path}): {created}")
            return created


class BaiduPanSyncService:
    """Two-way incremental sync over official Baidu Pan Open API (no desktop client required)."""

    def __init__(self, client: BaiduPanClient, cloud_sync: CloudSyncService, config_manager: ConfigManager) -> None:
        self.client = client
        self.cloud_sync = cloud_sync
        self.config_manager = config_manager

    async def sync_now(self) -> dict[str, Any]:
        bp = self.config_manager.config.sync.baidu_pan
        remote_root = "/" + (bp.remote_dir.strip() or "/apps/KimIgnore").strip("/")
        remote_files = await self.client.list_all_files(remote_root)

        # Map relative path -> remote metadata
        remote_map: dict[str, dict[str, Any]] = {}
        prefix = remote_root + "/"
        for item in remote_files:
            rpath = str(item.get("path") or "")
            if rpath.startswith(prefix):
                rel = rpath[len(prefix) :]
                remote_map[rel] = item

        local_vault = self.cloud_sync.vault_fs.vault_path
        downloaded = 0
        uploaded = 0

        with tempfile.TemporaryDirectory(prefix="kimignore_baidu_") as tmp_dir_str:
            stage_root = Path(tmp_dir_str)
            for sub in ("assets", "cards", "topics", "notes", "inbox_drop", "backups"):
                (stage_root / sub).mkdir(parents=True, exist_ok=True)

            # 1) Download missing or newer remote files into staging area
            for rel, meta in remote_map.items():
                top = rel.split("/", 1)[0]
                if top not in ("assets", "cards", "topics", "notes", "inbox_drop"):
                    continue
                if "/.processed/" in f"/{rel}/":
                    continue
                local_cand = local_vault / rel
                need_dl = not local_cand.exists()
                if not need_dl and top in ("cards", "topics", "notes"):
                    remote_mtime = float(meta.get("server_mtime") or 0)
                    if remote_mtime > local_cand.stat().st_mtime + 2.0:
                        need_dl = True
                if need_dl:
                    await self.client.download_file(int(meta["fs_id"]), stage_root / rel)
                    downloaded += 1

            # 2) Reconcile downloaded files into local Vault & SQLite
            pulled_assets = self.cloud_sync._pull_assets(stage_root)
            pulled_cards = self.cloud_sync._pull_and_reconcile_cards(stage_root)
            pulled_topics = self.cloud_sync._pull_and_reconcile_topics(stage_root)
            pulled_notes = self.cloud_sync._pull_and_reconcile_notes(stage_root)
            ingested_drops = self.cloud_sync._pull_cloud_inbox_drops(stage_root)

            # 3) Hot-backup SQLite into staging backups/
            snap_path = self.cloud_sync._hot_backup_sqlite(stage_root)

            # 4) Push missing or modified local files to Baidu Pan
            for folder in ("assets", "cards", "topics", "notes"):
                src_dir = local_vault / folder
                if not src_dir.exists():
                    continue
                for src in src_dir.rglob("*"):
                    if not src.is_file() or src.name.startswith("."):
                        continue
                    rel = src.relative_to(local_vault).as_posix()
                    rmeta = remote_map.get(rel)
                    need_up = rmeta is None
                    if not need_up:
                        if int(rmeta.get("size", -1)) != src.stat().st_size:
                            need_up = True
                        elif folder in ("cards", "topics", "notes") and _file_md5(src) != str(rmeta.get("md5") or ""):
                            need_up = True
                    if need_up:
                        await self.client.upload_file(src, f"{remote_root}/{rel}")
                        uploaded += 1

            # Upload fresh SQLite hot-backup snapshot
            await self.client.upload_file(snap_path, f"{remote_root}/backups/kimignore_snapshot.db")
            uploaded += 1

        now = utc_now_iso()
        self.config_manager.update({"sync": {"baidu_pan": {"last_sync_at": now}}})
        if pulled_cards > 0 or ingested_drops > 0:
            self.cloud_sync.wake_worker()

        return {
            "ok": True,
            "remote_dir": remote_root,
            "downloaded_files": downloaded,
            "pulled_cards": pulled_cards,
            "pulled_topics": pulled_topics,
            "pulled_notes": pulled_notes,
            "pulled_assets": pulled_assets,
            "ingested_drops": ingested_drops,
            "uploaded_files": uploaded,
            "synced_at": now,
        }

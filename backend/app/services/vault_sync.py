"""Cloud Backup & Multi-Device Sync Engine (Baidu Netdisk / OneDrive / Syncthing compatible).

Design principle:
- Local SQLite (`vault/kimignore.db`) NEVER lives inside the cloud sync folder (zero WAL corruption).
- The cloud sync folder holds human-readable Markdown (`cards/`, `topics/`), immutable `assets/`,
  `inbox_drop/` (for mobile Baidu Netdisk uploads), and safe online SQLite backup snapshots (`backups/`).
"""

from __future__ import annotations

import hashlib
import logging
import re
import shutil
import sqlite3
from pathlib import Path
from typing import Any, Callable

import yaml

from app.config import ConfigManager
from app.db.database import Database, utc_now_iso
from app.services.vault_fs import VaultFS

logger = logging.getLogger(__name__)


def _parse_markdown_with_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    match = re.match(r"^---\r?\n([\s\S]*?)\r?\n---\r?\n?([\s\S]*)$", text)
    if not match:
        return {}, text
    meta = yaml.safe_load(match.group(1)) or {}
    return (meta if isinstance(meta, dict) else {}), match.group(2)


def _extract_section(body: str, heading_keyword: str) -> str:
    pattern = rf"^##\s+[^\n]*{re.escape(heading_keyword)}[^\n]*\r?\n([\s\S]*?)(?=^##\s+|\Z)"
    m = re.search(pattern, body, flags=re.MULTILINE)
    if not m:
        return ""
    content = m.group(1).strip()
    # Strip embedded markdown image link from raw text section
    content = re.sub(r"\n*!\[[^\]]*\]\([^)]+\)\s*$", "", content).strip()
    return content


def _copy_if_newer(src: Path, dst: Path) -> bool:
    if not src.exists() or not src.is_file():
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    if not dst.exists() or src.stat().st_mtime > dst.stat().st_mtime + 1.0 or src.stat().st_size != dst.stat().st_size:
        shutil.copy2(src, dst)
        return True
    return False


class CloudSyncService:
    """Two-way file sync (cards/topics/assets/inbox_drop) + safe online SQLite snapshot backup."""

    def __init__(
        self,
        db: Database,
        vault_fs: VaultFS,
        config_manager: ConfigManager,
        wake_worker: Callable[[], None],
        ingest_drop_file: Callable[[Path], None] | None = None,
    ) -> None:
        self.db = db
        self.vault_fs = vault_fs
        self.config_manager = config_manager
        self.wake_worker = wake_worker
        self.ingest_drop_file = ingest_drop_file

    def sync_now(self, override_dir: str | None = None) -> dict[str, Any]:
        cfg = self.config_manager.config
        raw_dir = (override_dir if override_dir is not None else cfg.sync.cloud_sync_dir).strip()
        if not raw_dir:
            raise ValueError("尚未配置百度网盘/云同步目录路径")

        cloud_root = Path(raw_dir).expanduser().resolve()
        for sub in ("assets", "cards", "topics", "notes", "inbox_drop", "backups"):
            (cloud_root / sub).mkdir(parents=True, exist_ok=True)

        pulled_assets = self._pull_assets(cloud_root)
        pulled_cards = self._pull_and_reconcile_cards(cloud_root)
        pulled_topics = self._pull_and_reconcile_topics(cloud_root)
        pulled_notes = self._pull_and_reconcile_notes(cloud_root)
        ingested_drops = self._pull_cloud_inbox_drops(cloud_root)
        pushed_files = self._push_local_vault(cloud_root)
        backup_path = self._hot_backup_sqlite(cloud_root)

        now = utc_now_iso()
        self.config_manager.update({"sync": {"last_cloud_sync_at": now}})
        if pulled_cards > 0 or ingested_drops > 0:
            self.wake_worker()

        return {
            "ok": True,
            "cloud_sync_dir": str(cloud_root),
            "pulled_cards": pulled_cards,
            "pulled_topics": pulled_topics,
            "pulled_notes": pulled_notes,
            "pulled_assets": pulled_assets,
            "ingested_drops": ingested_drops,
            "pushed_files": pushed_files,
            "backup_snapshot": str(backup_path),
            "synced_at": now,
        }

    def _pull_assets(self, cloud_root: Path) -> int:
        count = 0
        cloud_assets = cloud_root / "assets"
        local_assets = self.vault_fs.vault_path / "assets"
        for src in cloud_assets.rglob("*"):
            if not src.is_file() or src.name.startswith("."):
                continue
            rel = src.relative_to(cloud_assets)
            dst = local_assets / rel
            if not dst.exists():
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
                count += 1
        return count

    def _pull_and_reconcile_cards(self, cloud_root: Path) -> int:
        count = 0
        cloud_cards = cloud_root / "cards"
        local_cards = self.vault_fs.vault_path / "cards"

        for md_file in cloud_cards.rglob("*.md"):
            if not md_file.is_file() or md_file.name.startswith("."):
                continue
            try:
                content = md_file.read_text(encoding="utf-8")
                meta, body = _parse_markdown_with_frontmatter(content)
                card_id = str(meta.get("id") or "").strip()
                if not card_id:
                    continue

                rel = md_file.relative_to(cloud_cards)
                local_md = local_cards / rel
                rel_md_str = (Path("cards") / rel).as_posix()

                updated_at = str(meta.get("updated_at") or meta.get("created_at") or utc_now_iso())
                created_at = str(meta.get("created_at") or updated_at)

                with self.db.read() as conn:
                    existing = conn.execute("SELECT id, updated_at, deleted_at FROM cards WHERE id = ?", (card_id,)).fetchone()

                if existing is not None:
                    # Skip if local copy is equally new or newer
                    if str(existing["updated_at"]) >= updated_at:
                        continue

                user_note = _extract_section(body, "我的批注")
                highlight_raw = _extract_section(body, "截图高亮重点")
                highlight_text = "\n".join(
                    line.lstrip("> ").strip() for line in highlight_raw.splitlines()
                ).strip()
                main_text = _extract_section(body, "原始摘录")

                title = str(meta.get("title") or "").strip()
                card_type = str(meta.get("type") or "spark")
                if card_type not in ("quote", "concept", "case", "spark"):
                    card_type = "spark"
                input_kind = str(meta.get("input_kind") or "text")
                if input_kind not in ("text", "screenshot", "mixed"):
                    input_kind = "text"
                ai_status = str(meta.get("ai_status") or "enriched")
                source_book = str(meta.get("source_book") or "")
                image_path = str(meta.get("image_asset") or "")
                pinned = 1 if meta.get("user_pinned_meta") else 0
                tags = meta.get("tags") if isinstance(meta.get("tags"), list) else []
                topics = meta.get("topics") if isinstance(meta.get("topics"), list) else []

                content_hash = hashlib.sha256(f"{card_id}:{main_text}:{user_note}".encode("utf-8")).hexdigest()

                # Copy markdown locally
                local_md.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(md_file, local_md)

                with self.db.transaction() as conn:
                    if existing is None:
                        conn.execute(
                            """
                            INSERT INTO cards (
                                id, content_hash, input_kind, card_type, ai_status, title,
                                raw_text, user_note, ocr_text, highlight_text, cleaned_text,
                                source_book, image_path, md_path, user_pinned_meta, deleted_at,
                                created_at, updated_at
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, '', ?, ?, ?, ?, ?, ?, '', ?, ?)
                            """,
                            (
                                card_id,
                                content_hash,
                                input_kind,
                                card_type,
                                ai_status,
                                title,
                                main_text,
                                user_note,
                                highlight_text,
                                main_text,
                                source_book,
                                image_path,
                                rel_md_str,
                                pinned,
                                created_at,
                                updated_at,
                            ),
                        )
                        # Queue local ONNX embedding so pulled cards become semantically searchable immediately
                        self.db.enqueue_job(conn, "embed", card_id)
                    else:
                        conn.execute(
                            """
                            UPDATE cards
                            SET title = ?, card_type = ?, ai_status = ?, user_note = ?,
                                highlight_text = ?, cleaned_text = ?, source_book = ?,
                                image_path = ?, md_path = ?, user_pinned_meta = ?, updated_at = ?
                            WHERE id = ?
                            """,
                            (
                                title,
                                card_type,
                                ai_status,
                                user_note,
                                highlight_text,
                                main_text,
                                source_book,
                                image_path,
                                rel_md_str,
                                pinned,
                                updated_at,
                                card_id,
                            ),
                        )

                    if tags:
                        self.db.set_card_tags(conn, card_id, [str(t) for t in tags])
                    for slug in topics:
                        s = str(slug).strip()
                        if s:
                            exists_t = conn.execute("SELECT slug FROM topics WHERE slug = ?", (s,)).fetchone()
                            if exists_t:
                                conn.execute(
                                    "INSERT OR IGNORE INTO topic_cards (topic_slug, card_id, relevance, is_pinned) VALUES (?, ?, 1.0, 0)",
                                    (s, card_id),
                                )
                    self.db.sync_card_fts(conn, card_id)
                count += 1
            except Exception as exc:
                logger.warning("Failed to reconcile cloud card %s: %s", md_file, exc)

        return count

    def _pull_and_reconcile_topics(self, cloud_root: Path) -> int:
        count = 0
        cloud_topics = cloud_root / "topics"
        local_topics = self.vault_fs.vault_path / "topics"

        for md_file in cloud_topics.glob("*.md"):
            if not md_file.is_file() or md_file.name.startswith("."):
                continue
            try:
                content = md_file.read_text(encoding="utf-8")
                meta, body = _parse_markdown_with_frontmatter(content)
                slug = str(meta.get("slug") or md_file.stem).strip()
                title = str(meta.get("title") or slug).strip()
                updated_at = str(meta.get("last_synthesized_at") or utc_now_iso())
                rel_md = (Path("topics") / md_file.name).as_posix()

                with self.db.read() as conn:
                    existing = conn.execute("SELECT updated_at FROM topics WHERE slug = ?", (slug,)).fetchone()
                if existing and str(existing["updated_at"]) >= updated_at:
                    continue

                local_topics.mkdir(parents=True, exist_ok=True)
                shutil.copy2(md_file, local_topics / md_file.name)

                summary = ""
                for line in body.splitlines():
                    s = line.strip()
                    if s and not s.startswith("#") and not s.startswith("-"):
                        summary = s[:200]
                        break

                with self.db.transaction() as conn:
                    conn.execute(
                        """
                        INSERT INTO topics (slug, title, summary, md_path, dirty, new_cards_since_synth, card_count, updated_at)
                        VALUES (?, ?, ?, ?, 0, 0, ?, ?)
                        ON CONFLICT(slug) DO UPDATE SET
                            title = excluded.title,
                            summary = excluded.summary,
                            md_path = excluded.md_path,
                            updated_at = excluded.updated_at
                        """,
                        (slug, title, summary, rel_md, int(meta.get("card_count") or 0), updated_at),
                    )
                    conn.execute(
                        """
                        UPDATE topics SET card_count = (
                            SELECT COUNT(*) FROM topic_cards tc
                            JOIN cards c ON c.id = tc.card_id
                            WHERE tc.topic_slug = topics.slug AND c.deleted_at = ''
                        ) WHERE slug = ?
                        """,
                        (slug,),
                    )
                count += 1
            except Exception as exc:
                logger.warning("Failed to reconcile cloud topic %s: %s", md_file, exc)

        return count

    def _pull_and_reconcile_notes(self, cloud_root: Path) -> int:
        count = 0
        cloud_notes = cloud_root / "notes"
        if not cloud_notes.exists():
            return 0
        local_notes = self.vault_fs.vault_path / "notes"
        local_notes.mkdir(parents=True, exist_ok=True)

        for md_file in cloud_notes.glob("*.md"):
            if not md_file.is_file() or md_file.name.startswith("."):
                continue
            try:
                content = md_file.read_text(encoding="utf-8")
                meta, body = _parse_markdown_with_frontmatter(content)
                note_id = str(meta.get("id") or md_file.stem).strip()
                if not note_id:
                    continue

                updated_at = str(meta.get("updated_at") or meta.get("created_at") or utc_now_iso())
                created_at = str(meta.get("created_at") or updated_at)

                with self.db.read() as conn:
                    existing = conn.execute("SELECT updated_at FROM notes WHERE id = ?", (note_id,)).fetchone()
                if existing is not None and str(existing["updated_at"]) >= updated_at:
                    continue

                shutil.copy2(md_file, local_notes / md_file.name)
                rel_md = (Path("notes") / md_file.name).as_posix()

                title = str(meta.get("title") or "未命名笔记").strip()
                icon = str(meta.get("icon") or "📝").strip()
                parent_id = str(meta.get("parent_id") or "").strip()
                sort_order = int(meta.get("sort_order", 100))
                is_pinned = 1 if meta.get("is_pinned") else 0
                deleted_at = str(meta.get("deleted_at") or "").strip()

                with self.db.transaction() as conn:
                    conn.execute(
                        """
                        INSERT INTO notes (
                            id, parent_id, title, icon, content_md, sort_order,
                            is_pinned, md_path, deleted_at, created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(id) DO UPDATE SET
                            parent_id = excluded.parent_id,
                            title = excluded.title,
                            icon = excluded.icon,
                            content_md = excluded.content_md,
                            sort_order = excluded.sort_order,
                            is_pinned = excluded.is_pinned,
                            md_path = excluded.md_path,
                            deleted_at = excluded.deleted_at,
                            updated_at = excluded.updated_at
                        """,
                        (
                            note_id,
                            parent_id,
                            title,
                            icon,
                            body.strip(),
                            sort_order,
                            is_pinned,
                            rel_md,
                            deleted_at,
                            created_at,
                            updated_at,
                        ),
                    )
                count += 1
            except Exception as exc:
                logger.warning("Failed to reconcile cloud note %s: %s", md_file, exc)

        return count

    def _pull_cloud_inbox_drops(self, cloud_root: Path) -> int:
        """Ingest files dropped into cloud_root/inbox_drop/ (e.g. uploaded from mobile Baidu Netdisk App)."""
        if self.ingest_drop_file is None:
            return 0
        count = 0
        cloud_drop = cloud_root / "inbox_drop"
        local_drop = self.vault_fs.vault_path / "inbox_drop"
        local_drop.mkdir(parents=True, exist_ok=True)
        processed = cloud_drop / ".processed"
        processed.mkdir(parents=True, exist_ok=True)

        for item in list(cloud_drop.iterdir()):
            if not item.is_file() or item.name.startswith("."):
                continue
            dst = local_drop / item.name
            shutil.copy2(item, dst)
            self.ingest_drop_file(dst)
            shutil.move(str(item), str(processed / item.name))
            count += 1
        return count

    def _push_local_vault(self, cloud_root: Path) -> int:
        pushed = 0
        local_root = self.vault_fs.vault_path
        for folder in ("assets", "cards", "topics", "notes"):
            src_dir = local_root / folder
            if not src_dir.exists():
                continue
            for src in src_dir.rglob("*"):
                if not src.is_file() or src.name.startswith("."):
                    continue
                rel = src.relative_to(local_root)
                if _copy_if_newer(src, cloud_root / rel):
                    pushed += 1
        return pushed

    def _hot_backup_sqlite(self, cloud_root: Path) -> Path:
        """Use SQLite's official online backup API to write a 100% consistent snapshot with zero lock corruption."""
        backups_dir = cloud_root / "backups"
        backups_dir.mkdir(parents=True, exist_ok=True)
        tmp_snap = backups_dir / ".kimignore_snapshot.tmp"
        final_snap = backups_dir / "kimignore_snapshot.db"

        src_conn = sqlite3.connect(str(self.db.db_path), timeout=30.0)
        dst_conn = sqlite3.connect(str(tmp_snap))
        try:
            src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
            src_conn.close()

        shutil.move(str(tmp_snap), str(final_snap))
        return final_snap

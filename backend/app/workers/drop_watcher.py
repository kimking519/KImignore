"""Directory watcher for vault/inbox_drop/ (supports folder-sync / future Android Syncthing & WebDAV drops)."""

from __future__ import annotations

import hashlib
import json
import logging
import shutil
import threading
import time
from pathlib import Path
from typing import Callable

from ulid import ULID
from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer

from app.config import ConfigManager
from app.db.database import Database, utc_now_iso
from app.services.vault_fs import VaultFS

logger = logging.getLogger(__name__)

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
TEXT_EXTS = {".txt", ".md"}


class _DropHandler(FileSystemEventHandler):
    def __init__(self, on_file: Callable[[Path], None]) -> None:
        self._on_file = on_file

    def on_created(self, event: FileSystemEvent) -> None:
        if not event.is_directory:
            self._on_file(Path(str(event.src_path)))

    def on_moved(self, event: FileSystemEvent) -> None:
        if not event.is_directory and getattr(event, "dest_path", None):
            self._on_file(Path(str(event.dest_path)))


class InboxDropWatcher:
    """Watches vault/inbox_drop/ for synced text, image, or JSON drop files and ingests them automatically."""

    def __init__(
        self,
        db: Database,
        vault_fs: VaultFS,
        config_manager: ConfigManager,
        wake_worker: Callable[[], None],
    ) -> None:
        self.db = db
        self.vault_fs = vault_fs
        self.config_manager = config_manager
        self.wake_worker = wake_worker
        self._observer: Observer | None = None
        self._lock = threading.Lock()

    @property
    def drop_dir(self) -> Path:
        return self.config_manager.config.inbox_drop_dir

    @property
    def processed_dir(self) -> Path:
        d = self.drop_dir / ".processed"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def start(self) -> None:
        self.drop_dir.mkdir(parents=True, exist_ok=True)
        # Process any files that arrived while app was closed
        for p in list(self.drop_dir.iterdir()):
            if p.is_file() and not p.name.startswith("."):
                self._ingest_path_safe(p)

        observer = Observer()
        observer.schedule(_DropHandler(self._schedule_ingest), str(self.drop_dir), recursive=False)
        observer.daemon = True
        observer.start()
        self._observer = observer
        logger.info("Watching inbox_drop directory: %s", self.drop_dir)

    def stop(self) -> None:
        if self._observer is not None:
            self._observer.stop()
            self._observer.join(timeout=3.0)
            self._observer = None

    def _schedule_ingest(self, path: Path) -> None:
        if path.name.startswith(".") or path.parent.name == ".processed":
            return
        # Short delay so sync clients finish writing file bytes before reading
        threading.Timer(0.6, self._ingest_path_safe, args=(path,)).start()

    def _ingest_path_safe(self, path: Path) -> None:
        with self._lock:
            if not path.exists() or not path.is_file():
                return
            ext = path.suffix.lower()
            if ext not in IMAGE_EXTS and ext not in TEXT_EXTS and ext != ".json":
                return

            try:
                raw_text = ""
                user_note = ""
                source_book = self.config_manager.config.current_book.strip()
                image_bytes = b""
                linked_image_path: Path | None = None

                if ext in TEXT_EXTS:
                    raw_text = path.read_text(encoding="utf-8", errors="replace").strip()
                elif ext in IMAGE_EXTS:
                    image_bytes = path.read_bytes()
                elif ext == ".json":
                    data = json.loads(path.read_text(encoding="utf-8"))
                    raw_text = str(data.get("raw_text") or data.get("text") or "").strip()
                    user_note = str(data.get("user_note") or data.get("note") or "").strip()
                    source_book = str(data.get("source_book") or data.get("book") or source_book).strip()
                    img_name = str(data.get("image_file") or "").strip()
                    if img_name:
                        cand = self.drop_dir / img_name
                        if cand.exists() and cand.is_file():
                            image_bytes = cand.read_bytes()
                            linked_image_path = cand

                if not raw_text and not user_note and not image_bytes:
                    return

                self._persist_drop(raw_text, user_note, source_book, image_bytes)

                # Archive consumed drop files so they won't re-trigger
                ts = int(time.time())
                shutil.move(str(path), str(self.processed_dir / f"{ts}_{path.name}"))
                if linked_image_path and linked_image_path.exists():
                    shutil.move(
                        str(linked_image_path),
                        str(self.processed_dir / f"{ts}_{linked_image_path.name}"),
                    )
                logger.info("Ingested drop file: %s", path.name)
            except Exception as exc:
                logger.warning("Failed to ingest drop file %s: %s", path.name, exc)

    def _persist_drop(self, raw_text: str, user_note: str, source_book: str, image_bytes: bytes) -> str:
        hasher = hashlib.sha256()
        hasher.update(raw_text.encode("utf-8"))
        hasher.update(b"\x00")
        hasher.update(user_note.encode("utf-8"))
        hasher.update(b"\x00")
        hasher.update(image_bytes)
        content_hash = hasher.hexdigest()

        with self.db.read() as conn:
            dup = conn.execute("SELECT id FROM cards WHERE content_hash = ? LIMIT 1", (content_hash,)).fetchone()
            if dup:
                return str(dup["id"])

        card_id = f"card_{ULID()}"
        now = utc_now_iso()
        if image_bytes and (raw_text or user_note):
            input_kind = "mixed"
        elif image_bytes:
            input_kind = "screenshot"
        else:
            input_kind = "text"

        image_path = self.vault_fs.save_screenshot(card_id, image_bytes, now) if image_bytes else ""
        prov_src = user_note or raw_text
        prov_title = prov_src.splitlines()[0][:32] if prov_src else "同步截图（OCR 识别中…）"

        card_dict = {
            "id": card_id,
            "content_hash": content_hash,
            "input_kind": input_kind,
            "card_type": "spark",
            "ai_status": "raw",
            "title": prov_title,
            "raw_text": raw_text,
            "user_note": user_note,
            "ocr_text": "",
            "highlight_text": "",
            "cleaned_text": "",
            "source_book": source_book,
            "image_path": image_path,
            "md_path": "",
            "user_pinned_meta": 0,
            "created_at": now,
            "updated_at": now,
        }
        card_dict["md_path"] = self.vault_fs.write_card_markdown(card_dict, [], [], [])

        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO cards (
                    id, content_hash, input_kind, card_type, ai_status, title,
                    raw_text, user_note, ocr_text, highlight_text, cleaned_text,
                    source_book, image_path, md_path, user_pinned_meta, created_at, updated_at
                ) VALUES (
                    :id, :content_hash, :input_kind, :card_type, :ai_status, :title,
                    :raw_text, :user_note, :ocr_text, :highlight_text, :cleaned_text,
                    :source_book, :image_path, :md_path, :user_pinned_meta, :created_at, :updated_at
                )
                """,
                card_dict,
            )
            self.db.sync_card_fts(conn, card_id)
            self.db.enqueue_job(conn, "ocr" if image_bytes else "embed", card_id)

        self.wake_worker()
        return card_id

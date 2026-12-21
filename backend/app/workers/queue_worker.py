"""SQLite-backed persistent async job queue worker (OCR -> Embed -> Cloud Enrich -> Topic Wiki)."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable

from app.config import ConfigManager
from app.db.database import Database, utc_now_iso
from app.services.embed_engine import LocalEmbeddingEngine
from app.services.llm_client import LLMNotConfiguredError, LLMTransientError
from app.services.ocr_engine import LocalOCREngine
from app.services.vault_fs import VaultFS
from app.services.weaver import KnowledgeWeaver

logger = logging.getLogger(__name__)

EventCallback = Callable[[dict[str, Any]], Awaitable[None]]


def _future_iso(seconds: int) -> str:
    return (datetime.now(timezone.utc).astimezone() + timedelta(seconds=seconds)).isoformat(timespec="seconds")


class QueueWorker:
    """Polls SQLite `jobs` table and drives the offline-first hybrid AI pipeline."""

    def __init__(
        self,
        db: Database,
        vault_fs: VaultFS,
        ocr_engine: LocalOCREngine,
        embed_engine: LocalEmbeddingEngine,
        config_manager: ConfigManager,
        on_event: EventCallback | None = None,
    ) -> None:
        self.db = db
        self.vault_fs = vault_fs
        self.ocr_engine = ocr_engine
        self.embed_engine = embed_engine
        self.config_manager = config_manager
        self.on_event = on_event
        self._stop_event = asyncio.Event()
        self._wake_event = asyncio.Event()
        self._task: asyncio.Task | None = None

    def wake(self) -> None:
        self._wake_event.set()

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._stop_event.clear()
            self._reset_stuck_jobs()
            self._task = asyncio.create_task(self._run_loop(), name="kimignore-queue-worker")

    async def stop(self) -> None:
        self._stop_event.set()
        self._wake_event.set()
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    def _reset_stuck_jobs(self) -> None:
        """Recover jobs left in `running` state after an unexpected shutdown."""
        with self.db.transaction() as conn:
            conn.execute("UPDATE jobs SET status = 'pending' WHERE status = 'running'")

    def resume_deferred_jobs(self) -> int:
        """Called when user updates API key or clicks retry to wake deferred enrich jobs."""
        now = utc_now_iso()
        with self.db.transaction() as conn:
            cur = conn.execute(
                "UPDATE jobs SET status = 'pending', next_run_at = ? WHERE status = 'deferred'",
                (now,),
            )
            count = cur.rowcount
        if count > 0:
            self.wake()
        return count

    async def _emit(self, event_type: str, payload: dict[str, Any]) -> None:
        if self.on_event:
            try:
                await self.on_event({"event": event_type, **payload})
            except Exception:
                pass

    def _claim_next_job(self) -> dict[str, Any] | None:
        now = utc_now_iso()
        with self.db.transaction() as conn:
            row = conn.execute(
                """
                SELECT * FROM jobs
                WHERE status IN ('pending', 'deferred') AND next_run_at <= ?
                ORDER BY
                    CASE job_type
                        WHEN 'ocr' THEN 1
                        WHEN 'embed' THEN 2
                        WHEN 'enrich' THEN 3
                        ELSE 4
                    END ASC,
                    id ASC
                LIMIT 1
                """,
                (now,),
            ).fetchone()
            if row is None:
                return None
            conn.execute(
                "UPDATE jobs SET status = 'running', attempts = attempts + 1 WHERE id = ?",
                (row["id"],),
            )
            return dict(row)

    async def process_one_job(self) -> bool:
        """Process a single pending job if available. Returns True if a job was processed."""
        job = self._claim_next_job()
        if job is None:
            return False

        job_id = int(job["id"])
        job_type = str(job["job_type"])
        target_id = str(job["target_id"])
        attempts = int(job["attempts"]) + 1

        try:
            if job_type == "ocr":
                await self._handle_ocr(target_id)
            elif job_type == "embed":
                await self._handle_embed(target_id)
            elif job_type == "enrich":
                await self._handle_enrich(target_id)
            elif job_type == "synthesize_topic":
                await self._handle_synthesize_topic(target_id)
            else:
                logger.warning("Unknown job_type: %s", job_type)

            with self.db.transaction() as conn:
                conn.execute("UPDATE jobs SET status = 'done', last_error = '' WHERE id = ?", (job_id,))
        except LLMNotConfiguredError as exc:
            # Graceful offline degradation: defer until API key is set (check again in 10 min)
            logger.info("Job %d (%s/%s) deferred: %s", job_id, job_type, target_id, exc)
            with self.db.transaction() as conn:
                conn.execute(
                    "UPDATE jobs SET status = 'deferred', next_run_at = ?, last_error = ? WHERE id = ?",
                    (_future_iso(600), str(exc), job_id),
                )
                if job_type == "enrich":
                    conn.execute(
                        "UPDATE cards SET ai_status = 'deferred', updated_at = ? WHERE id = ?",
                        (utc_now_iso(), target_id),
                    )
        except LLMTransientError as exc:
            backoff = min(60 * (2 ** min(attempts, 5)), 1800)
            logger.warning("Transient error on job %d (%s/%s), retry in %ds: %s", job_id, job_type, target_id, backoff, exc)
            with self.db.transaction() as conn:
                conn.execute(
                    "UPDATE jobs SET status = 'deferred', next_run_at = ?, last_error = ? WHERE id = ?",
                    (_future_iso(backoff), str(exc)[:500], job_id),
                )
                if job_type == "enrich":
                    conn.execute(
                        "UPDATE cards SET ai_status = 'deferred', updated_at = ? WHERE id = ?",
                        (utc_now_iso(), target_id),
                    )
        except Exception as exc:
            logger.exception("Job %d (%s/%s) failed: %s", job_id, job_type, target_id, exc)
            status = "failed" if attempts >= 3 else "pending"
            next_run = _future_iso(15 * attempts)
            with self.db.transaction() as conn:
                conn.execute(
                    "UPDATE jobs SET status = ?, next_run_at = ?, last_error = ? WHERE id = ?",
                    (status, next_run, str(exc)[:500], job_id),
                )
                if status == "failed" and job_type in ("ocr", "embed", "enrich"):
                    conn.execute(
                        "UPDATE cards SET ai_status = 'failed', updated_at = ? WHERE id = ?",
                        (utc_now_iso(), target_id),
                    )
        return True

    async def _handle_ocr(self, card_id: str) -> None:
        with self.db.read() as conn:
            row = conn.execute("SELECT * FROM cards WHERE id = ?", (card_id,)).fetchone()
        if row is None or not row["image_path"]:
            return

        abs_img = self.vault_fs.vault_path / row["image_path"]
        ocr_res = await asyncio.to_thread(self.ocr_engine.extract, abs_img)
        now = utc_now_iso()

        with self.db.transaction() as conn:
            conn.execute(
                """
                UPDATE cards
                SET ocr_text = ?, highlight_text = ?, ai_status = 'ocr_done', updated_at = ?
                WHERE id = ?
                """,
                (ocr_res.full_text, ocr_res.highlight_text, now, card_id),
            )
            self.db.sync_card_fts(conn, card_id)
            updated = dict(conn.execute("SELECT * FROM cards WHERE id = ?", (card_id,)).fetchone())
            md_path = self.vault_fs.write_card_markdown(
                updated,
                self.db.get_card_tags(conn, card_id),
                self.db.get_card_topics(conn, card_id),
                self.db.get_card_links(conn, card_id),
            )
            conn.execute("UPDATE cards SET md_path = ? WHERE id = ?", (md_path, card_id))
            self.db.enqueue_job(conn, "embed", card_id)

        await self._emit(
            "card_ocr_done",
            {"card_id": card_id, "lines": ocr_res.line_count, "elapsed_ms": ocr_res.elapsed_ms},
        )

    async def _handle_embed(self, card_id: str) -> None:
        with self.db.read() as conn:
            row = conn.execute("SELECT * FROM cards WHERE id = ?", (card_id,)).fetchone()
        if row is None:
            return

        parts = [row["title"], row["user_note"], row["highlight_text"], row["raw_text"], row["ocr_text"]]
        embed_text = "\n".join(p.strip() for p in parts if p and p.strip())
        now = utc_now_iso()

        if embed_text:
            vec = await asyncio.to_thread(self.embed_engine.encode_one, embed_text[:2000])
            with self.db.transaction() as conn:
                self.embed_engine.save_card_embedding(conn, card_id, vec)
                conn.execute(
                    "UPDATE cards SET ai_status = 'embedded', updated_at = ? WHERE id = ?",
                    (now, card_id),
                )
                self.db.sync_card_fts(conn, card_id)
                self.db.enqueue_job(conn, "enrich", card_id)
        else:
            with self.db.transaction() as conn:
                conn.execute("UPDATE cards SET ai_status = 'embedded', updated_at = ? WHERE id = ?", (now, card_id))

        await self._emit("card_embedded", {"card_id": card_id})

    async def _handle_enrich(self, card_id: str) -> None:
        weaver = KnowledgeWeaver(self.db, self.vault_fs, self.embed_engine, self.config_manager.config)
        res = await weaver.enrich_card(card_id)
        await self._emit("card_enriched", res)

    async def _handle_synthesize_topic(self, slug: str) -> None:
        weaver = KnowledgeWeaver(self.db, self.vault_fs, self.embed_engine, self.config_manager.config)
        res = await weaver.synthesize_topic(slug)
        await self._emit("topic_updated", res)

    async def _run_loop(self) -> None:
        logger.info("KimIgnore async queue worker started.")
        while not self._stop_event.is_set():
            did_work = await self.process_one_job()
            if did_work:
                continue
            self._wake_event.clear()
            try:
                await asyncio.wait_for(self._wake_event.wait(), timeout=2.0)
            except asyncio.TimeoutError:
                pass
        logger.info("KimIgnore async queue worker stopped.")

"""FastAPI REST & WebSocket routes for KimIgnore."""

from __future__ import annotations

import hashlib
import re
import socket
from typing import Any

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import HTMLResponse
from ulid import ULID

from app.config import LLMSettings
from app.db.database import utc_now_iso
from app.services.baidu_pan import BaiduPanAuthError
from app.services.llm_client import CloudLLMClient, LLMNotConfiguredError
from app.models.schemas import (
    CardListResponse,
    CardOut,
    CardPatchRequest,
    InboxResponse,
    NoteCreateRequest,
    NoteDetailOut,
    NotePatchRequest,
    NoteSummaryOut,
    SearchRequest,
    SearchResponse,
    SettingsPatchRequest,
    TopicDetailOut,
    TopicSummaryOut,
    WritingAmmoRequest,
    WritingAmmoResponse,
)
from app.services.search import build_card_out

router = APIRouter(prefix="/api/v1")


def get_state():
    from app.main import app_state

    return app_state


def _detect_lan_ip() -> str:
    # Prefer real LAN IPv4 (192.168.x.x / 10.x.x.x / 172.16-31.x.x), avoiding VPN/TUN 198.18.x.x
    try:
        candidates: list[str] = []
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip.startswith(("127.", "169.254.", "198.18.")):
                continue
            candidates.append(ip)
        for prefix in ("192.168.", "10.", "172."):
            for ip in candidates:
                if ip.startswith(prefix):
                    return ip
        if candidates:
            return candidates[0]
    except OSError:
        pass
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def verify_lan_token(
    request: Request,
    x_kim_token: str | None = Header(default=None),
    state=Depends(get_state),
) -> None:
    cfg = state.config_manager.config
    client_host = request.client.host if request.client else "127.0.0.1"
    is_local = client_host in ("127.0.0.1", "::1", "localhost", "testclient")
    if cfg.sync.enable_lan and cfg.sync.lan_token:
        if not is_local and x_kim_token != cfg.sync.lan_token:
            raise HTTPException(status_code=401, detail="Missing or invalid X-Kim-Token")
        if is_local and x_kim_token and x_kim_token != cfg.sync.lan_token:
            raise HTTPException(status_code=401, detail="Invalid X-Kim-Token")


@router.get("/network/info")
def network_info(state=Depends(get_state)) -> dict[str, Any]:
    cfg = state.config_manager.config
    lan_ip = _detect_lan_ip()
    port = cfg.port
    mobile_url = f"http://{lan_ip}:{port}/?mode=mobile&token={cfg.sync.lan_token}"
    api_base = f"http://{lan_ip}:{port}"
    return {
        "lan_ip": lan_ip,
        "port": port,
        "enable_lan": cfg.sync.enable_lan,
        "lan_token": cfg.sync.lan_token,
        "api_base": api_base,
        "mobile_pwa_url": mobile_url,
    }


@router.get("/health")
def health(state=Depends(get_state)) -> dict[str, Any]:
    with state.db.read() as conn:
        cards_cnt = conn.execute("SELECT COUNT(*) FROM cards WHERE deleted_at = ''").fetchone()[0]
        notes_cnt = conn.execute("SELECT COUNT(*) FROM notes WHERE deleted_at = ''").fetchone()[0]
        trash_cards = conn.execute("SELECT COUNT(*) FROM cards WHERE deleted_at != ''").fetchone()[0]
        trash_notes = conn.execute("SELECT COUNT(*) FROM notes WHERE deleted_at != ''").fetchone()[0]
        topics_cnt = conn.execute("SELECT COUNT(*) FROM topics").fetchone()[0]
        pending_jobs = conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE status IN ('pending', 'running', 'deferred')"
        ).fetchone()[0]
    cfg = state.config_manager.config
    return {
        "status": "ok",
        "vault_dir": str(cfg.vault_path),
        "llm_enabled": bool(cfg.llm.enabled),
        "llm_configured": bool(cfg.llm.enabled and cfg.llm.api_key.strip()),
        "llm_model": cfg.llm.model,
        "cards_count": cards_cnt,
        "notes_count": notes_cnt,
        "trash_count": int(trash_cards) + int(trash_notes),
        "topics_count": topics_cnt,
        "pending_jobs": pending_jobs,
    }


@router.post("/inbox", response_model=InboxResponse, dependencies=[Depends(verify_lan_token)])
async def ingest_inbox(
    raw_text: str = Form(default=""),
    user_note: str = Form(default=""),
    source_book: str = Form(default=""),
    image: UploadFile | None = File(default=None),
    state=Depends(get_state),
) -> InboxResponse:
    """Instant-drop ingestion endpoint (<50ms local persist + async queue dispatch)."""
    image_bytes = await image.read() if image is not None else b""
    clean_raw = raw_text.strip()
    clean_note = user_note.strip()
    clean_book = source_book.strip() or state.config_manager.config.current_book.strip()

    if not clean_raw and not clean_note and not image_bytes:
        raise HTTPException(status_code=400, detail="Provide at least raw_text, user_note, or image")

    # Content hash for accidental double-paste deduplication
    hasher = hashlib.sha256()
    hasher.update(clean_raw.encode("utf-8"))
    hasher.update(b"\x00")
    hasher.update(clean_note.encode("utf-8"))
    hasher.update(b"\x00")
    hasher.update(image_bytes)
    content_hash = hasher.hexdigest()

    with state.db.read() as conn:
        dup = conn.execute(
            "SELECT * FROM cards WHERE content_hash = ? AND deleted_at = '' LIMIT 1",
            (content_hash,),
        ).fetchone()
        if dup:
            return InboxResponse(
                card_id=dup["id"],
                ai_status=dup["ai_status"],
                input_kind=dup["input_kind"],
                deduplicated=True,
                image_path=dup["image_path"],
                md_path=dup["md_path"],
                created_at=dup["created_at"],
            )

    card_id = f"card_{ULID()}"
    now = utc_now_iso()

    if image_bytes and (clean_raw or clean_note):
        input_kind = "mixed"
    elif image_bytes:
        input_kind = "screenshot"
    else:
        input_kind = "text"

    image_path = ""
    if image_bytes:
        image_path = state.vault_fs.save_screenshot(card_id, image_bytes, now)

    # Initial provisional title so card is readable immediately before AI enrichment
    provisional_src = clean_note or clean_raw
    provisional_title = provisional_src.splitlines()[0][:32] if provisional_src else "书页截图（OCR 识别中…）"

    card_dict = {
        "id": card_id,
        "content_hash": content_hash,
        "input_kind": input_kind,
        "card_type": "spark",
        "ai_status": "raw",
        "title": provisional_title,
        "raw_text": clean_raw,
        "user_note": clean_note,
        "ocr_text": "",
        "highlight_text": "",
        "cleaned_text": "",
        "source_book": clean_book,
        "image_path": image_path,
        "md_path": "",
        "user_pinned_meta": 0,
        "created_at": now,
        "updated_at": now,
    }
    md_path = state.vault_fs.write_card_markdown(card_dict, [], [], [])
    card_dict["md_path"] = md_path

    with state.db.transaction() as conn:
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
        state.db.sync_card_fts(conn, card_id)
        if image_bytes:
            state.db.enqueue_job(conn, "ocr", card_id)
        else:
            state.db.enqueue_job(conn, "embed", card_id)

    state.worker.wake()

    return InboxResponse(
        card_id=card_id,
        ai_status="raw",
        input_kind=input_kind,
        deduplicated=False,
        image_path=image_path,
        md_path=md_path,
        created_at=now,
    )


@router.get("/cards", response_model=CardListResponse)
def list_cards(
    limit: int = Query(default=30, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    card_type: str | None = None,
    source_book: str | None = None,
    tag: str | None = None,
    topic: str | None = None,
    ai_status: str | None = None,
    state=Depends(get_state),
) -> CardListResponse:
    where: list[str] = ["c.deleted_at = ''"]
    params: list[Any] = []
    joins: list[str] = []

    if card_type:
        where.append("c.card_type = ?")
        params.append(card_type)
    if source_book:
        where.append("c.source_book LIKE ?")
        params.append(f"%{source_book}%")
    if ai_status:
        where.append("c.ai_status = ?")
        params.append(ai_status)
    if tag:
        joins.append("JOIN card_tags ct ON ct.card_id = c.id JOIN tags t ON t.id = ct.tag_id")
        where.append("LOWER(t.name) = LOWER(?)")
        params.append(tag)
    if topic:
        joins.append("JOIN topic_cards tc ON tc.card_id = c.id")
        where.append("tc.topic_slug = ?")
        params.append(topic)

    join_sql = " ".join(joins)
    where_sql = ("WHERE " + " AND ".join(where)) if where else ""

    with state.db.read() as conn:
        total = conn.execute(f"SELECT COUNT(DISTINCT c.id) FROM cards c {join_sql} {where_sql}", params).fetchone()[0]
        rows = conn.execute(
            f"""
            SELECT DISTINCT c.* FROM cards c
            {join_sql}
            {where_sql}
            ORDER BY c.created_at DESC
            LIMIT ? OFFSET ?
            """,
            params + [limit, offset],
        ).fetchall()
        items = [build_card_out(conn, state.db, r) for r in rows]

    return CardListResponse(total=int(total), items=items)


@router.get("/cards/{card_id}", response_model=CardOut)
def get_card(card_id: str, state=Depends(get_state)) -> CardOut:
    with state.db.read() as conn:
        row = conn.execute("SELECT * FROM cards WHERE id = ?", (card_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Card not found")
        return build_card_out(conn, state.db, row)


@router.patch("/cards/{card_id}", response_model=CardOut)
def patch_card(card_id: str, body: CardPatchRequest, state=Depends(get_state)) -> CardOut:
    now = utc_now_iso()
    with state.db.transaction() as conn:
        row = conn.execute("SELECT * FROM cards WHERE id = ?", (card_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Card not found")

        updates: dict[str, Any] = {"updated_at": now, "user_pinned_meta": 1}
        if body.title is not None:
            updates["title"] = body.title.strip()
        if body.card_type is not None:
            updates["card_type"] = body.card_type
        if body.user_note is not None:
            updates["user_note"] = body.user_note.strip()
        if body.source_book is not None:
            updates["source_book"] = body.source_book.strip()

        set_clause = ", ".join(f"{k} = ?" for k in updates.keys())
        conn.execute(f"UPDATE cards SET {set_clause} WHERE id = ?", list(updates.values()) + [card_id])

        if body.tags is not None:
            state.db.set_card_tags(conn, card_id, body.tags)

        if body.topics is not None:
            conn.execute("DELETE FROM topic_cards WHERE card_id = ?", (card_id,))
            for slug in body.topics:
                exists = conn.execute("SELECT slug FROM topics WHERE slug = ?", (slug,)).fetchone()
                if exists:
                    conn.execute(
                        "INSERT OR IGNORE INTO topic_cards (topic_slug, card_id, relevance, is_pinned) VALUES (?, ?, 1.0, 1)",
                        (slug, card_id),
                    )
            # Recompute counts
            conn.execute(
                "UPDATE topics SET card_count = (SELECT COUNT(*) FROM topic_cards WHERE topic_slug = topics.slug)"
            )

        state.db.sync_card_fts(conn, card_id)
        updated_row = conn.execute("SELECT * FROM cards WHERE id = ?", (card_id,)).fetchone()
        md_path = state.vault_fs.write_card_markdown(
            dict(updated_row),
            state.db.get_card_tags(conn, card_id),
            state.db.get_card_topics(conn, card_id),
            state.db.get_card_links(conn, card_id),
        )
        conn.execute("UPDATE cards SET md_path = ? WHERE id = ?", (md_path, card_id))
        final_row = conn.execute("SELECT * FROM cards WHERE id = ?", (card_id,)).fetchone()
        return build_card_out(conn, state.db, final_row)


@router.delete("/cards/{card_id}")
def delete_card(card_id: str, state=Depends(get_state)) -> dict[str, Any]:
    """Soft-delete card into Trash (recoverable until trash is emptied)."""
    now = utc_now_iso()
    with state.db.transaction() as conn:
        row = conn.execute("SELECT id FROM cards WHERE id = ? AND deleted_at = ''", (card_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Card not found")
        conn.execute("UPDATE cards SET deleted_at = ?, updated_at = ? WHERE id = ?", (now, now, card_id))
        conn.execute("DELETE FROM cards_fts WHERE card_id = ?", (card_id,))
        conn.execute(
            """
            UPDATE topics SET card_count = (
                SELECT COUNT(*) FROM topic_cards tc
                JOIN cards c ON c.id = tc.card_id
                WHERE tc.topic_slug = topics.slug AND c.deleted_at = ''
            )
            """
        )
    return {"trashed": True, "card_id": card_id}


@router.get("/trash", response_model=CardListResponse)
def list_trash(limit: int = Query(default=100, ge=1, le=500), state=Depends(get_state)) -> CardListResponse:
    with state.db.read() as conn:
        total = conn.execute("SELECT COUNT(*) FROM cards WHERE deleted_at != ''").fetchone()[0]
        rows = conn.execute(
            "SELECT * FROM cards WHERE deleted_at != '' ORDER BY deleted_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        items = [build_card_out(conn, state.db, r) for r in rows]
    return CardListResponse(total=int(total), items=items)


@router.post("/trash/{card_id}/restore")
def restore_from_trash(card_id: str, state=Depends(get_state)) -> dict[str, Any]:
    now = utc_now_iso()
    with state.db.transaction() as conn:
        row = conn.execute("SELECT id FROM cards WHERE id = ? AND deleted_at != ''", (card_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Card not found in trash")
        conn.execute("UPDATE cards SET deleted_at = '', updated_at = ? WHERE id = ?", (now, card_id))
        state.db.sync_card_fts(conn, card_id)
        conn.execute(
            """
            UPDATE topics SET card_count = (
                SELECT COUNT(*) FROM topic_cards tc
                JOIN cards c ON c.id = tc.card_id
                WHERE tc.topic_slug = topics.slug AND c.deleted_at = ''
            )
            """
        )
    return {"restored": True, "card_id": card_id}


@router.delete("/trash/{card_id}")
def purge_trash_card(card_id: str, state=Depends(get_state)) -> dict[str, Any]:
    """Permanently delete a single card from Trash along with local files."""
    with state.db.transaction() as conn:
        row = conn.execute(
            "SELECT image_path, md_path FROM cards WHERE id = ? AND deleted_at != ''",
            (card_id,),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Card not found in trash")
        conn.execute("DELETE FROM cards_fts WHERE card_id = ?", (card_id,))
        conn.execute("DELETE FROM cards WHERE id = ?", (card_id,))

    state.vault_fs.delete_file_if_exists(row["md_path"])
    state.vault_fs.delete_file_if_exists(row["image_path"])
    return {"purged": True, "card_id": card_id}


@router.post("/trash/empty")
def empty_trash(state=Depends(get_state)) -> dict[str, Any]:
    """Permanently empty all cards & notes in Trash and remove their local Markdown & screenshot files."""
    with state.db.transaction() as conn:
        rows = conn.execute("SELECT id, image_path, md_path FROM cards WHERE deleted_at != ''").fetchall()
        for r in rows:
            conn.execute("DELETE FROM cards_fts WHERE card_id = ?", (r["id"],))
        conn.execute("DELETE FROM cards WHERE deleted_at != ''")

        note_rows = conn.execute("SELECT id, md_path FROM notes WHERE deleted_at != ''").fetchall()
        conn.execute("DELETE FROM notes WHERE deleted_at != ''")

    for r in rows:
        state.vault_fs.delete_file_if_exists(r["md_path"])
        state.vault_fs.delete_file_if_exists(r["image_path"])
    for nr in note_rows:
        state.vault_fs.delete_file_if_exists(nr["md_path"])
    return {"emptied": True, "purged_count": len(rows) + len(note_rows)}


# -------------------- Notion-like Notes Endpoints --------------------


def _row_to_note_summary(row) -> NoteSummaryOut:
    return NoteSummaryOut(
        id=row["id"],
        parent_id=row["parent_id"],
        title=row["title"],
        icon=row["icon"],
        sort_order=int(row["sort_order"]),
        is_pinned=bool(row["is_pinned"]),
        md_path=row["md_path"],
        external_id=row["external_id"] or "",
        deleted_at=row["deleted_at"] or "",
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _row_to_note_detail(row) -> NoteDetailOut:
    return NoteDetailOut(
        **_row_to_note_summary(row).model_dump(),
        content_md=row["content_md"] or "",
    )


@router.get("/notes", response_model=list[NoteSummaryOut])
def list_notes(q: str = Query(default=""), state=Depends(get_state)) -> list[NoteSummaryOut]:
    clean_q = q.strip()
    with state.db.read() as conn:
        if clean_q:
            pat = f"%{clean_q}%"
            rows = conn.execute(
                """
                SELECT * FROM notes
                WHERE deleted_at = '' AND (title LIKE ? OR content_md LIKE ?)
                ORDER BY is_pinned DESC, sort_order ASC, updated_at DESC
                """,
                (pat, pat),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT * FROM notes
                WHERE deleted_at = ''
                ORDER BY sort_order ASC, updated_at DESC
                """
            ).fetchall()
    return [_row_to_note_summary(r) for r in rows]


@router.post("/notes", response_model=NoteDetailOut)
def create_note(body: NoteCreateRequest, state=Depends(get_state)) -> NoteDetailOut:
    note_id = f"note_{ULID()}"
    now = utc_now_iso()
    parent_id = body.parent_id.strip()

    with state.db.transaction() as conn:
        if parent_id:
            p_row = conn.execute("SELECT id FROM notes WHERE id = ? AND deleted_at = ''", (parent_id,)).fetchone()
            if p_row is None:
                parent_id = ""

        note_dict = {
            "id": note_id,
            "parent_id": parent_id,
            "title": (body.title or "").strip(),
            "icon": (body.icon or "").strip() or "📝",
            "content_md": body.content_md or "",
            "sort_order": 100,
            "is_pinned": 1 if body.is_pinned else 0,
            "md_path": "",
            "deleted_at": "",
            "created_at": now,
            "updated_at": now,
        }
        note_dict["md_path"] = state.vault_fs.write_note_markdown(note_dict)
        conn.execute(
            """
            INSERT INTO notes (
                id, parent_id, title, icon, content_md, sort_order,
                is_pinned, md_path, deleted_at, created_at, updated_at
            ) VALUES (
                :id, :parent_id, :title, :icon, :content_md, :sort_order,
                :is_pinned, :md_path, :deleted_at, :created_at, :updated_at
            )
            """,
            note_dict,
        )
        row = conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
    return _row_to_note_detail(row)


@router.post("/notes/reorder")
def reorder_notes(body: dict[str, Any], state=Depends(get_state)) -> dict[str, Any]:
    """Atomically set parent_id and sequential sort_order for sibling notes after drag-and-drop."""
    parent_id = str(body.get("parent_id") or "").strip()
    ordered_ids = body.get("ordered_ids")
    if not isinstance(ordered_ids, list) or not ordered_ids:
        raise HTTPException(status_code=400, detail="ordered_ids must be a non-empty list")

    now = utc_now_iso()
    with state.db.transaction() as conn:
        if parent_id:
            p_exists = conn.execute(
                "SELECT id FROM notes WHERE id = ? AND deleted_at = ''",
                (parent_id,),
            ).fetchone()
            if p_exists is None:
                raise HTTPException(status_code=404, detail="Target parent note not found")

        for idx, raw_id in enumerate(ordered_ids):
            nid = str(raw_id).strip()
            if not nid or nid == parent_id:
                continue
            # Cycle check when moving into a parent
            if parent_id:
                cursor = parent_id
                seen = {nid}
                is_cycle = False
                while cursor:
                    if cursor in seen:
                        is_cycle = True
                        break
                    seen.add(cursor)
                    prow = conn.execute(
                        "SELECT parent_id FROM notes WHERE id = ? AND deleted_at = ''",
                        (cursor,),
                    ).fetchone()
                    cursor = prow["parent_id"] if prow else ""
                if is_cycle:
                    continue

            new_order = (idx + 1) * 10
            conn.execute(
                "UPDATE notes SET parent_id = ?, sort_order = ?, updated_at = ? WHERE id = ? AND deleted_at = ''",
                (parent_id, new_order, now, nid),
            )
            nrow = conn.execute("SELECT * FROM notes WHERE id = ?", (nid,)).fetchone()
            if nrow:
                state.vault_fs.write_note_markdown(dict(nrow))

    return {"ok": True, "parent_id": parent_id, "count": len(ordered_ids)}


@router.get("/notes/{note_id}", response_model=NoteDetailOut)
def get_note(note_id: str, state=Depends(get_state)) -> NoteDetailOut:
    with state.db.read() as conn:
        row = conn.execute("SELECT * FROM notes WHERE id = ? AND deleted_at = ''", (note_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Note not found")
    return _row_to_note_detail(row)


@router.patch("/notes/{note_id}", response_model=NoteDetailOut)
def patch_note(note_id: str, body: NotePatchRequest, state=Depends(get_state)) -> NoteDetailOut:
    now = utc_now_iso()
    with state.db.transaction() as conn:
        row = conn.execute("SELECT * FROM notes WHERE id = ? AND deleted_at = ''", (note_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Note not found")

        updates: dict[str, Any] = {"updated_at": now}
        if body.title is not None:
            updates["title"] = body.title.strip()
        if body.icon is not None:
            updates["icon"] = body.icon.strip() or "📝"
        if body.content_md is not None:
            updates["content_md"] = body.content_md
        if body.sort_order is not None:
            updates["sort_order"] = int(body.sort_order)
        if body.is_pinned is not None:
            updates["is_pinned"] = 1 if body.is_pinned else 0

        if body.parent_id is not None:
            new_pid = body.parent_id.strip()
            if new_pid == note_id:
                raise HTTPException(status_code=400, detail="Cannot set note as its own parent")
            # Prevent cycle in page tree
            cursor_pid = new_pid
            visited: set[str] = {note_id}
            while cursor_pid:
                if cursor_pid in visited:
                    raise HTTPException(status_code=400, detail="Circular parent hierarchy is not allowed")
                visited.add(cursor_pid)
                prow = conn.execute("SELECT parent_id FROM notes WHERE id = ? AND deleted_at = ''", (cursor_pid,)).fetchone()
                if prow is None:
                    new_pid = ""
                    break
                cursor_pid = prow["parent_id"]
            updates["parent_id"] = new_pid

        set_sql = ", ".join(f"{k} = ?" for k in updates.keys())
        conn.execute(f"UPDATE notes SET {set_sql} WHERE id = ?", list(updates.values()) + [note_id])

        updated_row = dict(conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone())
        md_path = state.vault_fs.write_note_markdown(updated_row)
        conn.execute("UPDATE notes SET md_path = ? WHERE id = ?", (md_path, note_id))
        final_row = conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()

    return _row_to_note_detail(final_row)


@router.delete("/notes/{note_id}")
def soft_delete_note(note_id: str, state=Depends(get_state)) -> dict[str, Any]:
    """Soft-delete note and all its descendant sub-pages into Trash."""
    now = utc_now_iso()
    with state.db.transaction() as conn:
        root = conn.execute("SELECT id FROM notes WHERE id = ? AND deleted_at = ''", (note_id,)).fetchone()
        if root is None:
            raise HTTPException(status_code=404, detail="Note not found")

        # BFS collect descendants
        to_delete = [note_id]
        queue = [note_id]
        while queue:
            curr = queue.pop(0)
            children = conn.execute(
                "SELECT id FROM notes WHERE parent_id = ? AND deleted_at = ''",
                (curr,),
            ).fetchall()
            for ch in children:
                cid = ch["id"]
                to_delete.append(cid)
                queue.append(cid)

        for nid in to_delete:
            conn.execute("UPDATE notes SET deleted_at = ?, updated_at = ? WHERE id = ?", (now, now, nid))
            nrow = dict(conn.execute("SELECT * FROM notes WHERE id = ?", (nid,)).fetchone())
            state.vault_fs.write_note_markdown(nrow)

    return {"trashed": True, "note_id": note_id, "affected_count": len(to_delete)}


@router.post("/notes/assets")
async def upload_note_image(image: UploadFile = File(...), state=Depends(get_state)) -> dict[str, Any]:
    """Save pasted/uploaded image from Notion-like editor into local vault/assets/ as WebP."""
    raw = await image.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Empty image")
    asset_id = f"noteimg_{ULID()}"
    now = utc_now_iso()
    rel_path = state.vault_fs.save_screenshot(asset_id, raw, now)
    return {"url": f"/vault/{rel_path}", "path": rel_path}


@router.post("/notes/import/notion-zip")
async def import_notion_zip(
    file: UploadFile = File(...),
    overwrite_local: bool = Form(default=False),
    state=Depends(get_state),
) -> dict[str, Any]:
    """Batch import a Notion Markdown & CSV export ZIP (rebuilds page tree & localizes images)."""
    import asyncio

    raw = await file.read()
    try:
        return await asyncio.to_thread(state.notion_import.import_zip, raw, overwrite_local)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Notion ZIP 导入失败: {exc}") from exc


@router.post("/notes/sync/notion-api")
async def sync_notion_api(body: dict[str, Any] | None = None, state=Depends(get_state)) -> dict[str, Any]:
    """Incrementally sync authorized Notion pages via official Notion API (localizing expiring S3 images)."""
    req = body or {}
    req_token = str(req.get("api_token") or "").strip()
    overwrite = req.get("overwrite_local")

    # Persist non-masked token if user passed one directly
    if req_token and "****" not in req_token:
        state.config_manager.update(
            {
                "sync": {
                    "notion": {
                        "api_token": req_token,
                        "overwrite_local": bool(overwrite) if overwrite is not None else False,
                    }
                }
            }
        )
    elif overwrite is not None:
        state.config_manager.update({"sync": {"notion": {"overwrite_local": bool(overwrite)}}})

    effective_token = None if (not req_token or "****" in req_token) else req_token
    try:
        return await state.notion_import.sync_from_api(
            api_token_override=effective_token,
            overwrite_local=bool(overwrite) if overwrite is not None else None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Notion API 同步失败: {exc}") from exc


@router.get("/trash/notes", response_model=list[NoteSummaryOut])
def list_trashed_notes(state=Depends(get_state)) -> list[NoteSummaryOut]:
    with state.db.read() as conn:
        rows = conn.execute("SELECT * FROM notes WHERE deleted_at != '' ORDER BY deleted_at DESC").fetchall()
    return [_row_to_note_summary(r) for r in rows]


@router.post("/trash/notes/{note_id}/restore")
def restore_trashed_note(note_id: str, state=Depends(get_state)) -> dict[str, Any]:
    now = utc_now_iso()
    with state.db.transaction() as conn:
        row = conn.execute("SELECT * FROM notes WHERE id = ? AND deleted_at != ''", (note_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Note not found in trash")
        orig_deleted_at = row["deleted_at"]
        pid = row["parent_id"]
        if pid:
            parent_alive = conn.execute(
                "SELECT id FROM notes WHERE id = ? AND deleted_at = ''",
                (pid,),
            ).fetchone()
            if parent_alive is None:
                pid = ""

        # Restore target note + any descendant sub-pages that were trashed together with it
        to_restore = [note_id]
        queue = [note_id]
        while queue:
            curr = queue.pop(0)
            children = conn.execute(
                "SELECT id FROM notes WHERE parent_id = ? AND deleted_at = ?",
                (curr, orig_deleted_at),
            ).fetchall()
            for ch in children:
                to_restore.append(ch["id"])
                queue.append(ch["id"])

        for idx, nid in enumerate(to_restore):
            if idx == 0:
                conn.execute(
                    "UPDATE notes SET deleted_at = '', parent_id = ?, updated_at = ? WHERE id = ?",
                    (pid, now, nid),
                )
            else:
                conn.execute(
                    "UPDATE notes SET deleted_at = '', updated_at = ? WHERE id = ?",
                    (now, nid),
                )
            updated = dict(conn.execute("SELECT * FROM notes WHERE id = ?", (nid,)).fetchone())
            state.vault_fs.write_note_markdown(updated)
    return {"restored": True, "note_id": note_id, "restored_count": len(to_restore)}


@router.delete("/trash/notes/{note_id}")
def purge_trashed_note(note_id: str, state=Depends(get_state)) -> dict[str, Any]:
    with state.db.transaction() as conn:
        row = conn.execute("SELECT md_path FROM notes WHERE id = ? AND deleted_at != ''", (note_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Note not found in trash")
        conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
    state.vault_fs.delete_file_if_exists(row["md_path"])
    return {"purged": True, "note_id": note_id}


@router.post("/search", response_model=SearchResponse)
def search_cards(req: SearchRequest, state=Depends(get_state)) -> SearchResponse:
    return state.search_service.search(req)


def _extract_snippet(text: str, query: str, radius: int = 48) -> str:
    clean = re.sub(r"[#*`>\[\]!()]+", " ", text or "")
    clean = re.sub(r"\s+", " ", clean).strip()
    if not clean:
        return ""
    idx = clean.lower().find(query.lower())
    if idx == -1:
        return clean[: radius * 2] + ("…" if len(clean) > radius * 2 else "")
    start = max(0, idx - radius)
    end = min(len(clean), idx + len(query) + radius)
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(clean) else ""
    return f"{prefix}{clean[start:end]}{suffix}"


@router.get("/global-search")
def global_search(
    q: str = Query(default=""),
    limit: int = Query(default=20, ge=1, le=50),
    state=Depends(get_state),
) -> dict[str, Any]:
    """Offline Ctrl+F global search across all Notes and Knowledge Cards."""
    clean_q = q.strip()
    if not clean_q:
        return {"query": "", "notes": [], "cards": [], "total": 0}

    pat = f"%{clean_q}%"
    note_hits: list[dict[str, Any]] = []
    with state.db.read() as conn:
        note_rows = conn.execute(
            """
            SELECT id, parent_id, title, icon, content_md, updated_at
            FROM notes
            WHERE deleted_at = '' AND (title LIKE ? OR content_md LIKE ?)
            ORDER BY
                CASE WHEN lower(title) LIKE lower(?) THEN 0 ELSE 1 END,
                updated_at DESC
            LIMIT ?
            """,
            (pat, pat, pat, limit),
        ).fetchall()
        for r in note_rows:
            note_hits.append(
                {
                    "id": r["id"],
                    "parent_id": r["parent_id"] or "",
                    "title": r["title"] or "",
                    "icon": r["icon"] or "📝",
                    "snippet": _extract_snippet(r["content_md"] or "", clean_q),
                    "updated_at": r["updated_at"] or "",
                }
            )

    card_res = state.search_service.search(SearchRequest(query=clean_q, limit=limit))
    card_hits: list[dict[str, Any]] = []
    seen_card_ids: set[str] = set()
    for h in card_res.hits:
        seen_card_ids.add(h.card.id)
        raw_body = (
            h.card.user_note
            or h.card.highlight_text
            or h.card.cleaned_text
            or h.card.raw_text
            or h.card.ocr_text
            or ""
        )
        card_hits.append(
            {
                "card": h.card.model_dump(),
                "score": h.score,
                "snippet": _extract_snippet(raw_body, clean_q),
            }
        )

    # Fallback LIKE match for short 1-2 char queries where trigram FTS may miss
    if len(card_hits) < limit:
        with state.db.read() as conn:
            like_rows = conn.execute(
                """
                SELECT * FROM cards
                WHERE deleted_at = ''
                  AND (title LIKE ? OR raw_text LIKE ? OR ocr_text LIKE ? OR cleaned_text LIKE ? OR user_note LIKE ? OR source_book LIKE ?)
                ORDER BY updated_at DESC
                LIMIT ?
                """,
                (pat, pat, pat, pat, pat, pat, limit),
            ).fetchall()
            for r in like_rows:
                if r["id"] in seen_card_ids:
                    continue
                seen_card_ids.add(r["id"])
                card_out = build_card_out(conn, state.db, r)
                raw_body = (
                    card_out.user_note
                    or card_out.highlight_text
                    or card_out.cleaned_text
                    or card_out.raw_text
                    or card_out.ocr_text
                    or ""
                )
                card_hits.append(
                    {
                        "card": card_out.model_dump(),
                        "score": 0.5,
                        "snippet": _extract_snippet(raw_body, clean_q),
                    }
                )
                if len(card_hits) >= limit:
                    break

    return {
        "query": clean_q,
        "notes": note_hits,
        "cards": card_hits,
        "total": len(note_hits) + len(card_hits),
    }


@router.post("/writing/ammo", response_model=WritingAmmoResponse)
def writing_ammo(req: WritingAmmoRequest, state=Depends(get_state)) -> WritingAmmoResponse:
    return state.search_service.gather_writing_ammo(req.prompt, limit=req.limit)


@router.get("/topics", response_model=list[TopicSummaryOut])
def list_topics(state=Depends(get_state)) -> list[TopicSummaryOut]:
    with state.db.read() as conn:
        rows = conn.execute("SELECT * FROM topics ORDER BY card_count DESC, updated_at DESC").fetchall()
    return [
        TopicSummaryOut(
            slug=r["slug"],
            title=r["title"],
            summary=r["summary"],
            card_count=int(r["card_count"]),
            dirty=bool(r["dirty"]),
            md_path=r["md_path"],
            updated_at=r["updated_at"],
        )
        for r in rows
    ]


@router.get("/topics/{slug}", response_model=TopicDetailOut)
def get_topic(slug: str, state=Depends(get_state)) -> TopicDetailOut:
    with state.db.read() as conn:
        row = conn.execute("SELECT * FROM topics WHERE slug = ?", (slug,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Topic not found")
        card_rows = conn.execute(
            """
            SELECT c.* FROM cards c
            JOIN topic_cards tc ON tc.card_id = c.id
            WHERE tc.topic_slug = ? AND c.deleted_at = ''
            ORDER BY c.created_at DESC
            """,
            (slug,),
        ).fetchall()
        cards = [build_card_out(conn, state.db, r) for r in card_rows]

    md_content = state.vault_fs.read_markdown(row["md_path"])
    return TopicDetailOut(
        slug=row["slug"],
        title=row["title"],
        summary=row["summary"],
        card_count=int(row["card_count"]),
        dirty=bool(row["dirty"]),
        md_path=row["md_path"],
        updated_at=row["updated_at"],
        markdown_content=md_content,
        cards=cards,
    )


@router.post("/topics/{slug}/refresh")
def refresh_topic(slug: str, state=Depends(get_state)) -> dict[str, Any]:
    with state.db.transaction() as conn:
        row = conn.execute("SELECT slug FROM topics WHERE slug = ?", (slug,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Topic not found")
        job_id = state.db.enqueue_job(conn, "synthesize_topic", slug)
    state.worker.wake()
    return {"queued": True, "job_id": job_id, "slug": slug}


@router.get("/tags")
def list_tags(state=Depends(get_state)) -> list[dict[str, Any]]:
    with state.db.read() as conn:
        rows = conn.execute("SELECT name, usage_count FROM tags WHERE usage_count > 0 ORDER BY usage_count DESC").fetchall()
    return [{"name": r["name"], "usage_count": int(r["usage_count"])} for r in rows]


@router.get("/books")
def list_books(state=Depends(get_state)) -> list[dict[str, Any]]:
    with state.db.read() as conn:
        rows = conn.execute(
            """
            SELECT source_book AS name, COUNT(*) AS card_count
            FROM cards
            WHERE source_book != '' AND deleted_at = ''
            GROUP BY source_book
            ORDER BY card_count DESC
            """
        ).fetchall()
    return [{"name": r["name"], "card_count": int(r["card_count"])} for r in rows]


def _mask_key(raw_key: str) -> str:
    if not raw_key:
        return ""
    return (raw_key[:4] + "****" + raw_key[-4:]) if len(raw_key) > 8 else "****"


@router.get("/settings")
def get_settings(state=Depends(get_state)) -> dict[str, Any]:
    data = state.config_manager.config.model_dump()
    raw_key = data["llm"].get("api_key", "")
    data["llm"]["api_key_set"] = bool(raw_key.strip())
    data["llm"]["api_key"] = _mask_key(raw_key)
    for pid, prof in data["llm"].get("providers", {}).items():
        pk = prof.get("api_key", "")
        prof["api_key_set"] = bool(pk.strip())
        prof["api_key"] = _mask_key(pk)
    bp = data["sync"].get("baidu_pan", {})
    bp["secret_key_set"] = bool(bp.get("secret_key", "").strip())
    bp["secret_key"] = _mask_key(bp.get("secret_key", ""))
    bp["authorized"] = bool(bp.get("access_token", "").strip())
    bp["access_token"] = _mask_key(bp.get("access_token", ""))
    bp["refresh_token"] = _mask_key(bp.get("refresh_token", ""))
    nt = data["sync"].get("notion", {})
    nt["api_token_set"] = bool(nt.get("api_token", "").strip())
    nt["api_token"] = _mask_key(nt.get("api_token", ""))
    return data


@router.put("/settings")
def update_settings(body: SettingsPatchRequest, state=Depends(get_state)) -> dict[str, Any]:
    patch = body.model_dump(exclude_none=True)
    updated = state.config_manager.update(patch)
    resumed = 0
    if updated.llm.enabled and updated.llm.api_key.strip():
        resumed = state.worker.resume_deferred_jobs()
    return {
        "updated": True,
        "resumed_deferred_jobs": resumed,
        "current_book": updated.current_book,
        "active_provider": updated.llm.active_provider,
    }


@router.post("/settings/models")
async def fetch_available_models(body: dict[str, Any] | None = None, state=Depends(get_state)) -> dict[str, Any]:
    """Dynamically fetch all available model IDs from the selected provider's OpenAI-compatible /models endpoint."""
    cfg_llm = state.config_manager.config.llm
    req_data = body or {}
    provider_id = str(req_data.get("provider") or cfg_llm.active_provider).strip()
    stored_prof = cfg_llm.providers.get(provider_id)

    fallback_url = stored_prof.base_url if stored_prof else cfg_llm.base_url
    fallback_key = stored_prof.api_key if stored_prof else cfg_llm.api_key
    fallback_model = stored_prof.model if stored_prof else cfg_llm.model

    base_url = str(req_data.get("base_url") or fallback_url).strip()
    req_key = str(req_data.get("api_key") or "").strip()
    api_key = fallback_key if (not req_key or "****" in req_key) else req_key

    client = CloudLLMClient(LLMSettings(base_url=base_url, api_key=api_key, model=fallback_model))
    try:
        models = await client.list_models()
    except LLMNotConfiguredError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return {"models": models, "count": len(models)}


@router.post("/sync/cloud")
async def trigger_cloud_sync(body: dict[str, Any] | None = None, state=Depends(get_state)) -> dict[str, Any]:
    """Run two-way cloud folder sync (Baidu Netdisk / OneDrive / Syncthing) + SQLite hot backup."""
    import asyncio

    req_dir = str((body or {}).get("cloud_sync_dir") or "").strip() or None
    try:
        res = await asyncio.to_thread(state.cloud_sync.sync_now, req_dir)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"云同步失败: {exc}") from exc
    return res


@router.get("/sync/baidu/auth-url")
def baidu_auth_url(app_key: str = Query(default=""), state=Depends(get_state)) -> dict[str, Any]:
    try:
        url = state.baidu_client.build_authorize_url(app_key or None)
    except BaiduPanAuthError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"authorize_url": url, "callback_url": state.baidu_client.callback_url()}


@router.post("/sync/baidu/exchange")
async def baidu_exchange_code(body: dict[str, Any], state=Depends(get_state)) -> dict[str, Any]:
    """Exchange Baidu OAuth2 oob authorization code for access_token & refresh_token."""
    code = str(body.get("code") or "").strip()
    if not code:
        raise HTTPException(status_code=400, detail="请粘贴百度页面显示的授权码 (code)")
    try:
        return await state.baidu_client.exchange_code(code)
    except BaiduPanAuthError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"换取授权令牌失败: {exc}") from exc


@router.get("/sync/baidu/callback", response_class=HTMLResponse)
async def baidu_oauth_callback(code: str = Query(default=""), error: str = Query(default=""), state=Depends(get_state)):
    if error or not code:
        return HTMLResponse(
            f"<h3>百度网盘授权未完成：{error or '缺少 code 参数'}</h3><p>请关闭此页面后重试。</p>",
            status_code=400,
        )
    try:
        await state.baidu_client.exchange_code(code)
    except Exception as exc:
        return HTMLResponse(f"<h3>百度网盘授权失败</h3><p>{exc}</p>", status_code=400)

    return HTMLResponse(
        """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
        <body style="font-family:sans-serif;text-align:center;padding:60px;background:#FAF9F6;color:#1E2022;">
        <h2>✅ 百度网盘 API 授权成功！</h2>
        <p style="color:#57534E;">Access Token 与自动续期 Refresh Token 已安全保存至本地 vault/config.yaml。</p>
        <p style="color:#78716C;font-size:13px;">现在可以关闭此窗口，回到 KimIgnore 点击「立即云同步」。</p>
        </body></html>"""
    )


@router.post("/sync/baidu/now")
async def baidu_sync_now(state=Depends(get_state)) -> dict[str, Any]:
    try:
        return await state.baidu_sync.sync_now()
    except BaiduPanAuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"百度网盘 API 同步失败: {exc}") from exc

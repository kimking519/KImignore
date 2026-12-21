"""Notion Batch Import (Export ZIP) & Official Notion API Incremental Sync Service."""

from __future__ import annotations

import hashlib
import io
import logging
import re
import tempfile
import zipfile
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import httpx
from ulid import ULID

from app.config import ConfigManager
from app.db.database import Database, utc_now_iso
from app.services.vault_fs import VaultFS

logger = logging.getLogger(__name__)

NOTION_API_BASE = "https://api.notion.com/v1"
NOTION_VERSION = "2022-06-28"
NOTION_HEX_SUFFIX_RE = re.compile(r"^(.*?)\s+([0-9a-fA-F]{32})$")
MD_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\(([^)]+)\)")
MD_SUBPAGE_LINK_RE = re.compile(r"^\s*\[([^\]]+)\]\(([^)]+\.md)\)\s*$")


def _strip_notion_hex(name: str) -> tuple[str, str]:
    """Strip Notion's trailing 32-char hex ID from filename/folder stem."""
    m = NOTION_HEX_SUFFIX_RE.match(name.strip())
    if m:
        clean_title = m.group(1).strip() or "未命名笔记"
        ext_id = m.group(2).lower()
        return clean_title, ext_id
    return name.strip() or "未命名笔记", ""


def _normalize_notion_id(raw_id: str) -> str:
    return (raw_id or "").replace("-", "").strip().lower()


def _extract_rich_text(rich_list: list[dict[str, Any]]) -> str:
    parts: list[str] = []
    for item in rich_list or []:
        text = str(item.get("plain_text") or "")
        ann = item.get("annotations") or {}
        href = item.get("href")
        if ann.get("code"):
            text = f"`{text}`"
        if ann.get("bold"):
            text = f"**{text}**"
        if ann.get("italic"):
            text = f"*{text}*"
        if ann.get("strikethrough"):
            text = f"~~{text}~~"
        if href:
            text = f"[{text}]({href})"
        parts.append(text)
    return "".join(parts)


class NotionImportService:
    """Handles both offline Notion Export ZIP batch import and live Notion Official API incremental sync."""

    def __init__(self, db: Database, vault_fs: VaultFS, config_manager: ConfigManager) -> None:
        self.db = db
        self.vault_fs = vault_fs
        self.config_manager = config_manager

    # -------------------- Channel A: Notion Export ZIP Batch Import --------------------

    @staticmethod
    def _unpack_zip_recursive(zip_bytes: bytes, dest_dir: Path) -> None:
        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
            zf.extractall(dest_dir)
        # Notion workspace exports often wrap a nested Export-*.zip inside the outer zip
        for nested in list(dest_dir.rglob("*.zip")):
            try:
                sub_dir = nested.parent / nested.stem
                sub_dir.mkdir(parents=True, exist_ok=True)
                with zipfile.ZipFile(nested) as nzf:
                    nzf.extractall(sub_dir)
                nested.unlink(missing_ok=True)
            except Exception as exc:
                logger.warning("Skipping nested zip %s: %s", nested.name, exc)

    def import_zip(self, zip_bytes: bytes, overwrite_local: bool = False) -> dict[str, Any]:
        if not zip_bytes:
            raise ValueError("上传的 ZIP 文件为空")

        imported = 0
        updated = 0
        skipped = 0
        images_saved = 0

        with tempfile.TemporaryDirectory(prefix="kimignore_notion_zip_") as tmp_str:
            root = Path(tmp_str)
            try:
                self._unpack_zip_recursive(zip_bytes, root)
            except zipfile.BadZipFile as exc:
                raise ValueError("无效的 ZIP 压缩包，请上传 Notion 导出的 Markdown & CSV ZIP 文件") from exc

            md_files = sorted(
                [p for p in root.rglob("*.md") if p.is_file() and not p.name.startswith(".")],
                key=lambda p: (len(p.relative_to(root).parts), str(p)),
            )

            # Map (parent_dir_resolved, stem_lower) -> local note_id so nested folders link to parent note
            stem_to_note_id: dict[tuple[Path, str], str] = {}
            dir_name_to_note_id: dict[Path, str] = {}

            for md_file in md_files:
                raw_stem = md_file.stem
                title, ext_id = _strip_notion_hex(raw_stem)
                if not ext_id:
                    rel_key = md_file.relative_to(root).as_posix()
                    ext_id = hashlib.md5(rel_key.encode("utf-8")).hexdigest()

                # Determine parent_id from enclosing directory
                parent_id = ""
                parent_dir = md_file.parent.resolve()
                if parent_dir in dir_name_to_note_id:
                    parent_id = dir_name_to_note_id[parent_dir]
                else:
                    # Check if a sibling markdown file in grandparent matches parent_dir.name
                    gp = parent_dir.parent.resolve()
                    key = (gp, parent_dir.name.lower())
                    if key in stem_to_note_id:
                        parent_id = stem_to_note_id[key]

                raw_md = md_file.read_text(encoding="utf-8", errors="replace")
                # Notion exports repeat `# Title` on line 1; strip duplicate H1 if it matches title
                lines = raw_md.splitlines()
                if lines and lines[0].strip().lstrip("#").strip() == title:
                    lines = lines[1:]
                # Strip bare relative `.md` subpage index lines (rendered as clickable subpages in UI)
                cleaned_lines = [ln for ln in lines if not MD_SUBPAGE_LINK_RE.match(ln)]
                raw_md = "\n".join(cleaned_lines).lstrip("\r\n")

                # Localize embedded relative images into vault/assets/
                now = utc_now_iso()

                def _replace_img(match: re.Match) -> str:
                    nonlocal images_saved
                    alt = match.group(1)
                    href = match.group(2).strip()
                    if href.startswith(("http://", "https://", "/vault/", "data:")):
                        return match.group(0)
                    decoded = unquote(href)
                    cand = (md_file.parent / decoded).resolve()
                    if not cand.exists() or not cand.is_file():
                        return match.group(0)
                    try:
                        img_bytes = cand.read_bytes()
                        img_hash = hashlib.sha256(img_bytes).hexdigest()[:16]
                        rel_asset = self.vault_fs.save_screenshot(f"notion_{img_hash}", img_bytes, now)
                        images_saved += 1
                        return f"![{alt}](/vault/{rel_asset})"
                    except Exception:
                        return match.group(0)

                clean_md = MD_IMAGE_RE.sub(_replace_img, raw_md).strip()

                note_id, action = self._upsert_external_note(
                    source="notion_zip",
                    external_id=ext_id,
                    external_updated_at=now,
                    title=title,
                    icon="📝",
                    parent_id=parent_id,
                    content_md=clean_md,
                    overwrite_local=overwrite_local,
                )
                if action == "imported":
                    imported += 1
                elif action == "updated":
                    updated += 1
                else:
                    skipped += 1

                # Register this note so child pages inside `<raw_stem>/` attach cleanly
                stem_to_note_id[(parent_dir, raw_stem.lower())] = note_id
                sibling_folder = (parent_dir / raw_stem).resolve()
                dir_name_to_note_id[sibling_folder] = note_id

        return {
            "ok": True,
            "mode": "notion_zip",
            "total_found": len(md_files),
            "imported": imported,
            "updated": updated,
            "skipped": skipped,
            "images_saved": images_saved,
        }

    # -------------------- Channel B: Notion Official API Incremental Sync --------------------

    async def sync_from_api(
        self,
        api_token_override: str | None = None,
        overwrite_local: bool | None = None,
    ) -> dict[str, Any]:
        cfg_nt = self.config_manager.config.sync.notion
        token = (api_token_override or cfg_nt.api_token or "").strip()
        if not token:
            raise ValueError("请先填写 Notion Integration Token (ntn_... 或 secret_...)")

        do_overwrite = cfg_nt.overwrite_local if overwrite_local is None else overwrite_local
        headers = {
            "Authorization": f"Bearer {token}",
            "Notion-Version": NOTION_VERSION,
            "Content-Type": "application/json",
        }

        pages: list[dict[str, Any]] = []
        async with httpx.AsyncClient(timeout=30.0) as client:
            cursor: str | None = None
            while True:
                payload: dict[str, Any] = {
                    "filter": {"value": "page", "property": "object"},
                    "page_size": 100,
                }
                if cursor:
                    payload["start_cursor"] = cursor
                resp = await client.post(f"{NOTION_API_BASE}/search", headers=headers, json=payload)
                if resp.status_code == 401:
                    raise ValueError("Notion Token 无效或已失效，请检查 Integration Token")
                if resp.status_code >= 400:
                    raise RuntimeError(f"Notion API /search 失败 (HTTP {resp.status_code}): {resp.text[:300]}")
                data = resp.json()
                pages.extend(data.get("results") or [])
                if not data.get("has_more"):
                    break
                cursor = data.get("next_cursor")

            imported = 0
            updated = 0
            skipped = 0
            images_saved = 0
            ext_to_local_id: dict[str, str] = {}
            pending_parent_links: list[tuple[str, str]] = []  # (local_note_id, parent_ext_id)

            for page in pages:
                if page.get("archived") or page.get("in_trash"):
                    continue
                raw_page_id = str(page.get("id") or "")
                ext_id = _normalize_notion_id(raw_page_id)
                if not ext_id:
                    continue

                last_edited = str(page.get("last_edited_time") or "")
                title = self._extract_page_title(page)
                icon = self._extract_page_icon(page)

                parent_obj = page.get("parent") or {}
                parent_ext_id = ""
                if parent_obj.get("type") == "page_id":
                    parent_ext_id = _normalize_notion_id(str(parent_obj.get("page_id") or ""))

                # Fast incremental skip before fetching blocks!
                with self.db.read() as conn:
                    existing = conn.execute(
                        "SELECT id, external_updated_at, deleted_at FROM notes WHERE external_id = ? LIMIT 1",
                        (ext_id,),
                    ).fetchone()

                if (
                    existing is not None
                    and not existing["deleted_at"]
                    and existing["external_updated_at"] == last_edited
                    and not do_overwrite
                ):
                    ext_to_local_id[ext_id] = existing["id"]
                    if parent_ext_id:
                        pending_parent_links.append((existing["id"], parent_ext_id))
                    skipped += 1
                    continue

                # Fetch blocks recursively & convert to Markdown (localizing S3 images)
                md_lines, dl_imgs = await self._fetch_blocks_as_markdown(client, headers, raw_page_id, depth=0)
                images_saved += dl_imgs
                content_md = "\n\n".join(line for line in md_lines if line.strip()).strip()

                local_id, action = self._upsert_external_note(
                    source="notion_api",
                    external_id=ext_id,
                    external_updated_at=last_edited or utc_now_iso(),
                    title=title,
                    icon=icon,
                    parent_id="",
                    content_md=content_md,
                    overwrite_local=do_overwrite,
                )
                ext_to_local_id[ext_id] = local_id
                if parent_ext_id:
                    pending_parent_links.append((local_id, parent_ext_id))

                if action == "imported":
                    imported += 1
                elif action == "updated":
                    updated += 1
                else:
                    skipped += 1

            # Second pass: wire parent_id tree links cleanly
            with self.db.transaction() as conn:
                for local_id, parent_ext_id in pending_parent_links:
                    parent_local_id = ext_to_local_id.get(parent_ext_id, "")
                    if parent_local_id and parent_local_id != local_id:
                        conn.execute(
                            "UPDATE notes SET parent_id = ? WHERE id = ?",
                            (parent_local_id, local_id),
                        )
                        nrow = dict(conn.execute("SELECT * FROM notes WHERE id = ?", (local_id,)).fetchone())
                        self.vault_fs.write_note_markdown(nrow)

        now = utc_now_iso()
        self.config_manager.update({"sync": {"notion": {"last_sync_at": now}}})
        return {
            "ok": True,
            "mode": "notion_api",
            "total_found": len(pages),
            "imported": imported,
            "updated": updated,
            "skipped": skipped,
            "images_saved": images_saved,
            "synced_at": now,
        }

    @staticmethod
    def _extract_page_title(page: dict[str, Any]) -> str:
        props = page.get("properties") or {}
        for prop in props.values():
            if isinstance(prop, dict) and prop.get("type") == "title":
                title_arr = prop.get("title") or []
                txt = "".join(str(t.get("plain_text") or "") for t in title_arr).strip()
                if txt:
                    return txt
        return "未命名 Notion 页面"

    @staticmethod
    def _extract_page_icon(page: dict[str, Any]) -> str:
        icon_obj = page.get("icon") or {}
        if icon_obj.get("type") == "emoji" and icon_obj.get("emoji"):
            return str(icon_obj["emoji"])
        return "📝"

    async def _fetch_blocks_as_markdown(
        self,
        client: httpx.AsyncClient,
        headers: dict[str, str],
        block_id: str,
        depth: int = 0,
    ) -> tuple[list[str], int]:
        if depth > 4:
            return [], 0

        blocks: list[dict[str, Any]] = []
        cursor: str | None = None
        while True:
            params: dict[str, Any] = {"page_size": 100}
            if cursor:
                params["start_cursor"] = cursor
            resp = await client.get(
                f"{NOTION_API_BASE}/blocks/{block_id}/children",
                headers=headers,
                params=params,
            )
            if resp.status_code >= 400:
                break
            data = resp.json()
            blocks.extend(data.get("results") or [])
            if not data.get("has_more"):
                break
            cursor = data.get("next_cursor")

        lines: list[str] = []
        images_saved = 0
        indent = "  " * depth

        for blk in blocks:
            btype = str(blk.get("type") or "")
            bdata = blk.get(btype) or {}

            if btype == "heading_1":
                lines.append(f"# {_extract_rich_text(bdata.get('rich_text', []))}")
            elif btype == "heading_2":
                lines.append(f"## {_extract_rich_text(bdata.get('rich_text', []))}")
            elif btype == "heading_3":
                lines.append(f"### {_extract_rich_text(bdata.get('rich_text', []))}")
            elif btype == "paragraph":
                txt = _extract_rich_text(bdata.get("rich_text", []))
                if txt.strip():
                    lines.append(f"{indent}{txt}")
            elif btype == "bulleted_list_item":
                lines.append(f"{indent}- {_extract_rich_text(bdata.get('rich_text', []))}")
            elif btype == "numbered_list_item":
                lines.append(f"{indent}1. {_extract_rich_text(bdata.get('rich_text', []))}")
            elif btype == "to_do":
                mark = "x" if bdata.get("checked") else " "
                lines.append(f"{indent}- [{mark}] {_extract_rich_text(bdata.get('rich_text', []))}")
            elif btype == "quote":
                lines.append(f"> {_extract_rich_text(bdata.get('rich_text', []))}")
            elif btype == "callout":
                emoji = (bdata.get("icon") or {}).get("emoji") or "💡"
                lines.append(f"> {emoji} {_extract_rich_text(bdata.get('rich_text', []))}")
            elif btype == "code":
                lang = str(bdata.get("language") or "")
                code_txt = "".join(str(t.get("plain_text") or "") for t in (bdata.get("rich_text") or []))
                lines.append(f"```{lang}\n{code_txt}\n```")
            elif btype == "divider":
                lines.append("---")
            elif btype == "image":
                img_url = ""
                if bdata.get("type") == "file":
                    img_url = str((bdata.get("file") or {}).get("url") or "")
                elif bdata.get("type") == "external":
                    img_url = str((bdata.get("external") or {}).get("url") or "")
                if img_url:
                    local_url = await self._download_notion_image(client, img_url)
                    if local_url:
                        images_saved += 1
                        lines.append(f"![Notion Image]({local_url})")
                    else:
                        lines.append(f"![Notion Image]({img_url})")
            elif btype == "table":
                table_md = await self._fetch_table_markdown(client, headers, str(blk.get("id") or ""))
                if table_md:
                    lines.append(table_md)
                continue
            elif btype == "toggle":
                lines.append(f"**{_extract_rich_text(bdata.get('rich_text', []))}**")

            if blk.get("has_children") and btype not in ("child_page", "child_database", "table"):
                child_lines, c_imgs = await self._fetch_blocks_as_markdown(
                    client, headers, str(blk.get("id") or ""), depth=depth + 1
                )
                lines.extend(child_lines)
                images_saved += c_imgs

        return lines, images_saved

    async def _fetch_table_markdown(
        self, client: httpx.AsyncClient, headers: dict[str, str], table_block_id: str
    ) -> str:
        resp = await client.get(
            f"{NOTION_API_BASE}/blocks/{table_block_id}/children",
            headers=headers,
            params={"page_size": 100},
        )
        if resp.status_code >= 400:
            return ""
        rows = resp.json().get("results") or []
        md_rows: list[str] = []
        for idx, r in enumerate(rows):
            if r.get("type") != "table_row":
                continue
            cells = (r.get("table_row") or {}).get("cells") or []
            rendered = [_extract_rich_text(c).replace("|", "\\|").replace("\n", " ") for c in cells]
            md_rows.append("| " + " | ".join(rendered) + " |")
            if idx == 0:
                md_rows.append("| " + " | ".join("---" for _ in rendered) + " |")
        return "\n".join(md_rows)

    async def _download_notion_image(self, client: httpx.AsyncClient, url: str) -> str:
        """Download expiring Notion S3 image and persist permanently as WebP under vault/assets/."""
        try:
            resp = await client.get(url, follow_redirects=True, timeout=25.0)
            if resp.status_code >= 400 or not resp.content:
                return ""
            rel_path = self.vault_fs.save_screenshot(f"notion_{ULID()}", resp.content, utc_now_iso())
            return f"/vault/{rel_path}"
        except Exception as exc:
            logger.warning("Failed to localize Notion image %s: %s", url[:80], exc)
            return ""

    # -------------------- Shared Idempotent Upsert --------------------

    def _upsert_external_note(
        self,
        *,
        source: str,
        external_id: str,
        external_updated_at: str,
        title: str,
        icon: str,
        parent_id: str,
        content_md: str,
        overwrite_local: bool,
    ) -> tuple[str, str]:
        now = utc_now_iso()
        with self.db.transaction() as conn:
            existing = conn.execute(
                "SELECT * FROM notes WHERE external_id = ? LIMIT 1",
                (external_id,),
            ).fetchone()

            if existing is None:
                note_id = f"note_{ULID()}"
                note_dict = {
                    "id": note_id,
                    "parent_id": parent_id,
                    "title": title,
                    "icon": icon,
                    "content_md": content_md,
                    "sort_order": 100,
                    "is_pinned": 0,
                    "md_path": "",
                    "source": source,
                    "external_id": external_id,
                    "external_updated_at": external_updated_at,
                    "deleted_at": "",
                    "created_at": now,
                    "updated_at": now,
                }
                note_dict["md_path"] = self.vault_fs.write_note_markdown(note_dict)
                conn.execute(
                    """
                    INSERT INTO notes (
                        id, parent_id, title, icon, content_md, sort_order, is_pinned,
                        md_path, source, external_id, external_updated_at, deleted_at,
                        created_at, updated_at
                    ) VALUES (
                        :id, :parent_id, :title, :icon, :content_md, :sort_order, :is_pinned,
                        :md_path, :source, :external_id, :external_updated_at, :deleted_at,
                        :created_at, :updated_at
                    )
                    """,
                    note_dict,
                )
                return note_id, "imported"

            note_id = existing["id"]
            if not overwrite_local and existing["content_md"] == content_md and existing["title"] == title:
                return note_id, "skipped"

            # Safe default: skip if user edited locally after last external sync, unless overwrite_local is True
            if (
                not overwrite_local
                and existing["external_updated_at"]
                and existing["updated_at"] > existing["external_updated_at"]
                and existing["external_updated_at"] >= external_updated_at
            ):
                return note_id, "skipped"

            final_parent = parent_id if parent_id else existing["parent_id"]
            conn.execute(
                """
                UPDATE notes
                SET title = ?, icon = ?, parent_id = ?, content_md = ?,
                    source = ?, external_updated_at = ?, deleted_at = '', updated_at = ?
                WHERE id = ?
                """,
                (title, icon, final_parent, content_md, source, external_updated_at, now, note_id),
            )
            updated_row = dict(conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone())
            self.vault_fs.write_note_markdown(updated_row)
            return note_id, "updated"

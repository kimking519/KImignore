"""Local-First Vault file system operations (WebP assets & Markdown+YAML cards/topics)."""

from __future__ import annotations

import io
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml
from PIL import Image


class VaultFS:
    """Reads and writes human-readable Markdown + YAML files & screenshot assets."""

    def __init__(self, vault_path: Path) -> None:
        self.vault_path = vault_path

    def save_screenshot(self, card_id: str, image_bytes: bytes, created_at_iso: str) -> str:
        """Compress screenshot to high-quality lossless/near-lossless WebP and return relative path."""
        dt = datetime.fromisoformat(created_at_iso)
        rel_dir = Path("assets") / f"{dt.year:04d}" / f"{dt.month:02d}"
        abs_dir = self.vault_path / rel_dir
        abs_dir.mkdir(parents=True, exist_ok=True)

        rel_path = rel_dir / f"{card_id}.webp"
        abs_path = self.vault_path / rel_path

        with Image.open(io.BytesIO(image_bytes)) as img:
            if img.mode not in ("RGB", "RGBA"):
                img = img.convert("RGB")
            img.save(abs_path, format="WEBP", quality=92, method=4)

        return rel_path.as_posix()

    def write_card_markdown(
        self,
        card: dict[str, Any],
        tags: list[str],
        topics: list[str],
        links: list[dict[str, Any]],
    ) -> str:
        """Render and save an atomic card Markdown file with YAML Frontmatter."""
        dt = datetime.fromisoformat(card["created_at"])
        rel_dir = Path("cards") / f"{dt.year:04d}" / f"{dt.month:02d}"
        abs_dir = self.vault_path / rel_dir
        abs_dir.mkdir(parents=True, exist_ok=True)

        rel_path = rel_dir / f"{card['id']}.md"
        abs_path = self.vault_path / rel_path

        frontmatter = {
            "id": card["id"],
            "title": card.get("title") or "(待整编)",
            "type": card.get("card_type") or "spark",
            "input_kind": card.get("input_kind") or "text",
            "ai_status": card.get("ai_status") or "raw",
            "source_book": card.get("source_book") or "",
            "tags": tags,
            "topics": topics,
            "image_asset": card.get("image_path") or "",
            "created_at": card["created_at"],
            "updated_at": card["updated_at"],
            "user_pinned_meta": bool(card.get("user_pinned_meta", 0)),
        }
        yaml_block = yaml.safe_dump(frontmatter, allow_unicode=True, sort_keys=False).strip()

        sections: list[str] = [f"---\n{yaml_block}\n---"]

        if card.get("user_note"):
            sections.append(f"## 💡 我的批注 / 灵感\n{card['user_note'].strip()}")

        if card.get("highlight_text"):
            quoted = "\n".join(f"> {line}" for line in card["highlight_text"].strip().splitlines())
            sections.append(f"## 🔍 截图高亮重点\n{quoted}")

        body_text = card.get("cleaned_text") or card.get("raw_text") or card.get("ocr_text") or ""
        if body_text.strip():
            sections.append(f"## 📖 原始摘录 / 正文\n{body_text.strip()}")

        if card.get("image_path"):
            # cards/YYYY/MM/card.md -> ../../assets/...
            sections.append(f"![原始书页截图](../../{card['image_path']})")

        if links:
            link_lines = []
            for lk in links:
                t_title = lk.get("target_title") or lk["target_card_id"]
                reason = f" — {lk['reason']}" if lk.get("reason") else ""
                link_lines.append(f"- [{lk.get('relation', 'similar')}] [[{lk['target_card_id']}]] {t_title}{reason}")
            sections.append("## 🔗 关联卡片\n" + "\n".join(link_lines))

        abs_path.write_text("\n\n".join(sections) + "\n", encoding="utf-8")
        return rel_path.as_posix()

    def write_topic_markdown(
        self,
        slug: str,
        title: str,
        card_count: int,
        updated_at: str,
        body_markdown: str,
    ) -> str:
        """Write an Auto-Wiki topic Markdown file."""
        topics_dir = self.vault_path / "topics"
        topics_dir.mkdir(parents=True, exist_ok=True)
        rel_path = Path("topics") / f"{slug}.md"
        abs_path = self.vault_path / rel_path

        frontmatter = {
            "slug": slug,
            "title": title,
            "card_count": card_count,
            "last_synthesized_at": updated_at,
        }
        yaml_block = yaml.safe_dump(frontmatter, allow_unicode=True, sort_keys=False).strip()
        content = f"---\n{yaml_block}\n---\n\n{body_markdown.strip()}\n"
        abs_path.write_text(content, encoding="utf-8")
        return rel_path.as_posix()

    def write_note_markdown(self, note: dict[str, Any]) -> str:
        """Write a Notion-like hierarchical note as flat ULID Markdown + YAML Frontmatter."""
        notes_dir = self.vault_path / "notes"
        notes_dir.mkdir(parents=True, exist_ok=True)
        rel_path = Path("notes") / f"{note['id']}.md"
        abs_path = self.vault_path / rel_path

        frontmatter = {
            "id": note["id"],
            "title": note.get("title") or "",
            "icon": note.get("icon") or "📝",
            "parent_id": note.get("parent_id") or "",
            "sort_order": int(note.get("sort_order", 100)),
            "is_pinned": bool(note.get("is_pinned", 0)),
            "source": note.get("source") or "local",
            "external_id": note.get("external_id") or "",
            "external_updated_at": note.get("external_updated_at") or "",
            "deleted_at": note.get("deleted_at") or "",
            "created_at": note["created_at"],
            "updated_at": note["updated_at"],
        }
        yaml_block = yaml.safe_dump(frontmatter, allow_unicode=True, sort_keys=False).strip()
        body = (note.get("content_md") or "").rstrip()
        content = f"---\n{yaml_block}\n---\n\n{body}\n" if body else f"---\n{yaml_block}\n---\n"
        abs_path.write_text(content, encoding="utf-8")
        return rel_path.as_posix()

    def read_markdown(self, rel_path: str) -> str:
        abs_path = self.vault_path / rel_path
        if not abs_path.exists():
            return ""
        return abs_path.read_text(encoding="utf-8")

    def delete_file_if_exists(self, rel_path: str) -> None:
        if not rel_path:
            return
        abs_path = self.vault_path / rel_path
        if abs_path.exists():
            abs_path.unlink()

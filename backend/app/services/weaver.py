"""AI Knowledge Weaver: card enrichment, controlled tag governance, linking & Auto-Wiki synthesis."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from app.config import AppConfig
from app.db.database import Database, utc_now_iso
from app.services.embed_engine import LocalEmbeddingEngine
from app.services.llm_client import CloudLLMClient
from app.services.vault_fs import VaultFS

logger = logging.getLogger(__name__)

ENRICH_SYSTEM_PROMPT = """你是用户的个人知识库整编专家。用户看电子书或平时思考时，截取了一句话、一段文字或一张书页截图，有时还附带自己的批注。
请基于输入内容，严格返回 JSON（不要输出多余解释），字段如下：
{
  "title": "一句话观点式标题（不超过28字，直击核心规律、观点或金句主旨，禁止空洞的'读书笔记'式标题）",
  "card_type": "quote | concept | case | spark 四选一（quote=金句表达，concept=核心概念/规律/思维模型，case=真实案例/故事/实验数据，spark=用户的个人灵感或感悟）",
  "cleaned_text": "如果是OCR提取文本，请仅修复明显断行、标点或错别字，严禁删减或改写作者原意；如果原本就是干净文字则原样返回",
  "inferred_book": "如果用户未提供书名但文本/页眉中明确提到书名则填写，否则返回空字符串",
  "tags": ["从给定的已有标签白名单中优先选择1~3个最贴切的标签；确有必要时最多新增1个简短通用标签，总数不超过4个"],
  "topic": {
    "action": "attach_existing | create_new | none",
    "slug": "若 attach_existing 填已有专题 slug；若 create_new 填简短英文/拼音连字符 slug（如 decision-making）",
    "new_topic_title": "若 create_new 填清晰中文专题名（4~12字），否则空字符串"
  },
  "links": [
    {
      "target_card_id": "从候选相似历史卡片中选择真正存在深层逻辑关联的 card_id（最多3条，不强行关联）",
      "relation": "similar | supports | contrasts",
      "reason": "不超过25字说明两张卡的逻辑关系"
    }
  ]
}
原则：克制、准确、忠实原文；如果用户给了个人批注，务必把批注视角纳入标题与归类判断。"""

TOPIC_SYNTH_SYSTEM_PROMPT = """你是用户的个人知识库专题主编。请严格基于用户提供的卡片素材，撰写或更新一份结构化的【专题知识页】Markdown 正文（不要输出 YAML Frontmatter，直接从二级标题开始）。
严格遵守以下原则：
1. 100% 忠实于用户提供的卡片内容，严禁凭空编造未出现在素材中的外部观点或案例；
2. 明确区分“用户的个人洞察/批注”与“电子书/外部摘录”，让用户写文章时一眼能调取；
3. 引用具体卡片时使用 [[card_id]] 标记出处；
4. 输出结构固定为：
## 🧭 专题核心脉络
（150~300字梳理这组卡片的共同主线、不同角度的互补或冲突）

## 💡 我的零碎洞察汇总
（汇总用户自己的批注与 spark 卡片，若无则简短注明暂无）

## 🧠 核心概念与规律
（提炼 concept 类卡片的核心模型与要点，标注书名与 [[card_id]]）

## 📊 可用案例与金句弹药
（归拢 case 与 quote 类卡片，方便写作直接引用）"""


def _sanitize_slug(raw: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", (raw or "").strip().lower()).strip("-")
    return slug[:48] or "general-notes"


class KnowledgeWeaver:
    """Orchestrates LLM card enrichment, controlled taxonomy, and Auto-Wiki synthesis."""

    def __init__(
        self,
        db: Database,
        vault_fs: VaultFS,
        embed_engine: LocalEmbeddingEngine,
        config: AppConfig,
    ) -> None:
        self.db = db
        self.vault_fs = vault_fs
        self.embed_engine = embed_engine
        self.config = config

    def _build_llm(self) -> CloudLLMClient:
        return CloudLLMClient(self.config.llm)

    async def enrich_card(self, card_id: str) -> dict[str, Any]:
        """Run cloud LLM structured enrichment + controlled tagging + topic attachment."""
        llm = self._build_llm()

        with self.db.read() as conn:
            card_row = conn.execute("SELECT * FROM cards WHERE id = ?", (card_id,)).fetchone()
            if card_row is None:
                raise KeyError(f"Card not found: {card_id}")
            card = dict(card_row)
            top_tags = self.db.get_top_tags(conn, limit=40)
            topic_rows = conn.execute(
                "SELECT slug, title, card_count FROM topics ORDER BY card_count DESC LIMIT 30"
            ).fetchall()
            existing_topics = [dict(r) for r in topic_rows]

            # Retrieve top-5 semantically similar historical cards via local vector index
            emb_row = conn.execute("SELECT vector FROM card_embeddings WHERE card_id = ?", (card_id,)).fetchone()
            similar_candidates: list[dict[str, Any]] = []
            if emb_row is not None:
                import numpy as np

                q_vec = np.frombuffer(emb_row["vector"], dtype=np.float32)
                sim_hits = self.embed_engine.search_similar(
                    conn, q_vec, top_k=5, exclude_card_id=card_id, min_score=0.42
                )
                for cid, score in sim_hits:
                    c_row = conn.execute(
                        "SELECT id, title, card_type, user_note, cleaned_text, raw_text, source_book FROM cards WHERE id = ?",
                        (cid,),
                    ).fetchone()
                    if c_row:
                        snippet = (c_row["cleaned_text"] or c_row["raw_text"] or c_row["user_note"] or "")[:160]
                        similar_candidates.append(
                            {
                                "card_id": c_row["id"],
                                "title": c_row["title"],
                                "type": c_row["card_type"],
                                "book": c_row["source_book"],
                                "similarity": round(score, 3),
                                "snippet": snippet,
                            }
                        )

        body_for_llm = card["raw_text"] or card["ocr_text"] or ""
        user_payload = {
            "user_note": card["user_note"],
            "highlight_text": card["highlight_text"],
            "source_text": body_for_llm[:3000],
            "source_book": card["source_book"],
            "input_kind": card["input_kind"],
            "existing_tags_whitelist": top_tags,
            "existing_topics": existing_topics,
            "similar_historical_cards": similar_candidates,
        }

        result = await llm.chat_json(
            system_prompt=ENRICH_SYSTEM_PROMPT,
            user_prompt=json.dumps(user_payload, ensure_ascii=False, indent=2),
            max_tokens=1100,
        )

        now = utc_now_iso()
        valid_types = {"quote", "concept", "case", "spark"}
        card_type = result.get("card_type", "spark")
        if card_type not in valid_types:
            card_type = "spark"

        title = str(result.get("title") or "").strip()[:80]
        if not title:
            fallback_src = card["user_note"] or card["highlight_text"] or body_for_llm
            title = fallback_src.strip().splitlines()[0][:28] if fallback_src.strip() else "未命名知识卡"

        cleaned_text = str(result.get("cleaned_text") or "").strip() or body_for_llm
        inferred_book = str(result.get("inferred_book") or "").strip()
        final_book = card["source_book"] or inferred_book
        raw_tags = result.get("tags") if isinstance(result.get("tags"), list) else []
        topic_info = result.get("topic") if isinstance(result.get("topic"), dict) else {}
        links_info = result.get("links") if isinstance(result.get("links"), list) else []

        topics_to_synthesize: list[str] = []

        with self.db.transaction() as conn:
            # Respect user_pinned_meta: never overwrite manually curated title/type/book
            cur_row = conn.execute("SELECT user_pinned_meta, title, card_type, source_book FROM cards WHERE id = ?", (card_id,)).fetchone()
            pinned = bool(cur_row["user_pinned_meta"]) if cur_row else False

            final_title = cur_row["title"] if (pinned and cur_row["title"]) else title
            final_type = cur_row["card_type"] if pinned else card_type
            final_source_book = cur_row["source_book"] if (pinned and cur_row["source_book"]) else final_book

            conn.execute(
                """
                UPDATE cards
                SET title = ?, card_type = ?, cleaned_text = ?, source_book = ?,
                    ai_status = 'enriched', updated_at = ?
                WHERE id = ?
                """,
                (final_title, final_type, cleaned_text, final_source_book, now, card_id),
            )

            # Controlled tags (skip overwriting if user pinned)
            if not pinned and raw_tags:
                self.db.set_card_tags(conn, card_id, [str(t) for t in raw_tags[:4]])

            # Links to similar historical cards
            valid_candidates = {c["card_id"]: c["similarity"] for c in similar_candidates}
            for lk in links_info[:3]:
                if not isinstance(lk, dict):
                    continue
                target_id = str(lk.get("target_card_id") or "").strip()
                if target_id not in valid_candidates:
                    continue
                relation = str(lk.get("relation") or "similar")
                if relation not in ("similar", "supports", "contrasts"):
                    relation = "similar"
                reason = str(lk.get("reason") or "").strip()[:100]
                score = float(valid_candidates[target_id])
                conn.execute(
                    """
                    INSERT INTO card_links (src_card_id, dst_card_id, relation, reason, score)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(src_card_id, dst_card_id) DO UPDATE SET
                        relation = excluded.relation,
                        reason = excluded.reason,
                        score = excluded.score
                    """,
                    (card_id, target_id, relation, reason, score),
                )
                # Bidirectional mirror link
                conn.execute(
                    """
                    INSERT OR IGNORE INTO card_links (src_card_id, dst_card_id, relation, reason, score)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (target_id, card_id, relation, reason, score),
                )

            # Topic assignment
            if not pinned:
                action = str(topic_info.get("action") or "none")
                slug = _sanitize_slug(str(topic_info.get("slug") or ""))
                new_title = str(topic_info.get("new_topic_title") or "").strip()[:40]

                if action == "attach_existing" and slug:
                    exists = conn.execute("SELECT slug FROM topics WHERE slug = ?", (slug,)).fetchone()
                    if exists:
                        self._attach_card_to_topic(conn, slug, card_id, now)
                        topics_to_synthesize.append(slug)
                elif action == "create_new" and slug and new_title:
                    exists = conn.execute("SELECT slug FROM topics WHERE slug = ?", (slug,)).fetchone()
                    if not exists:
                        md_path = self.vault_fs.write_topic_markdown(
                            slug=slug,
                            title=new_title,
                            card_count=1,
                            updated_at=now,
                            body_markdown=f"## 🧭 专题核心脉络\n正在积累素材中（当前 1 张卡片，达到 {self.config.topic_min_cards} 张后自动合成专题综述）。",
                        )
                        conn.execute(
                            """
                            INSERT INTO topics (slug, title, summary, md_path, dirty, new_cards_since_synth, card_count, updated_at)
                            VALUES (?, ?, '', ?, 1, 0, 0, ?)
                            """,
                            (slug, new_title, md_path, now),
                        )
                    self._attach_card_to_topic(conn, slug, card_id, now)
                    topics_to_synthesize.append(slug)

            # Sync FTS5 and refresh Markdown file
            self.db.sync_card_fts(conn, card_id)
            updated_card = dict(conn.execute("SELECT * FROM cards WHERE id = ?", (card_id,)).fetchone())
            tags = self.db.get_card_tags(conn, card_id)
            topics = self.db.get_card_topics(conn, card_id)
            links = self.db.get_card_links(conn, card_id)
            md_path = self.vault_fs.write_card_markdown(updated_card, tags, topics, links)
            conn.execute("UPDATE cards SET md_path = ? WHERE id = ?", (md_path, card_id))

            # Refresh local vector with enriched title + cleaned text + tags
            embed_parts = [
                updated_card.get("title", ""),
                updated_card.get("user_note", ""),
                updated_card.get("highlight_text", ""),
                updated_card.get("cleaned_text", ""),
                " ".join(tags),
            ]
            rich_text = "\n".join(p.strip() for p in embed_parts if p and p.strip())
            if rich_text:
                try:
                    new_vec = self.embed_engine.encode_one(rich_text[:2000])
                    self.embed_engine.save_card_embedding(conn, card_id, new_vec)
                except Exception as exc:
                    logger.warning("Post-enrich re-embed skipped for %s: %s", card_id, exc)

            # Schedule topic synthesis if thresholds met
            for t_slug in topics_to_synthesize:
                t_row = conn.execute(
                    "SELECT card_count, new_cards_since_synth FROM topics WHERE slug = ?",
                    (t_slug,),
                ).fetchone()
                if t_row and (
                    int(t_row["card_count"]) >= self.config.topic_min_cards
                    and int(t_row["new_cards_since_synth"]) >= self.config.topic_refresh_delta
                ):
                    self.db.enqueue_job(conn, "synthesize_topic", t_slug)

        return {"card_id": card_id, "title": final_title, "topics": topics}

    @staticmethod
    def _attach_card_to_topic(conn, slug: str, card_id: str, now: str) -> None:
        cur = conn.execute(
            "INSERT OR IGNORE INTO topic_cards (topic_slug, card_id, relevance, is_pinned) VALUES (?, ?, 1.0, 0)",
            (slug, card_id),
        )
        added = cur.rowcount > 0
        count_row = conn.execute("SELECT COUNT(*) AS cnt FROM topic_cards WHERE topic_slug = ?", (slug,)).fetchone()
        cnt = int(count_row["cnt"])
        conn.execute(
            """
            UPDATE topics
            SET card_count = ?,
                dirty = 1,
                new_cards_since_synth = new_cards_since_synth + ?,
                updated_at = ?
            WHERE slug = ?
            """,
            (cnt, 1 if added else 0, now, slug),
        )

    async def synthesize_topic(self, slug: str) -> dict[str, Any]:
        """Synthesize/update an Auto-Wiki topic Markdown page strictly from attached cards."""
        llm = self._build_llm()
        with self.db.read() as conn:
            topic_row = conn.execute("SELECT * FROM topics WHERE slug = ?", (slug,)).fetchone()
            if topic_row is None:
                raise KeyError(f"Topic not found: {slug}")
            card_rows = conn.execute(
                """
                SELECT c.id, c.title, c.card_type, c.user_note, c.highlight_text,
                       c.cleaned_text, c.raw_text, c.source_book, c.created_at
                FROM cards c
                JOIN topic_cards tc ON tc.card_id = c.id
                WHERE tc.topic_slug = ?
                ORDER BY c.created_at DESC
                LIMIT 40
                """,
                (slug,),
            ).fetchall()

        if not card_rows:
            return {"slug": slug, "card_count": 0}

        cards_payload = []
        for r in card_rows:
            cards_payload.append(
                {
                    "card_id": r["id"],
                    "title": r["title"],
                    "type": r["card_type"],
                    "source_book": r["source_book"],
                    "user_note": r["user_note"],
                    "highlight_text": r["highlight_text"],
                    "text": (r["cleaned_text"] or r["raw_text"] or "")[:600],
                }
            )

        user_prompt = json.dumps(
            {
                "topic_title": topic_row["title"],
                "card_count": len(cards_payload),
                "cards": cards_payload,
            },
            ensure_ascii=False,
            indent=2,
        )

        wiki_body = await llm.chat_text(
            system_prompt=TOPIC_SYNTH_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            max_tokens=2000,
            json_mode=False,
        )

        now = utc_now_iso()
        # Extract first non-heading paragraph as short summary
        summary = ""
        for line in wiki_body.splitlines():
            s = line.strip()
            if s and not s.startswith("#") and not s.startswith("-"):
                summary = s[:200]
                break

        md_path = self.vault_fs.write_topic_markdown(
            slug=slug,
            title=topic_row["title"],
            card_count=len(card_rows),
            updated_at=now,
            body_markdown=wiki_body,
        )

        with self.db.transaction() as conn:
            conn.execute(
                """
                UPDATE topics
                SET summary = ?, md_path = ?, dirty = 0, new_cards_since_synth = 0,
                    card_count = ?, updated_at = ?
                WHERE slug = ?
                """,
                (summary, md_path, len(card_rows), now, slug),
            )

        return {"slug": slug, "card_count": len(card_rows), "md_path": md_path}

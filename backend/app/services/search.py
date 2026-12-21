"""Hybrid search engine (SQLite FTS5 trigram + Local ONNX vector RRF) & Writing Ammo assembler."""

from __future__ import annotations

import logging
import re
import sqlite3
from typing import Any

from app.db.database import Database
from app.models.schemas import (
    CardLinkItem,
    CardOut,
    SearchHit,
    SearchRequest,
    SearchResponse,
    TopicSummaryOut,
    WritingAmmoResponse,
)
from app.services.embed_engine import LocalEmbeddingEngine

logger = logging.getLogger(__name__)


def build_card_out(conn: sqlite3.Connection, db: Database, row: sqlite3.Row) -> CardOut:
    cid = row["id"]
    tags = db.get_card_tags(conn, cid)
    topics = db.get_card_topics(conn, cid)
    links = [CardLinkItem(**lk) for lk in db.get_card_links(conn, cid)]
    img_path = row["image_path"] or ""
    img_url = f"/vault/{img_path}" if img_path else ""
    return CardOut(
        id=cid,
        input_kind=row["input_kind"],
        card_type=row["card_type"],
        ai_status=row["ai_status"],
        title=row["title"],
        raw_text=row["raw_text"],
        user_note=row["user_note"],
        ocr_text=row["ocr_text"],
        highlight_text=row["highlight_text"],
        cleaned_text=row["cleaned_text"],
        source_book=row["source_book"],
        image_path=img_path,
        image_url=img_url,
        md_path=row["md_path"],
        tags=tags,
        topics=topics,
        links=links,
        user_pinned_meta=bool(row["user_pinned_meta"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


class HybridSearchService:
    """Combines FTS5 keyword recall with local ONNX vector recall using Reciprocal Rank Fusion."""

    def __init__(self, db: Database, embed_engine: LocalEmbeddingEngine) -> None:
        self.db = db
        self.embed_engine = embed_engine

    @staticmethod
    def _fts_search(conn: sqlite3.Connection, query: str, limit: int = 40) -> list[str]:
        tokens = [t.strip() for t in re.split(r"\s+", query.strip()) if t.strip()]
        if not tokens:
            return []

        # FTS5 trigram needs >= 3 chars per term; fall back to LIKE for short queries
        if all(len(t) >= 3 for t in tokens):
            fts_expr = " OR ".join(f'"{t.replace(chr(34), "")}"' for t in tokens)
            try:
                rows = conn.execute(
                    """
                    SELECT card_id FROM cards_fts
                    WHERE cards_fts MATCH ?
                    ORDER BY bm25(cards_fts, 3.0, 2.5, 2.5, 1.0, 1.5)
                    LIMIT ?
                    """,
                    (fts_expr, limit),
                ).fetchall()
                if rows:
                    return [r["card_id"] for r in rows]
            except sqlite3.OperationalError:
                pass

        # Fallback substring LIKE search (works for 1-2 character Chinese keywords too)
        like_pat = f"%{tokens[0]}%"
        rows = conn.execute(
            """
            SELECT id FROM cards
            WHERE deleted_at = '' AND (
                title LIKE ? OR user_note LIKE ? OR highlight_text LIKE ?
                OR cleaned_text LIKE ? OR raw_text LIKE ? OR ocr_text LIKE ? OR source_book LIKE ?
            )
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (like_pat, like_pat, like_pat, like_pat, like_pat, like_pat, like_pat, limit),
        ).fetchall()
        return [r["id"] for r in rows]

    def search(self, req: SearchRequest) -> SearchResponse:
        query = req.query.strip()
        if not query:
            return SearchResponse(query=query, total=0, hits=[])

        with self.db.read() as conn:
            # 1) Keyword recall
            fts_ids = self._fts_search(conn, query, limit=40)
            fts_ranks = {cid: idx + 1 for idx, cid in enumerate(fts_ids)}

            # 2) Vector semantic recall (gracefully skipped if embedding model unavailable)
            vec_ranks: dict[str, int] = {}
            vec_sims: dict[str, float] = {}
            try:
                q_vec = self.embed_engine.encode_one(query)
                vec_hits = self.embed_engine.search_similar(conn, q_vec, top_k=40, min_score=0.25)
                for idx, (cid, sim) in enumerate(vec_hits):
                    vec_ranks[cid] = idx + 1
                    vec_sims[cid] = sim
            except Exception as exc:
                logger.warning("Local vector search skipped: %s", exc)

            candidate_ids = list(dict.fromkeys(list(fts_ranks.keys()) + list(vec_ranks.keys())))
            if not candidate_ids:
                return SearchResponse(query=query, total=0, hits=[])

            # 3) RRF Fusion
            scored: list[tuple[str, float]] = []
            for cid in candidate_ids:
                score = 0.0
                if cid in fts_ranks:
                    score += 1.0 / (60.0 + fts_ranks[cid])
                if cid in vec_ranks:
                    score += 1.2 / (60.0 + vec_ranks[cid])
                scored.append((cid, score))
            scored.sort(key=lambda x: x[1], reverse=True)

            # 4) Hydrate & apply metadata filters (exclude trashed cards)
            hits: list[SearchHit] = []
            for cid, score in scored:
                row = conn.execute("SELECT * FROM cards WHERE id = ? AND deleted_at = ''", (cid,)).fetchone()
                if row is None:
                    continue
                if req.card_type and row["card_type"] != req.card_type:
                    continue
                if req.source_book and req.source_book.lower() not in (row["source_book"] or "").lower():
                    continue
                if req.has_image is True and not row["image_path"]:
                    continue
                if req.has_image is False and row["image_path"]:
                    continue

                card_out = build_card_out(conn, self.db, row)
                if req.tag and not any(t.lower() == req.tag.lower() for t in card_out.tags):
                    continue

                hits.append(
                    SearchHit(
                        card=card_out,
                        score=round(score, 5),
                        fts_rank=fts_ranks.get(cid),
                        vec_rank=vec_ranks.get(cid),
                        vec_similarity=round(vec_sims[cid], 4) if cid in vec_sims else None,
                    )
                )
                if len(hits) >= req.limit:
                    break

        return SearchResponse(query=query, total=len(hits), hits=hits)

    def gather_writing_ammo(self, prompt: str, limit: int = 24) -> WritingAmmoResponse:
        """Assemble categorized writing ammunition (sparks, concepts, cases, quotes, topics)."""
        res = self.search(SearchRequest(query=prompt, limit=limit))

        sparks: list[SearchHit] = []
        concepts: list[SearchHit] = []
        cases: list[SearchHit] = []
        quotes: list[SearchHit] = []
        topic_counts: dict[str, int] = {}

        for hit in res.hits:
            ctype = hit.card.card_type
            if ctype == "spark":
                sparks.append(hit)
            elif ctype == "concept":
                concepts.append(hit)
            elif ctype == "case":
                cases.append(hit)
            elif ctype == "quote":
                quotes.append(hit)
            for slug in hit.card.topics:
                topic_counts[slug] = topic_counts.get(slug, 0) + 1

        related_topics: list[TopicSummaryOut] = []
        if topic_counts:
            top_slugs = sorted(topic_counts.keys(), key=lambda s: topic_counts[s], reverse=True)[:5]
            with self.db.read() as conn:
                for slug in top_slugs:
                    t_row = conn.execute("SELECT * FROM topics WHERE slug = ?", (slug,)).fetchone()
                    if t_row:
                        related_topics.append(
                            TopicSummaryOut(
                                slug=t_row["slug"],
                                title=t_row["title"],
                                summary=t_row["summary"],
                                card_count=int(t_row["card_count"]),
                                dirty=bool(t_row["dirty"]),
                                md_path=t_row["md_path"],
                                updated_at=t_row["updated_at"],
                            )
                        )

        return WritingAmmoResponse(
            prompt=prompt,
            sparks=sparks,
            concepts=concepts,
            cases=cases,
            quotes=quotes,
            related_topics=related_topics,
        )

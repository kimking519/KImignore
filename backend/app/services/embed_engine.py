"""Local lightweight ONNX Embedding engine (bge-small-zh-v1.5) + NumPy cosine recall."""

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path

import numpy as np

from app.db.database import utc_now_iso

logger = logging.getLogger(__name__)


class LocalEmbeddingEngine:
    """Pure ONNX Runtime text embedder (zero PyTorch, ~90MB model, millisecond CPU inference)."""

    def __init__(self, model_name: str, cache_dir: Path) -> None:
        self.model_name = model_name
        self.cache_dir = cache_dir
        self._model = None

    def _get_model(self):
        if self._model is None:
            from fastembed import TextEmbedding

            self.cache_dir.mkdir(parents=True, exist_ok=True)
            logger.info("Loading local ONNX embedding model '%s' (cache: %s)...", self.model_name, self.cache_dir)
            self._model = TextEmbedding(
                model_name=self.model_name,
                cache_dir=str(self.cache_dir),
            )
        return self._model

    def encode_one(self, text: str) -> np.ndarray:
        """Encode text into an L2-normalized float32 vector."""
        clean = (text or "").strip()
        if not clean:
            raise ValueError("Cannot embed empty text")
        model = self._get_model()
        vec = next(model.embed([clean]))
        arr = np.asarray(vec, dtype=np.float32)
        norm = float(np.linalg.norm(arr))
        if norm > 0:
            arr = arr / norm
        return arr

    def save_card_embedding(self, conn: sqlite3.Connection, card_id: str, vec: np.ndarray) -> None:
        arr = np.asarray(vec, dtype=np.float32)
        conn.execute(
            """
            INSERT INTO card_embeddings (card_id, model_name, dim, vector, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(card_id) DO UPDATE SET
                model_name = excluded.model_name,
                dim = excluded.dim,
                vector = excluded.vector,
                updated_at = excluded.updated_at
            """,
            (card_id, self.model_name, int(arr.shape[0]), arr.tobytes(), utc_now_iso()),
        )

    @staticmethod
    def search_similar(
        conn: sqlite3.Connection,
        query_vec: np.ndarray,
        top_k: int = 20,
        exclude_card_id: str | None = None,
        min_score: float = 0.0,
    ) -> list[tuple[str, float]]:
        """Vectorized cosine similarity search over SQLite float32 BLOBs."""
        rows = conn.execute("SELECT card_id, dim, vector FROM card_embeddings").fetchall()
        if not rows:
            return []

        q = np.asarray(query_vec, dtype=np.float32)
        q_dim = int(q.shape[0])

        card_ids: list[str] = []
        vectors: list[np.ndarray] = []
        for r in rows:
            cid = r["card_id"]
            if exclude_card_id and cid == exclude_card_id:
                continue
            if int(r["dim"]) != q_dim:
                continue
            card_ids.append(cid)
            vectors.append(np.frombuffer(r["vector"], dtype=np.float32))

        if not vectors:
            return []

        mat = np.vstack(vectors)  # (N, D)
        scores = mat @ q  # Both L2-normalized => cosine similarity

        if top_k < len(scores):
            idx = np.argpartition(scores, -top_k)[-top_k:]
            idx = idx[np.argsort(scores[idx])[::-1]]
        else:
            idx = np.argsort(scores)[::-1]

        hits: list[tuple[str, float]] = []
        for i in idx:
            sc = float(scores[i])
            if sc >= min_score:
                hits.append((card_ids[int(i)], sc))
        return hits

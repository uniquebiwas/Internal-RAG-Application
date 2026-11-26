"""Vector similarity search service leveraging pgvector and fallback computation."""

import json
import math
from typing import List, Optional, Tuple
from sqlalchemy import bindparam, text
from sqlalchemy.orm import Session
from backend.app.core.config import settings
from backend.app.core.database import is_sqlite
from backend.app.core.logging import logger
from backend.app.models.document import DocumentChunk


def cosine_similarity(v1: List[float], v2: List[float]) -> float:
    """Compute cosine similarity between two vectors."""
    if not v1 or not v2 or len(v1) != len(v2):
        return 0.0
    dot = sum(a * b for a, b in zip(v1, v2))
    norm_a = math.sqrt(sum(a * a for a in v1))
    norm_b = math.sqrt(sum(b * b for b in v2))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


class VectorService:
    @staticmethod
    def search_similar_chunks(
        db: Session,
        query_vector: List[float],
        top_k: int = 5,
        similarity_threshold: float = 0.5,
        allowed_doc_ids: Optional[List[int]] = None,
    ) -> List[Tuple[DocumentChunk, float]]:
        """Search top-K similar chunks using pgvector on Postgres, or cosine calculation on SQLite."""
        if not query_vector:
            return []

        # If allowed_doc_ids list is explicitly empty, user has no access to any documents
        if allowed_doc_ids is not None and len(allowed_doc_ids) == 0:
            return []

        if not is_sqlite:
            try:
                # Native PostgreSQL pgvector cosine similarity:
                # 1 - (embedding <=> '[v1, v2, ...]')
                vec_str = "[" + ",".join(str(float(x)) for x in query_vector) + "]"
                doc_filter_sql = ""
                params = {"vec": vec_str, "top_k": top_k}

                if allowed_doc_ids is not None:
                    # Parameterize document IDs
                    doc_ids_tuple = tuple(allowed_doc_ids)
                    doc_filter_sql = "AND c.document_id IN :doc_ids"
                    params["doc_ids"] = doc_ids_tuple

                sql = f"""
                    SELECT c.id, (1 - (c.embedding <=> :vec)) AS similarity
                    FROM document_chunks c
                    JOIN documents d ON d.id = c.document_id
                    WHERE d.status = 'indexed' {doc_filter_sql}
                    ORDER BY c.embedding <=> :vec ASC
                    LIMIT :top_k
                """
                statement = text(sql)
                if allowed_doc_ids is not None:
                    statement = statement.bindparams(bindparam("doc_ids", expanding=True))
                results = db.execute(statement, params).fetchall()

                chunk_scores: List[Tuple[DocumentChunk, float]] = []
                for row in results:
                    chunk_id, sim = row[0], float(row[1])
                    if sim >= similarity_threshold:
                        chunk = db.query(DocumentChunk).filter(DocumentChunk.id == chunk_id).first()
                        if chunk:
                            chunk_scores.append((chunk, sim))
                return chunk_scores
            except Exception as e:
                logger.warning(f"Native pgvector query failed ({e}); falling back to in-memory cosine ranking.")

        # Fallback in-memory cosine search (for SQLite or when pgvector query fallback is triggered)
        query = db.query(DocumentChunk).join(DocumentChunk.document)
        query = query.filter(DocumentChunk.document.has(status="indexed"))
        if allowed_doc_ids is not None:
            query = query.filter(DocumentChunk.document_id.in_(allowed_doc_ids))

        chunks = query.all()
        scored: List[Tuple[DocumentChunk, float]] = []

        for chunk in chunks:
            chunk_vec = chunk.embedding
            if isinstance(chunk_vec, str):
                try:
                    chunk_vec = json.loads(chunk_vec)
                except Exception:
                    continue
            if isinstance(chunk_vec, (list, tuple)):
                sim = cosine_similarity(query_vector, chunk_vec)
                if sim >= similarity_threshold:
                    scored.append((chunk, sim))

        scored.sort(key=lambda x: x[1], reverse=True)
        return scored[:top_k]

"""Hybrid retrieval service combining vector similarity and weighted keyword matching."""

import re
from typing import Dict, List, Optional, Tuple
from sqlalchemy import case, desc, or_
from sqlalchemy.orm import Session
from backend.app.core.logging import logger
from backend.app.models.document import Document, DocumentChunk
from backend.app.models.user import User
from backend.app.services.embedding_service import EmbeddingService
from backend.app.services.permission_service import PermissionService
from backend.app.services.vector_service import VectorService

STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "been", "can", "could", "did",
    "do", "does", "for", "from", "has", "have", "how", "i", "in", "is", "it",
    "me", "of", "on", "or", "our", "please", "should", "that", "the", "their",
    "them", "there", "this", "to", "us", "was", "we", "what", "when", "where",
    "which", "who", "why", "will", "with", "would", "you", "your",
}


def _query_terms(query: str) -> List[str]:
    """Keep useful terms and short technical acronyms such as AI or ML."""
    return list(dict.fromkeys(
        word for word in re.findall(r"[a-z0-9]+", query.lower())
        if word not in STOP_WORDS and (len(word) >= 3 or word in {"ai", "ml", "hr", "it"})
    ))


class RetrievalService:
    def __init__(self, embedding_service: Optional[EmbeddingService] = None):
        self.embedding_service = embedding_service or EmbeddingService()

    def retrieve_context(
        self,
        db: Session,
        query: str,
        user: User,
        top_k: int = 5,
        similarity_threshold: float = 0.5,
        enable_hybrid: bool = True,
    ) -> List[Tuple[DocumentChunk, float]]:
        """Return permission-filtered, relevance-ranked document chunks."""
        accessible_doc_ids = PermissionService.get_accessible_document_ids(db, user)
        if not accessible_doc_ids:
            logger.info(f"User {user.email} has no accessible documents.")
            return []

        query_vector = self.embedding_service.embed_query(query)
        vector_results = VectorService.search_similar_chunks(
            db=db,
            query_vector=query_vector,
            top_k=top_k * 2,
            similarity_threshold=similarity_threshold,
            allowed_doc_ids=accessible_doc_ids,
        )
        if not enable_hybrid:
            return vector_results[:top_k]

        terms = _query_terms(query)
        keyword_results: List[Tuple[DocumentChunk, float]] = []
        if terms:
            term_conditions = []
            for term in terms:
                pattern = f"%{term}%"
                term_conditions.append(
                    or_(
                        DocumentChunk.content.ilike(pattern),
                        Document.title.ilike(pattern),
                        Document.filename.ilike(pattern),
                    )
                )

            match_count = sum(
                (case((condition, 1), else_=0) for condition in term_conditions)
            )
            keyword_candidates = (
                db.query(DocumentChunk, Document.title, Document.filename)
                .join(Document, Document.id == DocumentChunk.document_id)
                .filter(
                    Document.id.in_(accessible_doc_ids),
                    Document.status == "indexed",
                    or_(*term_conditions),
                )
                .order_by(desc(match_count))
                .limit(top_k * 4)
                .all()
            )

            for chunk, title, filename in keyword_candidates:
                matched_terms = 0
                content = chunk.content.lower()
                title_text = f"{title} {filename}".lower()
                for term in terms:
                    if term in content or term in title_text:
                        matched_terms += 1
                coverage = matched_terms / len(terms)
                title_boost = 0.15 if any(term in title_text for term in terms) else 0.0
                keyword_results.append((chunk, min(1.0, coverage + title_boost)))

        if not keyword_results:
            return vector_results[:top_k]

        vector_by_id: Dict[int, float] = {chunk.id: score for chunk, score in vector_results}
        keyword_by_id: Dict[int, float] = {chunk.id: score for chunk, score in keyword_results}
        chunks_by_id: Dict[int, DocumentChunk] = {
            chunk.id: chunk for chunk, _ in vector_results + keyword_results
        }

        # Reciprocal-rank fusion is used only as a small ordering tie-breaker;
        # the returned score remains a relevance estimate, not the RRF value.
        fused_ranks: Dict[int, float] = {}
        for rank, (chunk, _) in enumerate(vector_results, start=1):
            fused_ranks[chunk.id] = fused_ranks.get(chunk.id, 0.0) + 1.0 / (60 + rank)
        for rank, (chunk, _) in enumerate(keyword_results, start=1):
            fused_ranks[chunk.id] = fused_ranks.get(chunk.id, 0.0) + 1.0 / (60 + rank)
        max_fused = max(fused_ranks.values(), default=1.0)

        ranked: List[Tuple[DocumentChunk, float, float]] = []
        for chunk_id, chunk in chunks_by_id.items():
            vector_score = vector_by_id.get(chunk_id)
            keyword_score = keyword_by_id.get(chunk_id)
            if vector_score is not None and keyword_score is not None:
                relevance = 0.65 * vector_score + 0.35 * keyword_score
            elif vector_score is not None:
                relevance = vector_score
            else:
                relevance = keyword_score or 0.0
            rank_bonus = 0.02 * fused_ranks.get(chunk_id, 0.0) / max_fused
            ranked.append((chunk, min(1.0, relevance + rank_bonus), fused_ranks.get(chunk_id, 0.0)))

        ranked.sort(key=lambda result: (result[1], result[2]), reverse=True)
        results = [(chunk, round(score, 4)) for chunk, score, _ in ranked[:top_k]]
        logger.info(f"Retrieved {len(results)} chunks for query: '{query[:40]}...'")
        return results

"""Provider-independent Embedding generation service (SentenceTransformers, OpenAI, Ollama)."""

import math
import hashlib
from typing import List, Optional
import httpx
from backend.app.core.config import settings
from backend.app.core.logging import logger

# Lazy load sentence-transformers or local model if requested
_local_st_model = None


def normalize_vector(vec: List[float]) -> List[float]:
    """Normalize vector to unit length (L2 norm) for cosine similarity."""
    norm = math.sqrt(sum(x * x for x in vec))
    if norm == 0:
        return vec
    return [x / norm for x in vec]


def deterministic_fallback_embedding(text: str, dim: int = 384) -> List[float]:
    """Deterministic hash-based dense embedding fallback when offline or in lightweight test mode."""
    vec = [0.0] * dim
    words = text.lower().split()
    if not words:
        words = ["empty"]
    for w in words:
        # Generate stable bucket indices using SHA256
        h = int(hashlib.sha256(w.encode("utf-8")).hexdigest(), 16)
        for i in range(8):
            idx = (h + i * 47) % dim
            sign = 1.0 if ((h >> i) & 1) else -1.0
            vec[idx] += sign * (1.0 / math.sqrt(len(words)))
    return normalize_vector(vec)


class EmbeddingService:
    def __init__(
        self,
        provider: Optional[str] = None,
        model_name: Optional[str] = None,
        api_key: Optional[str] = None,
        api_base: Optional[str] = None,
        dimension: Optional[int] = None,
    ):
        self.provider = (provider or settings.EMBEDDING_PROVIDER).lower()
        self.model_name = model_name or settings.EMBEDDING_MODEL
        self.api_key = api_key or settings.EMBEDDING_API_KEY
        self.api_base = api_base or settings.EMBEDDING_API_BASE
        self.dimension = dimension or settings.EMBEDDING_DIMENSION

    def embed_texts(self, texts: List[str]) -> List[List[float]]:
        """Generate vector embeddings for a list of texts."""
        if not texts:
            return []

        if self.provider == "openai" and self.api_key:
            return self._embed_openai(texts)
        elif self.provider == "ollama":
            return self._embed_ollama(texts)
        elif self.provider == "sentence_transformers":
            return self._embed_sentence_transformers(texts)
        else:
            return [deterministic_fallback_embedding(t, self.dimension) for t in texts]

    def embed_query(self, text: str) -> List[float]:
        """Embed a single query string."""
        results = self.embed_texts([text])
        return results[0] if results else [0.0] * self.dimension

    def _embed_openai(self, texts: List[str]) -> List[List[float]]:
        url = (self.api_base or "https://api.openai.com/v1").rstrip("/") + "/embeddings"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "input": texts,
            "model": self.model_name or "text-embedding-3-small",
        }
        try:
            with httpx.Client(timeout=30.0) as client:
                res = client.post(url, headers=headers, json=payload)
                res.raise_for_status()
                data = res.json()
                embeddings = [item["embedding"] for item in data["data"]]
                return [normalize_vector(emb) for emb in embeddings]
        except Exception as e:
            logger.error(f"OpenAI embedding call failed: {e}. Falling back to local fallback embedding.")
            return [deterministic_fallback_embedding(t, self.dimension) for t in texts]

    def _embed_ollama(self, texts: List[str]) -> List[List[float]]:
        base_url = (self.api_base or "http://localhost:11434").rstrip("/")
        url = f"{base_url}/api/embeddings"
        embeddings = []
        try:
            with httpx.Client(timeout=30.0) as client:
                for t in texts:
                    res = client.post(url, json={"model": self.model_name or "nomic-embed-text", "prompt": t})
                    res.raise_for_status()
                    emb = res.json().get("embedding", [])
                    embeddings.append(normalize_vector(emb))
            return embeddings
        except Exception as e:
            logger.error(f"Ollama embedding failed: {e}. Falling back.")
            return [deterministic_fallback_embedding(t, self.dimension) for t in texts]

    def _embed_sentence_transformers(self, texts: List[str]) -> List[List[float]]:
        global _local_st_model
        try:
            if _local_st_model is None:
                from sentence_transformers import SentenceTransformer
                _local_st_model = SentenceTransformer(self.model_name)
            embeddings = _local_st_model.encode(texts, normalize_embeddings=True)
            return [emb.tolist() for emb in embeddings]
        except Exception as e:
            logger.warning(f"SentenceTransformer not loaded or failed ({e}); using deterministic fallback embeddings.")
            return [deterministic_fallback_embedding(t, self.dimension) for t in texts]

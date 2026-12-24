import hashlib
import math
import re
from typing import Protocol


class Embedder(Protocol):
    dim: int

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class HashEmbedder:
    """Deterministic bag-of-words hashing embedder. For tests and local dev only: NOT semantic."""

    def __init__(self, dim: int = 1024):
        self.dim = dim

    def embed(self, texts: list[str]) -> list[list[float]]:
        out = []
        for text in texts:
            vec = [0.0] * self.dim
            for tok in re.findall(r"\w+", text.lower()):
                h = int.from_bytes(hashlib.sha256(tok.encode()).digest()[:8], "big")
                vec[h % self.dim] += 1.0 if (h >> 63) & 1 else -1.0
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            out.append([v / norm for v in vec])
        return out


class SentenceTransformerEmbedder:
    """BGE-M3 (1024-dim) via sentence-transformers. Requires the optional `embeddings` extra (torch)."""

    def __init__(self, model_name: str = "BAAI/bge-m3"):
        from sentence_transformers import SentenceTransformer

        self._model = SentenceTransformer(model_name)
        self.dim = int(self._model.get_sentence_embedding_dimension())

    def embed(self, texts: list[str]) -> list[list[float]]:
        return self._model.encode(texts, normalize_embeddings=True, batch_size=16).tolist()


_cached: Embedder | None = None


def get_embedder(backend: str, model_name: str, dim: int) -> Embedder:
    global _cached
    if _cached is None:
        if backend == "hash":
            _cached = HashEmbedder(dim)
        elif backend == "sentence-transformers":
            _cached = SentenceTransformerEmbedder(model_name)
        else:
            raise ValueError(f"Unknown embedder backend: {backend}")
    return _cached

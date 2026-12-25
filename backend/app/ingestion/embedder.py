import hashlib
import math
import re
import threading
from dataclasses import dataclass
from typing import Protocol


class Embedder(Protocol):
    dim: int
    name: str

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...
    def embed_query(self, text: str) -> list[float]: ...


class HashEmbedder:
    """Deterministic bag-of-words hashing embedder. For tests and local dev only: NOT semantic."""

    name = "hash"

    def __init__(self, dim: int = 1024):
        self.dim = dim

    def _one(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        for tok in re.findall(r"\w+", text.lower()):
            h = int.from_bytes(hashlib.sha256(tok.encode()).digest()[:8], "big")
            vec[h % self.dim] += 1.0 if (h >> 63) & 1 else -1.0
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._one(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._one(text)


@dataclass(frozen=True)
class ModelProfile:
    """How a model wants its inputs formatted. Asymmetric models need different query/document prefixes."""

    query_prefix: str = ""
    document_prefix: str = ""
    bf16: bool = False  # EmbeddingGemma: bfloat16 or float32 only, float16 is unsafe


PROFILES: dict[str, ModelProfile] = {
    "BAAI/bge-m3": ModelProfile(),  # no instruction prefix needed
    # Prefixes taken from the model card (https://huggingface.co/google/embeddinggemma-2), prompts
    # "SearchQuery" and "Document". Verified against the loaded model's own `prompts` at startup.
    "google/embeddinggemma-2": ModelProfile(
        query_prefix="task: search result | query: ", document_prefix="title: none | text: ", bf16=True),
    "google/embeddinggemma-300m": ModelProfile(
        query_prefix="task: search result | query: ", document_prefix="title: none | text: ", bf16=True),
}


class SentenceTransformerEmbedder:
    """Any sentence-transformers model, with per-model prefixes, optional Matryoshka truncation.

    Needs the optional `requirements-embeddings.txt` (torch). The first use downloads the model.
    """

    def __init__(self, model_name: str = "BAAI/bge-m3", max_seq_length: int = 512,
                 truncate_dim: int | None = None, profile: ModelProfile | None = None):
        import torch
        from sentence_transformers import SentenceTransformer

        self.name = model_name
        self.profile = profile or PROFILES.get(model_name, ModelProfile())
        kwargs = {"model_kwargs": {"torch_dtype": torch.bfloat16}} if self.profile.bf16 else {}
        self._model = SentenceTransformer(model_name, truncate_dim=truncate_dim, **kwargs)
        self._model.max_seq_length = max_seq_length  # bounds memory/latency; chunks are ~1500 chars
        self.dim = int(self._model.get_sentence_embedding_dimension())

    def _encode(self, texts: list[str]) -> list[list[float]]:
        # float32 cast: pgvector and JSON need plain floats; normalize so cosine == dot product
        return self._model.encode(texts, normalize_embeddings=True, batch_size=16,
                                  convert_to_numpy=True).astype("float32").tolist()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._encode([self.profile.document_prefix + t for t in texts])

    def embed_query(self, text: str) -> list[float]:
        return self._encode([self.profile.query_prefix + text])[0]


_cached: Embedder | None = None
_lock = threading.Lock()  # the startup warm-up and a first request must not load the model twice


def get_embedder(backend: str, model_name: str, dim: int, truncate_dim: int | None = None,
                 max_seq_length: int = 512) -> Embedder:
    """Process-wide singleton. `dim` must equal the database vector column size (chunks.embedding)."""
    global _cached
    if _cached is not None:
        return _cached
    with _lock:
        return _load(backend, model_name, dim, truncate_dim, max_seq_length)


def _load(backend: str, model_name: str, dim: int, truncate_dim: int | None, max_seq_length: int) -> Embedder:
    global _cached
    if _cached is None:
        if backend == "hash":
            emb: Embedder = HashEmbedder(dim)
        elif backend == "sentence-transformers":
            emb = SentenceTransformerEmbedder(model_name, max_seq_length=max_seq_length, truncate_dim=truncate_dim)
        else:
            raise ValueError(f"Unknown embedder backend: {backend}")
        if emb.dim != dim:
            raise ValueError(
                f"Embedder dimension {emb.dim} != configured embedding_dim {dim}; "
                f"the database column is vector({dim}). Changing models needs a migration + re-embed."
            )
        _cached = emb
    return _cached

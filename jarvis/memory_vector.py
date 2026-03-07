from __future__ import annotations

import hashlib
from typing import Any

from .config import Settings

try:
    import chromadb
    from chromadb.api.types import Documents, EmbeddingFunction
except ImportError:  # pragma: no cover - exercised in environments without deps
    chromadb = None
    Documents = list[str]

    class EmbeddingFunction:  # type: ignore[override]
        pass


class HashEmbeddingFunction(EmbeddingFunction):
    def __init__(self, dimension: int = 64) -> None:
        self.dimension = dimension

    @staticmethod
    def name() -> str:
        return "hash-embedding"

    def get_config(self) -> dict[str, int]:
        return {"dimension": self.dimension}

    @staticmethod
    def build_from_config(config: dict[str, int]) -> "HashEmbeddingFunction":
        return HashEmbeddingFunction(dimension=config.get("dimension", 64))

    def __call__(self, input: Documents) -> list[list[float]]:
        vectors: list[list[float]] = []
        for document in input:
            buckets = [0.0] * self.dimension
            for token in document.lower().split():
                digest = hashlib.md5(token.encode("utf-8")).digest()
                index = digest[0] % self.dimension
                buckets[index] += 1.0
            norm = sum(value * value for value in buckets) ** 0.5 or 1.0
            vectors.append([value / norm for value in buckets])
        return vectors


class MemoryVectorStore:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.embedding_fn = HashEmbeddingFunction()
        self._fallback_store: dict[str, tuple[str, dict[str, Any]]] = {}
        self.collection = None
        if chromadb:
            client = chromadb.PersistentClient(path=str(settings.chroma_path))
            self.collection = client.get_or_create_collection(
                name="jarvis_memory",
                embedding_function=self.embedding_fn,
            )

    def add(self, *, item_id: str, document: str, metadata: dict[str, Any]) -> None:
        if self.collection:
            self.collection.upsert(
                ids=[item_id],
                documents=[document],
                metadatas=[metadata],
            )
            return
        self._fallback_store[item_id] = (document, metadata)

    def query(self, query_text: str, limit: int = 5) -> list[dict[str, Any]]:
        if self.collection:
            result = self.collection.query(query_texts=[query_text], n_results=limit)
            documents = result.get("documents", [[]])[0]
            metadatas = result.get("metadatas", [[]])[0]
            ids = result.get("ids", [[]])[0]
            return [
                {"id": item_id, "document": document, "metadata": metadata}
                for item_id, document, metadata in zip(ids, documents, metadatas)
            ]

        scored = []
        query_tokens = set(query_text.lower().split())
        for item_id, (document, metadata) in self._fallback_store.items():
            overlap = len(query_tokens.intersection(document.lower().split()))
            scored.append((overlap, item_id, document, metadata))
        scored.sort(reverse=True)
        return [
            {"id": item_id, "document": document, "metadata": metadata}
            for _, item_id, document, metadata in scored[:limit]
        ]

    def count(self) -> int:
        if self.collection:
            return int(self.collection.count())
        return len(self._fallback_store)

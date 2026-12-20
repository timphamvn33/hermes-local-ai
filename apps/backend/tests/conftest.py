"""Shared test helpers: a deterministic fake embedder (no model download)."""
import hashlib
import re

import numpy as np
import pytest

from app.knowledge.store import KnowledgeStore


class FakeEmbedder:
    """Bag-of-words hashed into 256 dims: similar words -> similar vectors."""

    name = "fake-embedder"

    def _vec(self, text: str) -> np.ndarray:
        v = np.zeros(256, dtype=np.float32)
        for w in re.findall(r"\w+", text.lower()):
            v[int(hashlib.md5(w.encode()).hexdigest(), 16) % 256] += 1
        n = np.linalg.norm(v)
        return v / n if n else v

    def embed_passages(self, texts):
        return np.vstack([self._vec(t) for t in texts])

    def embed_query(self, text):
        return self._vec(text)


@pytest.fixture
def kb(tmp_path):
    return KnowledgeStore(tmp_path / "kb.sqlite", FakeEmbedder())

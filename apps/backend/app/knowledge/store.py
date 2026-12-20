"""Local knowledge base: documents -> chunks -> embeddings, with hybrid search.

Storage is one SQLite file (WAL), shared by the backend (writes) and the
`knowledge` MCP server that Hermes calls (reads):
  docs        one row per uploaded file (deduplicated by sha256)
  chunks      text pieces with page number and a float32 embedding
  chunks_fts  FTS5 index over chunks.text for BM25 keyword search
Search = BM25 top-N  +  cosine top-N  ->  Reciprocal Rank Fusion.
The embedding model name is stored in `meta`; a mismatch refuses to search
(mixing models silently returns garbage).
"""
from __future__ import annotations

import hashlib
import io
import os
import re
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Protocol

import numpy as np

DEFAULT_MODEL = os.environ.get("HARNESS_EMBED_MODEL", "BAAI/bge-small-en-v1.5")
SUPPORTED = {".pdf", ".txt", ".md", ".markdown", ".csv", ".json", ".log", ".py", ".ts", ".html"}
CHUNK_CHARS = 1000
CHUNK_OVERLAP = 150
RRF_K = 60
CANDIDATES = 30
MAX_FILE_BYTES = 50 * 1024 * 1024


class Embedder(Protocol):
    name: str

    def embed_passages(self, texts: list[str]) -> np.ndarray: ...
    def embed_query(self, text: str) -> np.ndarray: ...


class FastEmbedder:
    """ONNX embeddings on CPU (fastembed); the model downloads once on first use."""

    def __init__(self, name: str = DEFAULT_MODEL, threads: int | None = None):
        self.name = name
        self._threads = threads or max(1, min(4, (os.cpu_count() or 4) // 2))
        self._model = None
        self._lock = threading.Lock()

    def _get(self):
        with self._lock:
            if self._model is None:
                os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
                os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
                from fastembed import TextEmbedding
                cache = Path(__file__).resolve().parents[4] / "data" / "models" / "embeddings"
                self._model = TextEmbedding(self.name, threads=self._threads, cache_dir=str(cache))
            return self._model

    def embed_passages(self, texts: list[str]) -> np.ndarray:
        return _normalize(np.array(list(self._get().passage_embed(texts, batch_size=32)), dtype=np.float32))

    def embed_query(self, text: str) -> np.ndarray:
        return _normalize(np.array(list(self._get().query_embed([text])), dtype=np.float32))[0]


def _normalize(m: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(m, axis=-1, keepdims=True)
    return m / np.where(n == 0, 1, n)


class KnowledgeError(ValueError):
    pass


@dataclass
class Hit:
    doc_id: int
    doc_name: str
    page: int | None
    text: str
    score: float

    def as_dict(self) -> dict:
        return {"doc_id": self.doc_id, "doc": self.doc_name, "page": self.page,
                "text": self.text, "score": round(self.score, 4)}


# ---------- parsing & chunking ----------

def extract_pages(filename: str, data: bytes) -> list[tuple[int | None, str]]:
    """Return [(page_number or None, text)]."""
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED:
        raise KnowledgeError(f"Unsupported file type {ext or '(none)'}; use: {', '.join(sorted(SUPPORTED))}")
    if ext == ".pdf":
        from pypdf import PdfReader
        try:
            reader = PdfReader(io.BytesIO(data))
            pages = [(i + 1, (p.extract_text() or "")) for i, p in enumerate(reader.pages)]
        except Exception as exc:  # noqa: BLE001 - pypdf raises many types
            raise KnowledgeError(f"Could not read PDF: {exc}") from exc
        if not any(t.strip() for _, t in pages):
            raise KnowledgeError("PDF has no extractable text (scanned image? OCR is not supported yet)")
        return pages # pyright: ignore[reportReturnType]
    for enc in ("utf-8-sig", "utf-16", "cp1252"):
        try:
            return [(None, data.decode(enc))]
        except UnicodeDecodeError:
            continue
    raise KnowledgeError("Could not decode text file")


def chunk_pages(pages: Iterable[tuple[int | None, str]], size: int = CHUNK_CHARS,
                overlap: int = CHUNK_OVERLAP) -> list[tuple[int | None, str]]:
    """Paragraph-aware chunks of ~size chars with overlap, keeping page numbers."""
    out: list[tuple[int | None, str]] = []
    for page, text in pages:
        text = re.sub(r"[ \t]+", " ", text.replace("\r\n", "\n")).strip()
        if not text:
            continue
        paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
        buf = ""
        for para in paras:
            while len(para) > size:  # hard-split giant paragraphs
                cut = para.rfind(" ", 0, size)
                cut = cut if cut > size // 2 else size
                piece, para = para[:cut], para[cut:].lstrip()
                if buf:
                    out.append((page, buf))
                    buf = ""
                out.append((page, piece))
            if len(buf) + len(para) + 2 <= size:
                buf = f"{buf}\n\n{para}" if buf else para
            else:
                if buf:
                    out.append((page, buf))
                tail = buf[-overlap:] if buf and overlap else ""
                buf = f"{tail}\n\n{para}".strip() if tail else para
        if buf:
            out.append((page, buf))
    return out


# ---------- store ----------

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS docs (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL, size INTEGER NOT NULL,
  sha256 TEXT NOT NULL UNIQUE, pages INTEGER, chunks INTEGER NOT NULL, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS chunks (
  id INTEGER PRIMARY KEY, doc_id INTEGER NOT NULL REFERENCES docs(id) ON DELETE CASCADE,
  ord INTEGER NOT NULL, page INTEGER, text TEXT NOT NULL, emb BLOB NOT NULL);
CREATE INDEX IF NOT EXISTS chunks_doc ON chunks(doc_id);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(text, content='chunks', content_rowid='id');
CREATE TRIGGER IF NOT EXISTS chunks_ai AFTER INSERT ON chunks BEGIN
  INSERT INTO chunks_fts(rowid, text) VALUES (new.id, new.text); END;
CREATE TRIGGER IF NOT EXISTS chunks_ad AFTER DELETE ON chunks BEGIN
  INSERT INTO chunks_fts(chunks_fts, rowid, text) VALUES ('delete', old.id, old.text); END;
"""


class KnowledgeStore:
    def __init__(self, path: Path, embedder: Embedder):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.embedder = embedder
        self._lock = threading.RLock()
        self._matrix: tuple[str, np.ndarray, np.ndarray] | None = None  # (version, ids, vectors)
        with self._conn() as c:
            c.executescript(SCHEMA)

    def _conn(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.path, timeout=30)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA foreign_keys=ON")
        return c

    def _meta(self, c, key: str) -> str | None:
        row = c.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row["value"] if row else None

    def _bump(self, c) -> None:
        c.execute("INSERT INTO meta(key,value) VALUES('version',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                  (str(time.time_ns()),))

    def _check_model(self, c) -> None:
        stored = self._meta(c, "embed_model")
        if stored and stored != self.embedder.name and c.execute("SELECT 1 FROM chunks LIMIT 1").fetchone():
            raise KnowledgeError(f"Index was built with {stored} but the embedder is {self.embedder.name}; re-index first")

    # --- writes ---
    def add_document(self, name: str, data: bytes) -> dict:
        if len(data) > MAX_FILE_BYTES:
            raise KnowledgeError(f"File too large (max {MAX_FILE_BYTES // 2**20} MB)")
        name = Path(name).name or "document"
        sha = hashlib.sha256(data).hexdigest()
        with self._lock, self._conn() as c:
            self._check_model(c)
            if row := c.execute("SELECT * FROM docs WHERE sha256=?", (sha,)).fetchone():
                return {**dict(row), "duplicate": True}
        pages = extract_pages(name, data)
        chunks = chunk_pages(pages)
        if not chunks:
            raise KnowledgeError("No text found in file")
        vecs = self.embedder.embed_passages([f"{name}\n{t}" for _, t in chunks])
        with self._lock, self._conn() as c:
            cur = c.execute(
                "INSERT INTO docs(name,kind,size,sha256,pages,chunks,created_at) VALUES(?,?,?,?,?,?,?)",
                (name, Path(name).suffix.lower().lstrip("."), len(data), sha,
                 len(pages) if pages[0][0] is not None else None, len(chunks), time.time()))
            doc_id = cur.lastrowid
            c.executemany("INSERT INTO chunks(doc_id,ord,page,text,emb) VALUES(?,?,?,?,?)",
                          [(doc_id, i, p, t, v.astype(np.float32).tobytes()) for i, ((p, t), v) in enumerate(zip(chunks, vecs))])
            c.execute("INSERT INTO meta(key,value) VALUES('embed_model',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                      (self.embedder.name,))
            self._bump(c)
            return {**dict(c.execute("SELECT * FROM docs WHERE id=?", (doc_id,)).fetchone()), "duplicate": False}

    def delete_document(self, doc_id: int) -> bool:
        with self._lock, self._conn() as c:
            n = c.execute("DELETE FROM docs WHERE id=?", (doc_id,)).rowcount
            if n:
                self._bump(c)
            return bool(n)

    # --- reads ---
    def list_documents(self) -> list[dict]:
        with self._conn() as c:
            return [dict(r) for r in c.execute("SELECT * FROM docs ORDER BY created_at DESC")]

    def stats(self) -> dict:
        with self._conn() as c:
            return {"documents": c.execute("SELECT COUNT(*) FROM docs").fetchone()[0],
                    "chunks": c.execute("SELECT COUNT(*) FROM chunks").fetchone()[0],
                    "embed_model": self._meta(c, "embed_model") or self.embedder.name}

    def _vectors(self, c) -> tuple[np.ndarray, np.ndarray]:
        version = self._meta(c, "version") or "0"
        if self._matrix is None or self._matrix[0] != version:
            rows = c.execute("SELECT id, emb FROM chunks").fetchall()
            ids = np.array([r["id"] for r in rows], dtype=np.int64)
            mat = (np.vstack([np.frombuffer(r["emb"], dtype=np.float32) for r in rows])
                   if rows else np.zeros((0, 1), dtype=np.float32))
            self._matrix = (version, ids, mat)
        return self._matrix[1], self._matrix[2]

    @staticmethod
    def _fts_query(q: str) -> str | None:
        words = [w for w in re.findall(r"\w+", q.lower()) if len(w) > 1]
        return " OR ".join(f'"{w}"' for w in words[:32]) or None

    def search(self, query: str, k: int = 5) -> list[Hit]:
        query = query.strip()
        if not query:
            return []
        k = max(1, min(int(k), 20))
        with self._lock, self._conn() as c:
            self._check_model(c)
            ranks: dict[int, float] = {}
            if fq := self._fts_query(query):
                for rank, r in enumerate(c.execute(
                        "SELECT rowid FROM chunks_fts WHERE chunks_fts MATCH ? ORDER BY bm25(chunks_fts) LIMIT ?",
                        (fq, CANDIDATES))):
                    ranks[r[0]] = ranks.get(r[0], 0) + 1 / (RRF_K + rank + 1)
            ids, mat = self._vectors(c)
            if len(ids):
                sims = mat @ self.embedder.embed_query(query)
                for rank, i in enumerate(np.argsort(-sims)[:CANDIDATES]):
                    cid = int(ids[i])
                    ranks[cid] = ranks.get(cid, 0) + 1 / (RRF_K + rank + 1)
            top = sorted(ranks.items(), key=lambda kv: -kv[1])[:k]
            if not top:
                return []
            q = f"SELECT c.id, c.doc_id, c.page, c.text, d.name FROM chunks c JOIN docs d ON d.id=c.doc_id WHERE c.id IN ({','.join('?' * len(top))})"
            rows = {r["id"]: r for r in c.execute(q, [cid for cid, _ in top])}
            return [Hit(rows[cid]["doc_id"], rows[cid]["name"], rows[cid]["page"], rows[cid]["text"], score)
                    for cid, score in top if cid in rows]


def default_db_path() -> Path:
    root = Path(__file__).resolve().parents[4]  # repo root
    return Path(os.environ.get("HARNESS_KB_PATH", root / "data" / "knowledge" / "kb.sqlite"))

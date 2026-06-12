"""Hybrid RAG: BM25 + Vector (FAISS) + Cross-Encoder Reranking."""

from pathlib import Path
import json
import os
import re
import threading

from config import (
    BM25_WEIGHT,
    CHUNKS_PATH,
    EMBED_BATCH_SIZE,
    EMBED_MODEL_NAME,
    FAISS_INDEX_PATH,
    HF_CACHE_DIR,
    HF_OFFLINE,
    RERANKER_MODEL_NAME,
    RERANKER_SCORE_THRESHOLD,
    RETRIEVAL_TOP_K,
    RERANK_TOP_K,
    RRF_K,
    USE_RERANKER,
    VECTOR_DB_DIR,
    VECTOR_SCORE_THRESHOLD,
    VECTOR_WEIGHT,
)

# --- Offline / cache env vars (must be set before any HF import) ---
if HF_OFFLINE:
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
    if HF_CACHE_DIR:
        os.environ.setdefault("HF_HOME", HF_CACHE_DIR)
        os.environ.setdefault("SENTENCE_TRANSFORMERS_HOME", HF_CACHE_DIR)

import faiss
import numpy as np
from langchain_text_splitters import RecursiveCharacterTextSplitter
from rank_bm25 import BM25Okapi
from sentence_transformers import CrossEncoder, SentenceTransformer

# ---------------------------------------------------------------------------
# Models — loaded once at import time, cached to disk just like the embedder
# ---------------------------------------------------------------------------
_embedder = SentenceTransformer(
    EMBED_MODEL_NAME,
    cache_folder=HF_CACHE_DIR or None,
    local_files_only=HF_OFFLINE,
)

if not USE_RERANKER:
    _reranker: CrossEncoder | None = None
    print("[rag] Reranker disabled (USE_RERANKER=False) — using RRF order.")
else:
    try:
        _reranker = CrossEncoder(
            RERANKER_MODEL_NAME,
            max_length=512,
            cache_folder=HF_CACHE_DIR or None,
            local_files_only=HF_OFFLINE,
        )
        print(f"[rag] Reranker loaded: {RERANKER_MODEL_NAME}")
    except Exception as exc:
        _reranker = None
        print(
            f"[rag] WARNING: Could not load reranker ({RERANKER_MODEL_NAME}): {exc}\n"
            f"[rag]          Falling back to RRF-only (no reranking).\n"
            f"[rag]          Run `python cache_model.py` with internet to cache it."
        )

# ---------------------------------------------------------------------------
# Thread-safe store
# ---------------------------------------------------------------------------
_lock = threading.Lock()
_chunks: list[str] = []
_index = None               # FAISS index
_bm25: BM25Okapi | None = None  # BM25 index


# ---------------------------------------------------------------------------
# Simple Vietnamese tokenizer for BM25
# ---------------------------------------------------------------------------
def _tokenize(text: str) -> list[str]:
    """Lowercase + split on non-alphanumeric (good enough for BM25)."""
    return re.findall(r"\w+", text.lower())


# ---------------------------------------------------------------------------
# File / document processing
# ---------------------------------------------------------------------------
def extract_text_from_file(file_path: str) -> str:
    path = Path(file_path)
    if not path.exists() or not path.is_file():
        return ""

    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return path.read_text(encoding="utf-8", errors="ignore")


def process_text_file(file_path: str, chunk_size: int, chunk_overlap: int) -> int:
    text = extract_text_from_file(file_path)
    return process_document(text, chunk_size, chunk_overlap)


def process_document(text: str, chunk_size: int, chunk_overlap: int) -> int:
    """Split text → embed → build FAISS + BM25 indices."""
    global _chunks, _index, _bm25
    if not text or not text.strip():
        with _lock:
            _chunks = []
            _index = None
            _bm25 = None
        return 0

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
    )
    chunks = splitter.split_text(text)
    if not chunks:
        with _lock:
            _chunks = []
            _index = None
            _bm25 = None
        return 0

    # --- Vector index (FAISS, cosine via inner-product on normalized vecs) ---
    embeddings = _embedder.encode(
        chunks,
        batch_size=EMBED_BATCH_SIZE,
        show_progress_bar=False,
        normalize_embeddings=True,
    )
    embeddings = np.array(embeddings, dtype="float32")
    dim = embeddings.shape[1]
    index = faiss.IndexFlatIP(dim)
    index.add(embeddings)

    # --- BM25 index ---
    tokenized_chunks = [_tokenize(c) for c in chunks]
    bm25 = BM25Okapi(tokenized_chunks)

    with _lock:
        _chunks = chunks
        _index = index
        _bm25 = bm25

    # Persist to disk so a restart can reload without re-embedding.
    save_store()

    return len(chunks)


# ---------------------------------------------------------------------------
# Persistence — save / load the vector store so we don't re-embed on restart
# ---------------------------------------------------------------------------
def save_store() -> None:
    """Write the FAISS index + chunks to disk (BM25 is rebuilt on load)."""
    with _lock:
        index = _index
        chunks = list(_chunks)

    if index is None or not chunks:
        return

    Path(VECTOR_DB_DIR).mkdir(parents=True, exist_ok=True)
    faiss.write_index(index, FAISS_INDEX_PATH)
    Path(CHUNKS_PATH).write_text(
        json.dumps(chunks, ensure_ascii=False), encoding="utf-8"
    )
    print(f"[rag] Saved vector store: {len(chunks)} chunks -> {VECTOR_DB_DIR}/", flush=True)


def load_store() -> int:
    """Load a previously saved store from disk. Returns number of chunks (0 if none)."""
    global _chunks, _index, _bm25

    index_path = Path(FAISS_INDEX_PATH)
    chunks_path = Path(CHUNKS_PATH)
    if not index_path.exists() or not chunks_path.exists():
        return 0

    try:
        index = faiss.read_index(str(index_path))
        chunks = json.loads(chunks_path.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"[rag] WARNING: Could not load saved vector store: {exc}")
        return 0

    if not chunks:
        return 0

    # BM25 is cheap to rebuild from the chunks (no embedding needed).
    bm25 = BM25Okapi([_tokenize(c) for c in chunks])

    with _lock:
        _chunks = chunks
        _index = index
        _bm25 = bm25

    print(f"[rag] Loaded vector store: {len(chunks)} chunks from {VECTOR_DB_DIR}/")
    return len(chunks)


def has_store() -> bool:
    """True if a vector store is currently loaded in memory."""
    with _lock:
        return _index is not None and bool(_chunks) and _bm25 is not None


# ---------------------------------------------------------------------------
# Reciprocal Rank Fusion (RRF)
# ---------------------------------------------------------------------------
def _rrf_merge(
    bm25_ids: list[int],
    vector_ids: list[int],
    bm25_weight: float = BM25_WEIGHT,
    vector_weight: float = VECTOR_WEIGHT,
    k: int = RRF_K,
) -> list[int]:
    """Merge two ranked lists using Reciprocal Rank Fusion.

    score(doc) = Σ  weight / (k + rank_in_list)
    """
    scores: dict[int, float] = {}
    for rank, doc_id in enumerate(bm25_ids):
        scores[doc_id] = scores.get(doc_id, 0.0) + bm25_weight / (k + rank + 1)
    for rank, doc_id in enumerate(vector_ids):
        scores[doc_id] = scores.get(doc_id, 0.0) + vector_weight / (k + rank + 1)
    # Sort by descending score
    return sorted(scores, key=lambda d: scores[d], reverse=True)


# ---------------------------------------------------------------------------
# Hybrid retrieval + reranking
# ---------------------------------------------------------------------------
def retrieve(query: str, top_k: int) -> list[str]:
    """Hybrid retrieve: BM25 + Vector → RRF merge → Cross-Encoder rerank."""
    if not query or top_k <= 0:
        return []

    with _lock:
        if _index is None or not _chunks or _bm25 is None:
            return []
        index = _index
        chunks = _chunks
        bm25 = _bm25

    fetch_k = max(RETRIEVAL_TOP_K, top_k * 3)
    fetch_k = min(fetch_k, len(chunks))

    # --- Stage 1a: Vector search (FAISS) ---
    q_emb = _embedder.encode([query], normalize_embeddings=True)
    q_emb = np.array(q_emb, dtype="float32")
    faiss_scores, faiss_ids = index.search(q_emb, fetch_k)
    if VECTOR_SCORE_THRESHOLD is not None:
        vector_ids = [
            int(i) for i, s in zip(faiss_ids[0], faiss_scores[0])
            if 0 <= i < len(chunks) and s >= VECTOR_SCORE_THRESHOLD
        ]
    else:
        vector_ids = [int(i) for i in faiss_ids[0] if 0 <= i < len(chunks)]

    # --- Stage 1b: BM25 search ---
    tokenized_query = _tokenize(query)
    bm25_scores = bm25.get_scores(tokenized_query)
    bm25_ranked = np.argsort(bm25_scores)[::-1][:fetch_k].tolist()
    bm25_ids = [int(i) for i in bm25_ranked if 0 <= i < len(chunks)]

    # --- Stage 2: Merge with RRF ---
    merged_ids = _rrf_merge(bm25_ids, vector_ids)

    # --- Stage 3: Cross-Encoder reranking (if available) ---
    if _reranker is not None:
        rerank_k = min(len(merged_ids), max(RERANK_TOP_K * 3, fetch_k))
        candidate_ids = merged_ids[:rerank_k]

        if not candidate_ids:
            return []

        pairs = [(query, chunks[cid]) for cid in candidate_ids]
        rerank_scores = _reranker.predict(pairs)

        # Sort candidates by reranker score descending
        scored = sorted(
            zip(candidate_ids, rerank_scores), key=lambda x: x[1], reverse=True
        )

        if RERANKER_SCORE_THRESHOLD is not None:
            scored = [(cid, s) for cid, s in scored if s >= RERANKER_SCORE_THRESHOLD]
            print(f"[rag] Reranker threshold {RERANKER_SCORE_THRESHOLD}: {len(scored)} chunks kept")

        final_k = min(top_k, len(scored))
        return [chunks[cid] for cid, _ in scored[:final_k]]
    else:
        # Fallback: no reranker, just return top-k from RRF order
        final_k = min(top_k, len(merged_ids))
        return [chunks[cid] for cid in merged_ids[:final_k]]


# ---------------------------------------------------------------------------
# Reset
# ---------------------------------------------------------------------------
def reset_store() -> None:
    global _chunks, _index, _bm25
    with _lock:
        _chunks = []
        _index = None
        _bm25 = None
    # Drop persisted files too, so a restart starts clean.
    for p in (FAISS_INDEX_PATH, CHUNKS_PATH):
        Path(p).unlink(missing_ok=True)

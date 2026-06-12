# Update STUDENT_ID and STUDENT_SERVER_URL before running.
STUDENT_ID = "B22DCAT084"
STUDENT_SERVER_URL = "http://192.168.50.181:5000"
TEACHER_BASE_URL = "http://192.168.50.218:8000/api/v1"
LLM_PROXY_URL = "http://192.168.50.218:8000/api/v1/proxy"
LLM_MODEL = "gpt-4o-mini"
PORT = 5000

CHUNK_SIZE = 500
CHUNK_OVERLAP = 50
TOP_K = 5

EMBED_BATCH_SIZE = 64
DEFAULT_TEXT_PATH = "luat.txt"

# --- Vector DB persistence ---
# After Teacher Server uploads the document, we chunk + embed once and save the
# vector store here. On restart we reload from these files (no re-embedding), so
# we can re-submit /evaluate with document_received=True without re-uploading.
VECTOR_DB_DIR = "vector_db"
FAISS_INDEX_PATH = "vector_db/index.faiss"
CHUNKS_PATH = "vector_db/chunks.json"

# Set to True when running without internet.
HF_OFFLINE = True
# Optional: point to a shared cache directory (leave empty for defaults).
HF_CACHE_DIR = ""

# --- Hybrid Retrieval Settings ---
# Embedding model (bi-encoder for fast vector search)
EMBED_MODEL_NAME = "keepitreal/vietnamese-sbert"
# Cross-encoder reranker model (cached the same way as embedding model)
RERANKER_MODEL_NAME = "namdp-ptit/ViRanker"
# Set to False to skip reranking entirely and use RRF order directly (faster)
USE_RERANKER = True
# Number of candidates to fetch before reranking (from each retriever)
RETRIEVAL_TOP_K = 20
# Final number of chunks after reranking to send to the LLM
RERANK_TOP_K = 5
# Minimum score to keep a chunk. Set to None to disable filtering.
# With reranker (CrossEncoder): scores are roughly -10 to +10; 0.0 is a safe default.
# Without reranker (vector only): cosine similarity in [0, 1]; 0.3 is a safe default.
RERANKER_SCORE_THRESHOLD: float | None = 0.0
VECTOR_SCORE_THRESHOLD: float | None = 0.3
# Weights for Reciprocal Rank Fusion (RRF) — BM25 vs Vector
BM25_WEIGHT = 1.0
VECTOR_WEIGHT = 1.0
# RRF constant (standard default = 60)
RRF_K = 60

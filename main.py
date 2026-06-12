import uuid
from datetime import datetime
from pathlib import Path

import uvicorn
from fastapi import FastAPI

from config import CHUNK_OVERLAP, CHUNK_SIZE, DEFAULT_TEXT_PATH, PORT, RERANK_TOP_K
from llm import answer_mcq
from models import AskRequest, AskResponse, UploadTextRequest, UploadRequest, UploadResponse
from rag import has_store, load_store, process_document, process_text_file, retrieve, reset_store

app = FastAPI(title="Student RAG Server")

# Each server start gets its own log file under logs/
_LOG_DIR = Path("logs")
_LOG_DIR.mkdir(exist_ok=True)
_log_file = _LOG_DIR / f"run_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"
_question_counter = 0


def _log(msg: str) -> None:
    print(msg)
    with _log_file.open("a", encoding="utf-8") as f:
        f.write(msg + "\n")


@app.on_event("startup")
async def _load_persisted_store() -> None:
    """Reload a saved vector store (if any) so we can serve /ask without re-upload."""
    _log(f"[main] Log file: {_log_file.resolve()}")
    n = load_store()
    if n:
        _log(f"[main] Reloaded persisted vector store with {n} chunks.")
    else:
        _log("[main] No persisted vector store found — waiting for /upload.")


@app.post("/upload", response_model=UploadResponse)
async def upload(req: UploadRequest) -> UploadResponse:
    global _question_counter
    _question_counter = 0
    _log(f"\n{'='*60}")
    _log(f"[upload] Received document  doc_id={req.doc_id}  length={len(req.text)} chars")
    _log(f"         preview: {req.text[:300]}...")
    _log(f"{'='*60}")
    n_chunks = process_document(req.text, CHUNK_SIZE, CHUNK_OVERLAP)
    doc_id = req.doc_id or f"doc_{uuid.uuid4().hex[:8]}"
    _log(f"[upload] Chunked into {n_chunks} chunks  doc_id={doc_id}")
    return UploadResponse(status="success", doc_id=doc_id, chunks=n_chunks)


@app.post("/upload_text", response_model=UploadResponse)
async def upload_text(req: UploadTextRequest) -> UploadResponse:
    path = req.path or DEFAULT_TEXT_PATH
    n_chunks = process_text_file(path, CHUNK_SIZE, CHUNK_OVERLAP)
    doc_id = req.doc_id or Path(path).stem or "uploaded_text"
    status = "success" if n_chunks > 0 else "error"
    return UploadResponse(status=status, doc_id=doc_id, chunks=n_chunks)


@app.post("/ask", response_model=AskResponse)
async def ask(req: AskRequest) -> AskResponse:
    global _question_counter
    _question_counter += 1
    question = req.question.strip()
    _log(f"\n{'─'*60}")
    _log(f"[ask] Q{_question_counter}: {req.question}")
    if not question:
        _log(f"[ask] Q{_question_counter} -> A (empty question fallback)")
        return AskResponse(answer="A", sources=[])
    sources = retrieve(question, RERANK_TOP_K)
    answer = answer_mcq(question, sources)
    _log(f"[ask] Q{_question_counter} -> {answer}")
    for i, s in enumerate(sources):
        _log(f"      source {i+1}: {s[:120]}...")
    _log(f"{'─'*60}")
    return AskResponse(answer=answer, sources=sources)


@app.post("/reset")
async def reset() -> dict:
    reset_store()
    return {"status": "reset"}


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "store_loaded": has_store()}


if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=PORT, reload=False)

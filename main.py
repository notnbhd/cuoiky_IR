import uuid
from pathlib import Path

import uvicorn
from fastapi import FastAPI

from config import CHUNK_OVERLAP, CHUNK_SIZE, DEFAULT_TEXT_PATH, PORT, RERANK_TOP_K
from llm import answer_mcq
from models import AskRequest, AskResponse, UploadTextRequest, UploadRequest, UploadResponse
from rag import has_store, load_store, process_document, process_text_file, retrieve, reset_store

app = FastAPI(title="Student RAG Server")


@app.on_event("startup")
async def _load_persisted_store() -> None:
    """Reload a saved vector store (if any) so we can serve /ask without re-upload."""
    n = load_store()
    if n:
        print(f"[main] Reloaded persisted vector store with {n} chunks.")
    else:
        print("[main] No persisted vector store found — waiting for /upload.")


@app.post("/upload", response_model=UploadResponse)
async def upload(req: UploadRequest) -> UploadResponse:
    n_chunks = process_document(req.text, CHUNK_SIZE, CHUNK_OVERLAP)
    # Hôm thi Teacher không gửi doc_id -> tự sinh một id duy nhất.
    doc_id = req.doc_id or f"doc_{uuid.uuid4().hex[:8]}"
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
    question = req.question.strip()
    if not question:
        return AskResponse(answer="A", sources=[])
    sources = retrieve(question, RERANK_TOP_K)
    answer = answer_mcq(question, sources)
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

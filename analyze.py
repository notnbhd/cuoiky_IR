"""Analyze: Download the document and all questions from the Teacher Server.

This script acts as a local simulator of the competition flow:
  1. Calls POST /competition/register (to make sure we are registered)
  2. Calls POST /competition/reset   (to clear any previous state)
  3. Starts the Student Server in-process
  4. Calls POST /competition/evaluate (triggers Teacher → Student callbacks)
  5. Intercepts /upload and /ask to capture the document + questions locally
  6. Saves everything to  analyze_output.json

Usage:
    python analyze.py
"""

import json
import sys
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

import requests
import uvicorn
from fastapi import FastAPI

from config import (
    CHUNK_OVERLAP,
    CHUNK_SIZE,
    LLM_PROXY_URL,
    PORT,
    RERANK_TOP_K,
    STUDENT_ID,
    STUDENT_SERVER_URL,
    TEACHER_BASE_URL,
)
from llm import answer_mcq
from models import AskRequest, AskResponse, UploadRequest, UploadResponse
from rag import process_document, retrieve

# ---------------------------------------------------------------------------
# Storage for captured data
# ---------------------------------------------------------------------------
_captured: dict = {
    "timestamp": "",
    "student_id": STUDENT_ID,
    "document": {"doc_id": None, "text": "", "chunks": 0},
    "questions": [],
    "evaluation_result": None,
}

# ---------------------------------------------------------------------------
# Build a special FastAPI app that captures everything
# ---------------------------------------------------------------------------
app = FastAPI(title="Analyze Server")


@app.post("/upload", response_model=UploadResponse)
async def upload(req: UploadRequest) -> UploadResponse:
    print(f"\n{'='*60}")
    print("📄 RECEIVED DOCUMENT FROM TEACHER")
    print(f"   doc_id : {req.doc_id}")
    print(f"   length : {len(req.text)} characters")
    print(f"{'='*60}")

    # Save captured document
    _captured["document"]["doc_id"] = req.doc_id
    _captured["document"]["text"] = req.text

    # Actually process it (so /ask works correctly)
    n_chunks = process_document(req.text, CHUNK_SIZE, CHUNK_OVERLAP)
    _captured["document"]["chunks"] = n_chunks

    print(f"   chunks : {n_chunks}")
    print(f"   preview: {req.text[:200]}...")
    return UploadResponse(
        status="success",
        doc_id=req.doc_id or f"doc_{uuid.uuid4().hex[:8]}",
        chunks=n_chunks,
    )


@app.post("/ask", response_model=AskResponse)
async def ask(req: AskRequest) -> AskResponse:
    q_num = len(_captured["questions"]) + 1
    print(f"\n{'─'*60}")
    print(f"❓ QUESTION {q_num}")
    print(f"   {req.question}")
    print(f"{'─'*60}")

    # Retrieve + answer
    question = req.question.strip()
    sources = retrieve(question, RERANK_TOP_K) if question else []
    answer = answer_mcq(question, sources) if question else "A"

    # Capture
    q_entry = {
        "number": q_num,
        "question": req.question,
        "answer": answer,
        "sources": sources,
    }
    _captured["questions"].append(q_entry)

    print(f"   ✅ Answer: {answer}")
    for i, s in enumerate(sources):
        print(f"   📎 Source {i+1}: {s[:100]}...")

    return AskResponse(answer=answer, sources=sources)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _register() -> bool:
    """Register this server with the Teacher Server."""
    try:
        resp = requests.post(
            f"{TEACHER_BASE_URL}/competition/register",
            headers={"X-Student-ID": STUDENT_ID},
            json={"server_url": STUDENT_SERVER_URL},
            timeout=30,
        )
        resp.raise_for_status()
        print(f"✅ Registered: {resp.json()}")
        return True
    except Exception as e:
        print(f"⚠️  Registration failed: {e}")
        return False


def _reset() -> bool:
    """Reset competition state on Teacher Server."""
    try:
        resp = requests.post(
            f"{TEACHER_BASE_URL}/competition/reset",
            headers={"X-Student-ID": STUDENT_ID},
            timeout=30,
        )
        resp.raise_for_status()
        print(f"🔄 Reset: {resp.json()}")
        return True
    except Exception as e:
        print(f"⚠️  Reset failed: {e}")
        return False


def _evaluate() -> dict | None:
    """Trigger evaluation — Teacher will call back /upload + /ask×10."""
    try:
        resp = requests.post(
            f"{TEACHER_BASE_URL}/competition/evaluate",
            headers={"X-Student-ID": STUDENT_ID},
            json={"document_received": False},
            timeout=800,
        )
        resp.raise_for_status()
        return resp.json()
    except Exception as e:
        print(f"⚠️  Evaluate failed: {e}")
        return None


def _save_output(output_path: str = "analyze_output.json") -> None:
    """Save captured data to a JSON file."""
    _captured["timestamp"] = datetime.now().isoformat()
    path = Path(output_path)
    path.write_text(json.dumps(_captured, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n💾 Saved analysis to {path.resolve()}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main() -> None:
    print("=" * 60)
    print("  ANALYZE — Download document & questions from Teacher")
    print("=" * 60)

    # Step 1: Start the capture server in background
    print("\n🚀 Starting capture server on 0.0.0.0:{} ...".format(PORT))
    server_config = uvicorn.Config(
        app, host="0.0.0.0", port=PORT, log_level="warning"
    )
    server = uvicorn.Server(server_config)
    server_thread = threading.Thread(target=server.run, daemon=True)
    server_thread.start()
    time.sleep(2)  # Wait for server to be ready

    # Step 2: Register
    print("\n📝 Registering with Teacher Server...")
    _register()

    # Step 3: Reset previous state
    print("\n🔄 Resetting competition state...")
    _reset()

    # Step 4: Trigger evaluation (Teacher will POST to us)
    print("\n🎯 Triggering evaluation (Teacher will send document + questions)...")
    result = _evaluate()

    if result:
        _captured["evaluation_result"] = result
        print(f"\n{'='*60}")
        print("📊 EVALUATION RESULT")
        print(json.dumps(result, ensure_ascii=False, indent=2))
        print(f"{'='*60}")

    # Step 5: Save everything
    _save_output()

    # Summary
    print(f"\n{'='*60}")
    print("📋 SUMMARY")
    print(f"   Document length : {len(_captured['document']['text'])} chars")
    print(f"   Chunks          : {_captured['document']['chunks']}")
    print(f"   Questions       : {len(_captured['questions'])}")
    if result and "final_score" in result:
        print(f"   Score           : {result['final_score']}")
    print(f"{'='*60}")

    # Shutdown
    server.should_exit = True
    print("\nDone. Server shutting down.")


if __name__ == "__main__":
    main()

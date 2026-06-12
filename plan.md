# Plan: Offline RAG Student Server — FastAPI

## Overview

Build a **Student Server** using FastAPI that participates in a cuối kỳ RAG Competition.

- Teacher Server base URL: `http://192.168.50.218:8000/api/v1`
- LLM Proxy URL: `http://192.168.50.218:8000/api/v1/proxy` (OpenAI-compatible)
- LLM model to use: `gpt-4o-mini`
- Student MSSV (used as API key + Student-ID header): `<MSSV>`
- Student Server must be reachable by Teacher Server on LAN (no internet required)

---

## Competition Flow

1. Student calls `POST /competition/register` on Teacher Server → registers Student Server URL
2. Student calls `POST /competition/evaluate` on Teacher Server → triggers the exam
3. Teacher Server **calls back** to Student Server:
   - `POST /upload` — sends the RAG document (wait up to 120s)
   - `POST /ask` × 10 — sends 10 multiple-choice questions (wait up to 60s each)
4. Student Server responds with chunked/embedded document and answers A/B/C/D
5. Teacher Server scores automatically and returns results

---

## Tech Stack

- **Framework**: FastAPI + Uvicorn
- **Embedding**: `sentence-transformers` — model `keepitreal/vietnamese-sbert` (run locally)
- **Vector Store**: FAISS (in-memory, no DB server needed)
- **LLM**: OpenAI-compatible client → Teacher Proxy at `http://192.168.50.218:8000/api/v1/proxy`
- **Text Splitting**: LangChain `RecursiveCharacterTextSplitter`

---

## Project Structure

```
├── main.py           # FastAPI app, all endpoints
├── rag.py            # Chunking, embedding, FAISS vector store, retrieval
├── llm.py            # OpenAI client wrapper pointing to proxy
├── models.py         # Pydantic request/response schemas
├── config.py         # Configuration constants (MSSV, URLs, ports, etc.)
└── requirements.txt
```

---

## Step-by-step Implementation

### Step 1 — `config.py`

```python
STUDENT_ID = "B22DCAT084"           # Replace with actual MSSV (uppercase)
STUDENT_SERVER_URL = "http://172.16.29.66:5000"  # Replace with actual LAN IP
TEACHER_BASE_URL = "http://192.168.50.218:8000/api/v1"
LLM_PROXY_URL = "http://192.168.50.218:8000/api/v1/proxy"
LLM_MODEL = "gpt-4o-mini"
PORT = 5000

CHUNK_SIZE = 500
CHUNK_OVERLAP = 50
TOP_K = 5
```

---

### Step 2 — `models.py`

Define all Pydantic schemas matching the agreed API contract:

```python
from pydantic import BaseModel
from typing import Optional, List

class UploadRequest(BaseModel):
    doc_id: Optional[str] = None
    text: str

class UploadResponse(BaseModel):
    status: str
    doc_id: Optional[str] = None
    chunks: int

class AskRequest(BaseModel):
    question: str

class AskResponse(BaseModel):
    answer: str          # MUST be exactly one char: A / B / C / D
    sources: List[str] = []
```

---

### Step 3 — `rag.py`

Implement the vector store logic:

```python
from langchain.text_splitter import RecursiveCharacterTextSplitter
from sentence_transformers import SentenceTransformer
import faiss, numpy as np

EMBED_MODEL = SentenceTransformer("keepitreal/vietnamese-sbert")
# Store chunks + FAISS index in module-level variables (reset on each /upload)
chunks = []
index = None

def process_document(text: str, chunk_size: int, chunk_overlap: int) -> int:
    """Split text, embed, build FAISS index. Returns number of chunks."""
    global chunks, index
    splitter = RecursiveCharacterTextSplitter(chunk_size=chunk_size, chunk_overlap=chunk_overlap)
    chunks = splitter.split_text(text)
    embeddings = EMBED_MODEL.encode(chunks, normalize_embeddings=True)
    dim = embeddings.shape[1]
    index = faiss.IndexFlatIP(dim)   # inner product = cosine on normalized vecs
    index.add(np.array(embeddings, dtype="float32"))
    return len(chunks)

def retrieve(query: str, top_k: int) -> list[str]:
    """Return top_k chunk strings most relevant to query."""
    global chunks, index
    if index is None or len(chunks) == 0:
        return []
    q_emb = EMBED_MODEL.encode([query], normalize_embeddings=True)
    _, ids = index.search(np.array(q_emb, dtype="float32"), top_k)
    return [chunks[i] for i in ids[0] if i < len(chunks)]
```

---

### Step 4 — `llm.py`

```python
from openai import OpenAI
from config import LLM_PROXY_URL, LLM_MODEL, STUDENT_ID

client = OpenAI(base_url=LLM_PROXY_URL, api_key=STUDENT_ID)

SYSTEM_PROMPT = """You are a multiple-choice answering assistant.
Given context and a question with options A/B/C/D, respond with ONLY a single uppercase letter: A, B, C, or D.
Do NOT include any explanation, punctuation, or extra text."""

def answer_mcq(question: str, context_chunks: list[str]) -> str:
    context = "\n\n".join(context_chunks)
    user_msg = f"Context:\n{context}\n\nQuestion:\n{question}"
    res = client.chat.completions.create(
        model=LLM_MODEL,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_msg},
        ],
        max_tokens=5,
        temperature=0,
    )
    raw = res.choices[0].message.content.strip().upper()
    # Safety: extract first valid letter
    for ch in raw:
        if ch in "ABCD":
            return ch
    return "A"   # fallback
```

---

### Step 5 — `main.py`

```python
import uvicorn
from fastapi import FastAPI
from models import UploadRequest, UploadResponse, AskRequest, AskResponse
from rag import process_document, retrieve
from llm import answer_mcq
from config import PORT, CHUNK_SIZE, CHUNK_OVERLAP, TOP_K

app = FastAPI(title="Student RAG Server")

@app.post("/upload", response_model=UploadResponse)
async def upload(req: UploadRequest):
    n_chunks = process_document(req.text, CHUNK_SIZE, CHUNK_OVERLAP)
    doc_id = req.doc_id or "uploaded_doc"
    return UploadResponse(status="success", doc_id=doc_id, chunks=n_chunks)

@app.post("/ask", response_model=AskResponse)
async def ask(req: AskRequest):
    sources = retrieve(req.question, TOP_K)
    answer = answer_mcq(req.question, sources)
    return AskResponse(answer=answer, sources=sources)

@app.get("/health")
async def health():
    return {"status": "ok"}

if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=PORT, reload=False)
```

---

### Step 6 — `requirements.txt`

```
fastapi
uvicorn[standard]
openai
sentence-transformers
faiss-cpu
langchain
langchain-text-splitters
numpy
```

---

## Registration Script (run once before exam)

Create `register.py` to register with Teacher Server:

```python
import requests
from config import STUDENT_ID, STUDENT_SERVER_URL, TEACHER_BASE_URL

resp = requests.post(
    f"{TEACHER_BASE_URL}/competition/register",
    headers={"X-Student-ID": STUDENT_ID},
    json={"server_url": STUDENT_SERVER_URL},
)
print(resp.json())
```

---

## Evaluate Script (triggers the exam)

Create `evaluate.py`:

```python
import requests
from config import STUDENT_ID, TEACHER_BASE_URL

resp = requests.post(
    f"{TEACHER_BASE_URL}/competition/evaluate",
    headers={"X-Student-ID": STUDENT_ID},
    timeout=800,   # evaluate waits for all 10 questions to finish
)
print(resp.json())
```

---

## Check Score Script

Create `result.py`:

```python
import requests
from config import STUDENT_ID, TEACHER_BASE_URL

resp = requests.get(
    f"{TEACHER_BASE_URL}/competition/result",
    headers={"X-Student-ID": STUDENT_ID},
)
print(resp.json())
```

---

## Execution Order

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Edit config.py — set STUDENT_ID and STUDENT_SERVER_URL (your LAN IP)

# 3. Start server (keep running during exam)
python main.py

# 4. In another terminal — register
python register.py

# 5. Trigger evaluation
python evaluate.py

# 6. (Optional) Check score anytime
python result.py
```

---

## Critical Rules & Notes

- `/ask` response `answer` field **MUST be exactly 1 character**: `A`, `B`, `C`, or `D` — no exceptions
- `/upload` timeout: Teacher Server waits **120 seconds** — embedding must complete within this window
- `/ask` timeout: Teacher Server waits **60 seconds per question** — LLM call must return quickly
- Server must listen on `0.0.0.0` (not `127.0.0.1`) to be reachable from Teacher Server on LAN
- LLM proxy uses MSSV as API key — keep consistent with `X-Student-ID` header
- Use `temperature=0` and `max_tokens=5` on LLM calls for deterministic single-letter output
- If server crashes mid-exam, call `POST /competition/reset` on Teacher Server before retrying

---

## Optional Improvements (if time allows)

- Increase `CHUNK_SIZE`/`TOP_K` and test retrieval quality before the exam
- Add a `POST /reset` endpoint on the Student Server to clear FAISS index without restart
- Log each `/ask` question + retrieved chunks + answer to a local file for post-exam review
- Try larger `TOP_K` (e.g. 7–10) and test retrieval quality before the exam — more context generally helps the LLM pick the right answer

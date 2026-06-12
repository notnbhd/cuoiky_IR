# TEST DAY RUNBOOK — 13/06 (Windows device)

Exam architecture: the **Teacher Server calls back into our machine** — it POSTs to our
`/upload` (the document) and `/ask` (10 questions). So our server must be reachable on the
LAN and the firewall must allow inbound on port 5000.

`/evaluate` takes a `document_received` flag so we don't re-embed on every re-submission.
We embed once, persist the vector DB to `vector_db/`, and reuse it.

---

## ⚠️ TWO WINDOWS LANDMINES — handle during setup, not on exam morning

### 1. Firewall (silent killer)
The teacher connects TO us. Windows Defender blocks inbound by default. In an **admin PowerShell**:
```powershell
New-NetFirewallRule -DisplayName "RAG exam 5000" -Direction Inbound -LocalPort 5000 -Protocol TCP -Action Allow
```
When `main.py` first runs, also allow Python in the firewall pop-up (tick **Private networks**).
Verify from another LAN machine: `curl http://<our-ip>:5000/health`

### 2. Python version / wheels
`.python-version` pins 3.12. On Windows `torch`/`faiss-cpu` may have no wheels for newer versions.
**Use Python 3.11 or 3.12 on Windows.** A failed `pip install` while online = find out now, not tomorrow.

---

## SETUP — night before, WHILE ONLINE

```powershell
git clone <repo>
cd cuoiky_IR

# venv with a well-supported Python
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -r requirements.txt

# Download ~3.3 GB of models WHILE ONLINE (fails silently offline if skipped)
.venv\Scripts\python.exe cache_model.py
#   -> C:\Users\<you>\.cache\huggingface\hub\

# Find this machine's LAN IPv4
ipconfig
```

Edit **config.py**:
- `STUDENT_SERVER_URL = "http://<ipconfig-IPv4>:5000"`  ← THIS machine's IP
- `STUDENT_ID`, `TEACHER_BASE_URL`, `LLM_PROXY_URL` for today
- `HF_OFFLINE = True`  ← keep this

### Offline dry-run (disconnect wifi, prove it works)
```powershell
.venv\Scripts\python.exe main.py            # must reach "Application startup complete"
curl http://localhost:5000/health           # {"status":"ok","store_loaded":false}
```
If `main.py` errors about downloading a model → cache step didn't take; redo `cache_model.py` online.

---

## EXAM DAY — STEP BY STEP

### Step 1 — Start the server (keep this terminal open the WHOLE exam)
```powershell
.venv\Scripts\python.exe main.py
```
Expected output:
```
[main] Log file: logs\run_YYYYMMDD_HHMMSS.log
[main] No persisted vector store found — waiting for /upload.
INFO:     Application startup complete.
```

### Step 2 — Register
```powershell
.venv\Scripts\python.exe register.py
```

### Step 3 — First submission (SLOW — document gets embedded)
```powershell
.venv\Scripts\python.exe evaluate.py         # sends document_received=False
```
- Teacher calls `/upload` → we chunk + embed (SLOW, up to 2 min) → then sends 10 questions.
- ⚠️ The first `/upload` **may time out**. **THAT IS NORMAL** — embedding is still running.
  The vector DB still saves to `vector_db/` when done.
- Watch the server terminal for:
  ```
  [upload] Received document ...
  [upload] Chunked into N chunks
  [ask] Q1: ...  ->  B
  ```

### Step 4 — Verify the store persisted
```powershell
curl http://localhost:5000/health           # store_loaded: true
dir vector_db                               # index.faiss + chunks.json
```

### Step 5 — Check score
```powershell
.venv\Scripts\python.exe result.py
```

### Step 6 — Re-submissions (FAST — no re-embedding)
```powershell
# Reset score first
.venv\Scripts\python.exe register.py

# Re-evaluate, teacher skips /upload, questions only
.venv\Scripts\python.exe evaluate.py --document-received
.venv\Scripts\python.exe result.py
```

---

## STRATEGY — WHAT TO TUNE BETWEEN RE-SUBMISSIONS

### 1. Choose the right system prompt
Open `llm.py` and replace `SYSTEM_PROMPT`. Prompts are in `prompts_vi.md` (Vietnamese) and `prompts.md` (English).

| Situation | Which prompt |
|---|---|
| Don't know the domain yet | **Tổng quát (General)** — short or detailed |
| Domain is clear | Pick the matching domain prompt |
| Questions are hard / tricky | **Tối ưu (Ultra)** version of the domain |
| Context chunks seem weak/off-topic | **Loại trừ (Elimination-first)** |
| Token budget is tight | Short 3-line prompt |

### 2. Toggle the reranker
In `config.py`:
```python
USE_RERANKER = True    # better quality, slower
USE_RERANKER = False   # faster, skips ViRanker entirely, uses RRF order
```
Turn it OFF if embedding+reranking is too slow and the `/upload` keeps timing out.

### 3. Tune chunk size and retrieval
In `config.py`:
```python
CHUNK_SIZE = 500       # smaller = more precise chunks, more of them to embed
CHUNK_SIZE = 800       # larger = fewer chunks, faster embedding, less granular
CHUNK_OVERLAP = 50     # increase if answers are split across chunk boundaries

RETRIEVAL_TOP_K = 20   # candidates before reranking — increase for more recall
RERANK_TOP_K = 5       # final chunks sent to LLM — increase if LLM misses context
```

> ⚠️ After changing CHUNK_SIZE or CHUNK_OVERLAP: must call `/reset` and re-embed from scratch (no `--document-received`).
> After changing RETRIEVAL_TOP_K or RERANK_TOP_K or USE_RERANKER: can reuse existing vector DB.

### 4. Read the logs
Every run saves a log to `logs\run_YYYYMMDD_HHMMSS.log`. Open the latest one to see:
- The full document preview (first 300 chars)
- Every question and the answer returned
- Which source chunks were used for each question

This tells you exactly what the model saw and whether the retrieved context was relevant.

### 5. Use analyze.py to inspect the document
Run `analyze.py` to capture the full document and all questions to `analyze_output.json`:
```powershell
.venv\Scripts\python.exe analyze.py
```
Read `analyze_output.json` to see the raw document text — helps you pick the right domain prompt.

---

## DECISION TREE FOR RE-SUBMISSIONS

```
Got a score back
│
├─ Score is good (≥ 7/10) → try ultra prompt for the domain, re-submit
│
├─ Score is bad (≤ 4/10)
│   ├─ Read logs: was the retrieved context relevant?
│   │   ├─ Context was WRONG/OFF-TOPIC → tune CHUNK_SIZE, reset, re-embed
│   │   └─ Context was CORRECT but wrong answer → switch to ultra prompt
│   └─ Did /upload time out? → set USE_RERANKER=False, re-submit
│
└─ No score / server error
    ├─ Check health: curl http://localhost:5000/health
    ├─ store_loaded: false → vector DB lost, need to re-embed (no --document-received)
    └─ store_loaded: true → safe to re-submit with --document-received
```

---

## IF THE SERVER CRASHES / YOU RESTART

On startup it **AUTO-RELOADS** `vector_db/` → `store_loaded: true`, no upload needed.
Go straight to re-submission:
```powershell
.venv\Scripts\python.exe main.py                              # restart
.venv\Scripts\python.exe register.py                          # re-register
.venv\Scripts\python.exe evaluate.py --document-received      # no re-embed
```

---

## FULL RESET (wipe document, re-embed from scratch)

```powershell
curl -X POST http://localhost:5000/reset    # clears memory AND deletes vector_db/
```
Next evaluate must then be WITHOUT `--document-received`.

---

## QUICK REFERENCE

| Want | Command |
|------|---------|
| Start server | `.venv\Scripts\python.exe main.py` |
| Register / reset score | `.venv\Scripts\python.exe register.py` |
| First evaluate (embed) | `.venv\Scripts\python.exe evaluate.py` |
| Re-evaluate (fast) | `.venv\Scripts\python.exe evaluate.py --document-received` |
| Check score | `.venv\Scripts\python.exe result.py` |
| Capture doc + questions | `.venv\Scripts\python.exe analyze.py` |
| Is the store loaded? | `curl http://localhost:5000/health` |
| Wipe everything | `curl -X POST http://localhost:5000/reset` |
| View latest log | `logs\` folder — sorted by timestamp |

---

## KEY FILES TO EDIT BETWEEN SUBMISSIONS

| File | What to change | Requires re-embed? |
|------|---------------|-------------------|
| `llm.py` | `SYSTEM_PROMPT` — swap prompt from `prompts_vi.md` | No |
| `config.py` | `USE_RERANKER` | No |
| `config.py` | `RERANK_TOP_K`, `RETRIEVAL_TOP_K` | No |
| `config.py` | `CHUNK_SIZE`, `CHUNK_OVERLAP` | **Yes** — reset + re-embed |

---

## SAFETY NETS ALREADY IN THE CODE

- `/ask` never 500s on LLM/network blip: retries 3× then falls back to `"A"` (valid answer kept).
- Vector DB persists to `vector_db/` and auto-reloads on restart — no re-embed after a restart.
- `document_received=True` path needs the store on disk; guaranteed by any prior `False` run.
- Every run writes a full log to `logs\` — nothing is lost even if the terminal closes.
- `USE_RERANKER=False` in config skips the reranker entirely without changing any pipeline code.

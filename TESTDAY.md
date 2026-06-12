# TEST DAY RUNBOOK — 13/06 (Windows device)

Exam architecture: the **Teacher Server calls back into our machine** — it POSTs to our
`/upload` (the document) and `/ask` (10 questions). So our server must be reachable on the
LAN and the firewall must allow inbound on port 5000.

New this year: `/evaluate` takes a `document_received` flag so we don't re-embed on every
re-submission. We embed once, persist the vector DB to `vector_db/`, and reuse it.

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
`.python-version` pins 3.14, but on Windows `torch`/`faiss-cpu` may have no 3.14 wheels.
**Use Python 3.11 or 3.12 on Windows.** Nothing in the code needs 3.14. A failed
`pip install` while online = find out now, not tomorrow.

---

## SETUP — night before, WHILE ONLINE

```powershell
git clone <repo>
cd cuoiky_IR

# venv with a well-supported Python (NOT 3.14)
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
- `STUDENT_SERVER_URL = "http://<ipconfig-IPv4>:5000"`  ← THIS machine's IP (easy to forget when switching devices)
- `STUDENT_ID`, `TEACHER_BASE_URL`, `LLM_PROXY_URL` for today
- keep `HF_OFFLINE = True`

### Offline dry-run (disconnect wifi, prove it works)
```powershell
.venv\Scripts\python.exe main.py            # must reach "Application startup complete"
curl http://localhost:5000/health           # {"status":"ok","store_loaded":false}
```
If `main.py` errors about downloading a model -> cache step didn't take; redo `cache_model.py` online.

---

## EXAM DAY

### Start (keep this terminal open the whole exam)
```powershell
.venv\Scripts\python.exe main.py
curl http://localhost:5000/health           # expect store_loaded:false on a clean start
```

### First submission (the slow one — document gets embedded)
```powershell
.venv\Scripts\python.exe register.py
.venv\Scripts\python.exe evaluate.py         # sends document_received=false
```
- Teacher calls `/upload` -> we chunk + embed (SLOW) -> then sends 10 questions.
- ⚠️ The first `/upload` may TIME OUT (~2 min). **THAT IS NORMAL** — still embedding.
  The vector DB still saves to `vector_db/`.

Verify it persisted:
```powershell
curl http://localhost:5000/health           # now store_loaded:true
dir vector_db                                 # index.faiss + chunks.json
```

### Re-submissions (FAST — no re-embedding)
1. Reset the score first: re-run `register.py`, OR call the teacher's `/reset`.
2. Re-evaluate WITH the flag:
```powershell
.venv\Scripts\python.exe evaluate.py --document-received   # teacher skips /upload, questions only
.venv\Scripts\python.exe result.py
```

### If we restart the server (after editing code/config)
On startup it AUTO-RELOADS `vector_db/` -> `store_loaded:true`, no upload needed.
Go straight to re-submission with `--document-received`. Do NOT run a no-flag evaluate
unless you want to re-embed from scratch.

### Full reset (wipe document, re-embed next run)
```powershell
curl -X POST http://localhost:5000/reset     # clears memory AND deletes vector_db/
```
Next evaluate must then be WITHOUT `--document-received`.

---

## QUICK REFERENCE

| Want | Command |
|------|---------|
| Start server | `.venv\Scripts\python.exe main.py` (Ctrl+C to stop) |
| Register / reset score | `.venv\Scripts\python.exe register.py` |
| First evaluate (embed) | `.venv\Scripts\python.exe evaluate.py` |
| Re-evaluate (fast) | `.venv\Scripts\python.exe evaluate.py --document-received` |
| Check score | `.venv\Scripts\python.exe result.py` |
| Is the store loaded? | `curl http://localhost:5000/health` |
| Wipe everything | `curl -X POST http://localhost:5000/reset` |

## Safety nets already in the code
- `/ask` never 500s on an LLM/network blip: it retries 3× then falls back to `"A"` (valid answer kept).
- Vector DB persists to `vector_db/` and auto-reloads on restart — no re-embed after a restart.
- `document_received=true` path needs the store on disk; that's guaranteed by the first
  `document_received=false` run, or by a prior `vector_db/` still present.

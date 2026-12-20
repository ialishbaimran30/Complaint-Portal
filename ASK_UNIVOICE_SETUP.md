# Ask UniVoice: local help and read-only complaint tracking

Ask UniVoice is mounted in StudentLayout and the active Admin/HOD roots, under
their existing role gates. It uses the UET logo/palette/typography, a responsive
non-modal dialog, keyboard focus/Escape handling, English/Roman Urdu selection,
role-specific quick actions, loading/cancellation, error feedback and retry.
Conversation state is held only in memory and is cleared when the portal unmounts.

## Local setup verified

Using backend/.venv on Windows/Python 3.10:

- ChromaDB 1.5.9 imported successfully.
- localhost:11434 listed qwen3:4b and nomic-embed-text:latest.
- A small chat request worked. The first unconstrained 24-token probe returned
  reasoning instead of the requested phrase. Constrained JSON output plus the
  no-thinking prompt produced a usable numbered answer; the repeatable check passes.
- /api/embed produced 768-dimensional vectors for two synthetic snippets and a
  query. An ephemeral Chroma collection returned the filing snippet before the
  unrelated profile snippet. The collection was deleted after testing.
- The persistent index contains 14 public bilingual guide sections. Reindexing
  again returned updated=0, removed=0, total=14.
- Real role-filtered retrieval and Qwen answers passed for Student filing,
  Admin acknowledgement/acceptance and HOD resolution in both languages.

## Data boundaries and permissions

Only assistant/guides.json is indexed. The indexer does not crawl the repository,
database, uploads or private configuration. Each guide has an explicit role,
topic, stable ID and content hash. Chroma queries apply the server-authenticated
role filter; the result must match a current manifest ID/hash. Changed guides
are re-embedded and stale IDs removed. A changed embedding model rebuilds only
the managed UniVoice collection, leaving other collections alone.

Raw chat messages are used only by application-controlled intent matching.
Guidance passes a canonical public question and curated guide steps to the local
embedding/chat services, not the user's raw text or chat history. Database rows,
profile information, complaint titles/descriptions, staff notes, evidence and
secrets never enter the model prompts or vector index. Arbitrary index documents
are never forwarded to the model, even if a local collection is contaminated.
Only loopback Ollama URLs are permitted. The model has no tools or SQL interface.

Ollama/Chroma/import/index errors, stale guide hashes and unusable model responses
fall back to current built-in numbered steps. Questions outside the known guide
topics receive a coverage limitation rather than an invented answer. The source
label distinguishes database, built-in guide and local RAG responses.

POST /api/assistant/ask requires the existing session and frontend-origin check.
Clients cannot supply a role or SQL. The server derives Student/Admin/HOD access
from the session and reuses Complaint owner filtering or staff_complaints.
Admin dashboard hiding remains a visibility preference, not a permission change;
an authorized Admin can still look up a hidden complaint's full details.

Tracking IDs are parameterized exact case-insensitive lookups. Unknown and
unauthorized IDs return the same generic result. Students can request their
latest owned complaint; staff or unspecified requests are asked for a tracking
ID. Lookup does not call Ollama, query embeddings, alter status, mark complaints
read/viewed or create any event. Following the returned full-details link uses
the portal's normal authenticated navigation/read behavior.

Tracking returns ID, role-appropriate current status, latest public update (or a
recorded HOD escalation fact), timestamp, escalation timestamps and details link.
Known sent/delivered/open-detected/portal-view events and available stored provider
timestamps are displayed separately, without exposing recipient addresses,
provider IDs or failure diagnostics. A legacy email_sent_at stamp establishes
sending only. Missing optional provider tables or milestones do not block lookup.
An open signal is explicitly described as not confirming reading/review.
No HOD read flag is inferred to be an email open or an intended-recipient view.

Email delivery/webhooks are separate from this feature. Ask UniVoice only reads
milestones that actually exist; it does not complete or verify the earlier
interrupted Resend delivery implementation. Missing email updates are reported
as unavailable.

## Exact PowerShell commands

From the repository root:

```powershell
Set-Location .\backend
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
& .\.venv\Scripts\python.exe -m assistant.check
& .\.venv\Scripts\python.exe -m assistant.index
```

The index is already built on this workspace. Repeat the index command whenever
the guides change. It refreshes changed entries and removes stale ones.

Backend terminal, from backend:

```powershell
# Match this local test origin with the frontend command below; no .env edit.
$env:FRONTEND_ORIGIN = 'http://localhost:5174'
& .\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

Second terminal, from the repository root:

```powershell
Set-Location .\frontend
npm.cmd install
npm.cmd run dev -- --host localhost --port 5174 --strictPort
```

Existing working database credentials/session settings are reused. For an
already-running installation, retain its existing matched frontend origin/port.
If Ollama is stopped or a model is absent, use another PowerShell terminal:

```powershell
ollama serve
# Only pull missing models; both were already available during this task.
ollama pull qwen3:4b
ollama pull nomic-embed-text
```

If the Windows Ollama application already serves port 11434, no second serve
process is needed. Repeat the synthetic test with:

```powershell
& .\.venv\Scripts\python.exe -m assistant.check
```

## Configuration and storage

backend/.env.example declares:

```dotenv
ASSISTANT_ENABLED=true
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_CHAT_MODEL=qwen3:4b
OLLAMA_EMBED_MODEL=nomic-embed-text
ASSISTANT_CHROMA_PATH=.assistant_chroma
```

Defaults work without changing .env. Set ASSISTANT_ENABLED=false to hide/disable
the widget and ask endpoint. Relative Chroma paths resolve from backend.
backend/.assistant_chroma/ is Git-ignored, verified with git check-ignore.
Keep any custom index path ignored as well. No relational migration is required
for Ask UniVoice. No existing database records, .env or private uploads were changed.

## Verification and remaining checks

Passed: 43 isolated backend tests, 42 rendered frontend/helper tests, production
build and changed-component ESLint. Tests cover bilingual role guidance, no raw
user text in model calls, role override rejection, owner/department lookup denial,
latest lookup, equal unknown/unauthorized responses, independent email milestones,
missing optional email tables, offline help/lookup, stale-index rejection,
changed/stale entry reindexing, widget accessibility/error/cancel/disabled states,
and no read-state mutation from assistant requests.

The PostgreSQL integration test creates/removes its own disposable local database.
It verifies offline assistant lookup against real PostgreSQL, student latest,
cross-student and cross-department denial, role-appropriate links/status, missing
email tracking and the existing escalation/HOD workflow regressions. It never
sends email or sends database records to a model.

```powershell
# backend
& .\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_*.py'
& .\.venv\Scripts\python.exe tests/verify_postgres_admin_migration.py
# frontend
npm.cmd test
npm.cmd run build
```

No local AI connectivity check remains pending. Rendered UI tests use jsdom;
manual desktop/mobile browser visual inspection was not performed. Live Resend
delivery/open/view production verification is outside this task. The previous
email feature remains independently configurable/incomplete.

## Files changed for Ask UniVoice

- backend/assistant/__init__.py, config.py, guides.py, guides.json, ollama.py,
  index.py, tracking.py, routes.py, check.py (new)
- backend/main.py, requirements.txt, .env.example
- backend/tests/test_assistant.py (new), verify_postgres_admin_migration.py
- frontend/src/components/AskUniVoice.jsx, askUniVoice.css (new)
- frontend/src/components/StudentLayout.jsx, staff/AdminInbox.jsx, staff/HodInbox.jsx
- frontend/src/typography.css
- frontend/tests/studentFlows.test.mjs
- .gitignore; ASK_UNIVOICE_SETUP.md (this report)

Implementation references: [Ollama chat API](https://docs.ollama.com/api/chat),
[Ollama embedding API](https://docs.ollama.com/api/embed),
[Chroma explicit embeddings](https://docs.trychroma.com/docs/collections/add-data).

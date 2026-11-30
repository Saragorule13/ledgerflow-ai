# Infer

## Local foundation

Copy `.env.example` to `.env`, start PostgreSQL with pgvector, and apply the initial schema:

```powershell
Copy-Item .env.example .env
Get-Content db/migrations/001_initial.sql | docker exec -i infer-postgres psql -U infer -d infer
Get-Content db/migrations/002_approval_runs.sql | docker exec -i infer-postgres psql -U infer -d infer
```

Run the API:

```powershell
.\.venv\Scripts\python.exe -m uvicorn infer.api:app --reload
```

Check it at <http://127.0.0.1:8000/health>. A healthy response is:

```json
{"status":"ok","database":"ok"}
```

Seed the first parties:

```powershell
.\.venv\Scripts\python.exe -m infer.seed
```

List pending approvals and reject one:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/runs/pending | ConvertTo-Json -Depth 10
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/runs/{run_id}/reject" | ConvertTo-Json -Depth 10
```

The fake approval flow stores pending runs in PostgreSQL, so a server reload does not lose an approval. Langfuse is intentionally deferred until the API and database path work.

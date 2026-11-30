# Infer

## Local foundation

Copy `.env.example` to `.env`, start PostgreSQL with pgvector, and apply the initial schema:

```powershell
Copy-Item .env.example .env
Get-Content db/migrations/001_initial.sql | docker exec -i infer-postgres psql -U infer -d infer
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

Langfuse is intentionally deferred until the API and database path work. The self-hosted Langfuse stack is substantially larger than PostgreSQL alone; add it after the first vertical slice.

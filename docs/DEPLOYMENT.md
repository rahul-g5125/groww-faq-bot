# Vercel-only deployment

The frontend and Python FastAPI backend both run on Vercel. Groq remains the
external model provider. No external backend URL or hosted Chroma service is
needed for serving requests.

## How serverless evidence works

`api/index.py` enables `EVIDENCE_MODE=bundle`. The backend loads
`data/serverless-evidence.json`, an export of the published public evidence.
It restores the evidence SQL into a per-instance temporary SQLite database.

- Groww facts use the same exact record IDs, scheme, plan and date checks.
- SEBI intents use the passages selected at export time by local retrieval.
- Official disclosures use the existing applicability, freshness, authority,
  conflict and reviewed-template checks. Once these yield a unique passage,
  snapshot mode selects it directly; it does not run semantic similarity search.
- Groq must still confirm the approved answer against that evidence.
- Source dates are preserved. Deploying does not make evidence newly verified.
- Per-instance counters are ephemeral and are not durable analytics.

Chroma and E5 remain part of the local ingestion/export workflow. They are not
started inside a Vercel function. The deployed app serves the last exported
snapshot until another export is deployed.

## Vercel settings

1. Import `rahul-g5125/groww-faq-bot`.
2. Root Directory: repository root, **not** `web`.
3. Framework: Other; Node: 22.x; Python: 3.12 (`.python-version`).
4. Keep the commands in `vercel.json`:
   - Install: `npm ci --prefix web`
   - Build: `npm run build`
   - Output: `web/dist`
5. Add **`GROQ_API_KEY`** to the server-side Production environment (and Preview
   if needed). Never use a `VITE_` prefix for this key.
6. Deploy. `BACKEND_URL` is no longer used.

`requirements.txt` supplies lightweight Python runtime dependencies.
`requirements-index.lock` is for the local ingestion environment only.
The function maximum duration is 120 seconds.

## Updating the published snapshot

On the ingestion host with the current SQLite database, E5 assets, and Chroma:

```sh
docker compose -f compose.yaml -f compose.ingest.yaml up -d chroma
.venv/bin/python -m app.ingest.groww
.venv/bin/python -m app.ingest.safety
# Refresh reviewed official disclosures when available:
.venv/bin/python -m app.ingest.refresh
.venv/bin/python -m ops.export_serverless
.venv/bin/python -m unittest discover -s tests
npm run build
```

Inspect source dates and coverage, commit the updated
`data/serverless-evidence.json`, then redeploy. Export only reads the active
collections and strips usage counters and release pointers. It publishes the
file only after a complete export. Never copy `.env` or `.runtime` into Git.

Daily ingestion on a local host does **not** automatically update Vercel.
Automating refresh requires an ingestion runner plus an export and redeploy step.

## Local serverless verification

Export `GROQ_API_KEY`, then:

```sh
EVIDENCE_MODE=bundle .venv/bin/python -m app.serve
```

This mode needs the bundled snapshot, but no running Chroma service or E5 model.
Without `EVIDENCE_MODE=bundle`, the original local Chroma-backed mode remains
available.

After deployment, verify:

- `GET /api/catalogue` returns four schemes.
- A sample question returns an answer with its source and check date.
- A request with invalid fields returns HTTP 422.
- A missing or invalid Groq key produces an evidence-gap response rather than
  an unconfirmed answer.

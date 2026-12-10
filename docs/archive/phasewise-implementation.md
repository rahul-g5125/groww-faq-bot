# Phasewise implementation and operational notes

Archived from the project README. Commands below run from the repository root;
file paths and historical relative links refer to that root. For the current
product overview, see [README.md](../../README.md); for deployment, see
[DEPLOYMENT.md](../DEPLOYMENT.md).

English–Hindi scheme facts assistant with a React frontend, FastAPI, Chroma,
SQLite and Groq-confirmed answers. The UI follows the supplied Stitch design
and retains the six existing example questions in each language.

## Deployment and repository layout

See [Vercel deployment](docs/DEPLOYMENT.md). Vercel hosts the UI and API proxy;
the Python/Chroma backend requires a separate persistent host. Configure
`BACKEND_URL` on Vercel and `GROQ_API_KEY` on the backend.

- `web/`: frontend and local intent resolver
- `app/`: Python API, retrieval, ingestion and storage
- `api/`, `server/`: Vercel proxy endpoints
- `data/`, `reports/`, `sources.json`: runtime inputs and public evidence metadata
- `tests/`, `evaluations/`: checks and evaluation fixtures
- `ops/`: refresh scheduler
- `arch.md`: current architecture; `docs/archive/`: historical plans

Runtime databases, models, secrets, dependencies and build outputs are ignored
by Git. Keep `.runtime/` locally: it contains active indexes and embedding assets.

Supplemental Groww requests use a bounded topic, for example:

```json
{"language":"en","intent":"groww_fact","scheme_id":"icici_liquid","fact_topic":"stamp_duty"}
```

Topics include `groww_rating`, `sector_allocation`, `stamp_duty`,
`portfolio_turnover`, `base_expense_ratio`, `fund_house`, `registrar`,
`investment_objective`, `minimum_additional_investment`, `minimum_withdrawal`,
`sip_allowed`, `lumpsum_allowed`, `stp`, `swp`, `nfo`, `documents`,
`how_to_invest`, `how_to_redeem`, `sip_and_lumpsum`, and `pe_pb_ratio`.
Answers depend on the records available in the published collection.

Phase 1 builds the four-scheme catalogue and its evidence coverage report with Python 3.9 or newer. Run from the project root.

```sh
python3 -m app.ingest.catalogue
python3 -m unittest discover -s tests -p test_catalogue.py
```

The default build uses the checked-in AMFI identity extract for December 7, 2026. It requires no network or credentials. Open [the coverage report](reports/coverage.md) for the scheme and variant matrix or [the catalogue](reports/catalogue.json) for source routing, AMFI codes, ISINs, aliases, field gaps and reviewed disclosure observations.

To reproduce the import with a new official eight-column export, download the [AMFI file](https://portal.amfiindia.com/spages/NAVAll.txt), inspect its reporting dates, and supply the observation date explicitly. For example, for the December 7 export:

```sh
python3 -m app.ingest.catalogue --amfi-file NAVAll.txt --observed-on 2026-12-07 --output-dir reports/2026-12-07
```

The importer retains only exact approved scheme identities and aliases with plan and option labels reported on the requested date. A dated observation establishes the published identifiers. Availability for new subscriptions and up-to-date financial terms require separate disclosures. Dated or undated document observations are kept separately from current-field verification. Shared statement and education sources are routed by purpose in the catalogue.

## Phase 2 runtime

Run the two-service stack from the project root with Docker Compose v2. Set the server credential in a local copy of the environment template to verify Groq access at startup.

```sh
cp -n .env.example .env
docker compose up --build -d --wait
```

Open [Mutual Fund Facts](http://localhost:8000). The React form sends bounded fields to FastAPI. Current facts require a populated active index; run ingestion before serving them. The runtime handles scheme clarification and advice refusals in English and Hindi. SQLite uses the `catalogue` volume and Chroma uses `vectors`. The app health check probes the catalogue endpoint and Chroma heartbeat. To stop the stack and retain both volumes, run `docker compose down`.

At startup the server sends a fixed one-token generation probe to Groq using exactly `qwen/qwen3.8-27b`. Missing credentials or failed access produce a setup diagnostic. Run `docker compose exec app python -m app.runtime` for a check with a machine-readable exit status. The local embedding specification is `intfloat/multilingual-e5-small` at `614241f622f53c4eeff9890bdc4f31cfecc418b3`. Embedding and index construction belong to Phase 4.

### Local build and offline checks

With Python 3.12 and Node 20 or 22, install the locked dependencies once. Subsequent builds and contract tests run locally.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
npm ci --prefix web
npm --prefix web run build
.venv/bin/python -m unittest discover -s tests
.venv/bin/python -m app.serve
```

The native server reads the shell environment and stores SQLite in `.runtime/catalogue.db` by default. Override with `SQLITE_PATH`. Compose reads the root `.env`. Keep that file outside the frontend build context.

### API and privacy contract

`POST /api/ask` accepts JSON with an enumerated language and intent. Scheme IDs and variant combinations must match the published catalogue. Intent-specific fields include frequency, channel, statement document type and reporting month. For example:

```json
{"language":"hi","intent":"exit_load","scheme_id":"icici_liquid","plan":"Direct Plan"}
```

Two scheme-free guidance intents use the active SEBI collection: `account_safety` for password, OTP, phishing and fraud guidance, and `mutual_fund_education` for mutual-fund basics. For example:

```json
{"language":"hi","intent":"account_safety"}
{"language":"en","intent":"mutual_fund_education"}
```

A successful chat response includes a status, language, answer text, a source object, source-date metadata and optional catalogue choices. Invalid input returns HTTP 422 with `{"error":"invalid_request"}`. The browser resolves raw questions locally and transmits bounded fields only. Its Copy button copies an answer on demand. It uses transient React state and same-origin requests. The server disables access logging, omits validation payloads from errors, and persists only aggregate outcome counts alongside public catalogue data. Compose exposes the app on loopback.

## Phase 3 disclosure loading

Run the loader from the project root after installing the updated `requirements.lock`.

```sh
.venv/bin/python -m app.ingest.disclosures
.venv/bin/python -m unittest discover -s tests
```

The CLI stages eligible public spans in SQLite and writes [the disclosure and coverage report](reports/disclosures.json). Use `--database` and `--report` for an isolated run. In Compose use `docker compose exec app python -m app.ingest.disclosures --report /state/disclosures.json`. Each block carries its source URL, page or section, field, applicable scheme or procedure, check date and SHA-256 document version. The fields matrix uses the Phase 1 stable IDs and AMFI variant codes. Fetch failures stay visible in the report. A failed fetch leaves previously stored source versions intact.

[Extraction rules](data/disclosure-rules.json) describe reviewed PDF pages, HTML elements and eligible spans. CSV and XLSX rules require an exact header and unique matching row. A shared guide must match the requested route. Register public URLs and permitted redirect destinations before extraction. Listings, forms and JavaScript discovery shells supply no financial text. When a published file is available, register that target directly. A source with a changed layout needs a new extraction review.

A successful fetch establishes readability. To designate a block as current, a reviewer must bind its `verified_through` date to the exact `reviewed_hash`. For TER, confirm the plan, total measure and latest scheduled disclosure. For monthly scheme risk, check the reporting period and subsequent issue. For benchmarks and long-lived terms, check the operative disclosure and subsequent notices. An addendum rule names the affected block IDs in `supersedes` and includes its effective date. Extract a complete amended clause with its exceptions. Higher authority wins among eligible candidates, followed by effective date and reporting period. Conflicting ties leave the field unverified. Historical observations remain available for dated retrieval in later phases.

## Phase 4 staging index

Run ingestion on the host with Python 3.12 and a local Chroma service. Keep the Phase 3 report and its corresponding SQLite database together. The API image includes the indexing libraries. The embedding weights are mounted separately.

```sh
.venv/bin/python -m pip install -r requirements-index.lock
docker compose -f compose.yaml -f compose.ingest.yaml up -d chroma

revision=614241f622f53c4eeff9890bdc4f31cfecc418b3
mkdir -p ".runtime/e5/$revision"
curl --fail --location "https://huggingface.co/intfloat/multilingual-e5-small/resolve/$revision/onnx/model.onnx" -o ".runtime/e5/$revision/model.onnx"
curl --fail --location "https://huggingface.co/intfloat/multilingual-e5-small/resolve/$revision/tokenizer.json" -o ".runtime/e5/$revision/tokenizer.json"

# In a shell with the server-side GROQ_API_KEY exported
.venv/bin/python -m app.ingest.index
.venv/bin/python -m unittest discover -s tests
```

The indexer verifies both model files against their published SHA-256 hashes, tokenises without truncation, and runs the published full-precision ONNX model locally with mean pooling and unit normalisation. The host-side CLI connects to Chroma on loopback port 18000. Override with `CHROMA_URL` when using another endpoint. Use `--database`, `--disclosures`, `--model-dir` and `--output` for alternate paths.

Each run checks the latest disclosure report against the original SQLite blocks. It scopes Groq's boundary proposals to a document version, section, field, variant and period, and reconstructs the text locally. A failed grouping validation gets one retry followed by deterministic grouping. An oversized indivisible row excludes the affected parent and records a gap. Privacy references stay in the client reference package. Each successful build creates a separate staging collection and records its name, embedding revision, token counts, fallbacks and gaps in [the index report](reports/index.json). Phase 4 leaves the active release pointer untouched.

For a Chroma result, pass its metadata's `parent_id` to `app.ingest.chunks.recover_parent(db, parent_id)` to recover the original blocks and their ordered citation anchors. Scope financial retrieval by plan and reporting period and apply Phase 3 freshness rules before using an indexed observation.

## Phases 5 and 6

For the host runtime, use the Phase 4 indexing environment and its SQLite database, pinned E5 weights, and loopback Chroma service. Activate the verified staging manifest once with `.venv/bin/python -m app.answers.activate`. Export the server-side Groq credential, build the frontend, and run `.venv/bin/python -m app.serve`. A fresh SQLite database with no active release returns evidence gaps.

The browser resolves the question in memory. Identifiers, ambiguous schemes, missing TER plans and unresolved questions are handled locally. The server accepts only bounded fields. It searches the active collection for evidence applicable to the requested scheme, variant and period. Current answers require a current verification window. The for-generation context contains one recovered parent and its citation.

Groq receives the canonical question, supporting block and a reviewed bilingual rendering bound to the exact disclosure text. The validator accepts only the approved wording and block IDs. Changed evidence, unsupported wording and model failures produce an abstention. New verified financial claims require a reviewed template before publication. The current-undated and wrong-plan cases remain separate from the six calibration queries.

Run `.venv/bin/python -m unittest discover -s tests` for deterministic checks. Run `.venv/bin/python -m evaluations.retrieval_calibration` to reproduce the threshold for the current staged index. For the optional live browser smoke, provide playwright-core on the Node module path, set CHROME_PATH to a Chrome executable, and run `node evaluations/browser_smoke.cjs` against the running app. APP_URL defaults to localhost port 8000.

For a container deployment, use both Compose files and the same weights directory. Run the disclosure loader and indexer **inside the app service** so their SQLite records share the runtime volume. Write their reports to `/state/disclosures.json` and `/state/index.json` using the CLI path options. Then run `docker compose exec -e INDEX_MANIFEST=/state/index.json app python -m app.answers.activate`. Host and container SQLite databases are independent.

## Phase 7 chat verification

The chat keeps messages and clarification context in memory for the current page. Each welcome-screen example starts a fresh question in the selected language. Typed questions and clarification buttons can continue the previous topic.

With the app running, use the same Chrome and playwright-core setup as the Phase 5 smoke test and run `node evaluations/chat_phase7.cjs`. This exercises the six example buttons, both languages, keyboard-only clarification and follow-up, reload behaviour, citation destinations, and wrapping at 320 CSS pixels. Set `CHAT_SCREENSHOT` to a local PNG path to capture the mobile long-title check.

## Phase 8 daily refresh and rollback

Run `.venv/bin/python -m app.ingest.refresh` in the indexing environment. The host job uses the same command, SQLite path, Chroma endpoint and E5 revision as a manual run. It reads the server-side Groq credential from the environment or the local project environment file. On macOS, install or update the per-user 07:30 local LaunchAgent with `.venv/bin/python ops/install_daily_refresh.py`. The logged-in user session runs the job and macOS can defer it while asleep. A successful build needs access to the registered sites, Chroma and the model. To unregister it, use `launchctl bootout gui/$(id -u)/local.mutualfundfacts.refresh` and remove its plist from the user's LaunchAgents directory.

Each attempt owns a directory under `.runtime/catalogue.db.releases/` (alongside `SQLITE_PATH` when overridden). Inspect `latest-attempt.json` for the last status and release ID, then open the corresponding `coverage.json` for field and source gaps. Discovery records unreviewed candidate links for reconciliation. Register newly applicable official documents and extraction rules, or record reviewed unrelated links in the discovery source's `reviewed_out_of_scope` list. An unreadable listing or a missing previously verified block prevents publication. Historical monthly observations remain eligible for their reporting period only unless the field's current-period and verification requirements both pass.

A writer lock serialises refresh and rollback. Each successful release contains its catalogue, registry, evidence database, coverage matrix and validated Chroma collection manifest. The serving database holds the atomic release pointer and aggregate counters. Each request resolves that pointer once. A failed or interrupted build is isolated from serving; the next run records interrupted attempts. Rescans reuse extraction for identical source and rule hashes; model-specific caches reuse unchanged groupings and vectors. Identical verified snapshots are skipped. Retain release directories and their Chroma collections together.

Run `.venv/bin/python -m app.ingest.refresh --rollback` to restore the preceding release. The first managed release can roll back to the original Phase 5 SQLite index. Both generations remain available to requests already in flight.

### Groww listing and SEBI guidance evidence

Run `.venv/bin/python -m app.ingest.groww` to fetch the four canonical Direct Growth pages and publish a separate Chroma collection. The daily refresh invokes the same importer. Each record contains a scheme field, its page URL, observation date, and a field-specific reporting date when available. Besides the thirteen answerable fields, the collection stores the published profile, investment objective, fund-house and registrar details, minimums, costs, portfolio turnover, full current holdings, fund managers, STP/SWP terms, NFO terms, document links and registered official sources. Return, SIP-return and editorial comparison fields stay out of the corpus so the facts-only and no-performance boundary remains intact. The importer verifies the AMFI plan code and reads back every document before switching the SQLite collection pointer. Existing official disclosures retain their own collection. Try “What is the NAV of ICICI Prudential Liquid Fund?” or “Who manages the ICICI Prudential ELSS Tax Saver Fund?”

Run `.venv/bin/python -m app.ingest.safety` to publish the registered SEBI mutual-fund education and account-safety pages as a separate guidance collection. Records carry the page URL, section, source role, check date and, for video links, the public video URL. The daily refresh also refreshes this collection; an unavailable guidance page does not block the financial-fact release. The API answers the scheme-free `account_safety` and `mutual_fund_education` intents from this collection and still requires Groq to confirm the reviewed bilingual wording against the retrieved passage.

## Phase 9 evaluation

With the app and Chroma running, run `.venv/bin/python -m unittest discover -s tests` for offline checks and `.venv/bin/python -m evaluations.phase9` for the live bilingual evaluation. The live run calls Groq, checks public listing pages and writes each expected and actual response to `reports/phase9-live.json`. The source comparison shares the ingestion parser. The separate browser NAV fixture contains independently reviewed December 2026 values.

With `playwright-core` available to Node and `CHROME_PATH` set to the Chrome executable, run `node evaluations/phase9_browser.cjs`, `node evaluations/browser_smoke.cjs` and `node evaluations/chat_phase7.cjs`. Set `APP_URL` to evaluate the standalone deployment. The fixed browser NAV fixture requires the December 2026 snapshot.

Run `node evaluations/phase9_routing.cjs` with the same Chrome settings to check that fictional identifiers, an ETF query and a comparison stay in the browser.

The reviewed snapshot expectations are in `evaluations/fixtures/phase9-2026-12-10.json`. For a snapshot audit, compare these fixed fields, dates, outcomes and URLs with the expected and actual results recorded in `reports/phase9-live.json`. A subsequent live page change requires a new dated review.

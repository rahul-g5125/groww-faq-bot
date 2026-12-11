# Architecture — Groww Mutual Fund Facts Bot

A standalone English–Hindi factual Q&A application for four ICICI Prudential
mutual fund schemes. Groww listings provide product context; official AMC,
AMFI and SEBI publications provide the answer evidence. Every answer is
rendered with one official citation and a source date.

This document describes the system as built. Historical planning documents are
under `docs/archive/`. Snapshot date: 10 December 2026.

## Current UI and deployment updates

The React UI follows the supplied Stitch design with responsive branded headers,
category chips, bilingual controls, source cards, copy actions, and privacy/error
states. The six existing example questions in each language are preserved.

`groww_fact` accepts a bounded `fact_topic` for rating, sector allocation,
stamp duty and supplemental scheme facts/FAQs. Exact records come from the
active Groww collection and are confirmed by Groq.

Vercel serves `web/dist` and the Python ASGI entry point `api/index.py`.
It sets `EVIDENCE_MODE=bundle`, loads the exported public evidence snapshot, and
restores its SQL into ephemeral per-instance storage. No `BACKEND_URL` is needed.
`GROQ_API_KEY` remains a server-side environment variable.

In Vercel mode, Groww records use exact IDs, SEBI passages are selected at export,
and official disclosures use the existing metadata/freshness/authority filters
to select an unambiguous passage without live semantic search. Groq confirmation
is unchanged. Counters are ephemeral. Source refresh requires local ingestion,
`python -m ops.export_serverless`, and redeployment; it is not a Vercel cron job.

The remaining architecture sections describe the original local Chroma-backed
ingestion and serving mode, which remains available. See
[deployment instructions](docs/DEPLOYMENT.md) for the Vercel runtime.

---

## 1. Purpose and scope

**In scope**

| Scheme | Stable ID | Category |
| --- | --- | --- |
| ICICI Prudential ELSS Tax Saver Fund | `icici_elss` | Equity · ELSS |
| ICICI Prudential Liquid Fund | `icici_liquid` | Debt · Liquid |
| ICICI Prudential Balanced Advantage Fund | `icici_balanced_advantage` | Hybrid · Balanced Advantage |
| ICICI Prudential Nifty 50 Index Fund | `icici_nifty_50_index` | Index fund · Nifty 50 |

- Answer only published fund facts: TER, exit load, minimum SIP/lumpsum,
  ELSS lock-in, Riskometer, benchmark, NAV, AUM, category, fund managers,
  launch date, top holdings, statement procedures.
- Resolve ambiguity and missing plan/option in the browser before any request.
- Refuse investment advice, performance claims, portfolio analysis and
  out-of-scope funds.
- Accept only bounded, enumerated request fields — never raw free text.
- Support English and Hindi, including Devanagari input.
- Cite exactly one official source, with the fact's effective/reporting date
  or the page's last successful verification date.

**Explicitly out of scope**

- Transactions, portfolio analysis, forecasts, personal tax calculations,
  account lookup, uploads, and any personal data collection.
- Performance figures and rankings. The app links to the official factsheet
  instead.
- Any scheme outside the four-name allowlist.

---

## 2. System context

```mermaid
flowchart LR
    User[User] --> Browser

    subgraph Client["Browser · same origin"]
        Browser[React SPA]
        Resolver[Local resolver<br/>privacy · intent · scheme · plan · option]
        Memory[(In-memory chat state)]
        Browser <--> Resolver
        Browser <--> Memory
    end

    subgraph Server["App service"]
        API[FastAPI<br/>POST /api/ask]
        Pin[Release pin + catalogue/sources]
        Retrieval[Retrieval<br/>applicability · freshness · ranking]
        Generation[Generation + validator]
        API --> Pin --> Retrieval --> Generation
    end

    subgraph Storage["Persistent stores"]
        SQL[(SQLite<br/>catalogue · evidence · releases · counters)]
        Chroma[(Chroma<br/>official evidence collection<br/>+ Groww listing collection<br/>+ SEBI guidance collection)]
        ReleaseDirs[/Release directories<br/>immutable snapshots/]
    end

    subgraph Ingest["Ingestion / publication"]
        Registry[sources.json<br/>+ disclosure rules]
        Sources[Official AMC · AMFI · SEBI · CAMS pages]
        Pipeline[Catalogue → disclosures →<br/>chunk → embed → validate → publish]
        Scheduler[Daily scheduler<br/>07:30 local]
        Registry --> Pipeline
        Sources --> Pipeline
        Scheduler --> Pipeline
    end

    E5[Local E5 ONNX<br/>multilingual-e5-small]
    Groq[Groq<br/>qwen/qwen3.8-27b]

    Retrieval --> E5
    Retrieval --> Chroma
    Generation --> Groq
    Pin --> SQL
    Retrieval --> SQL
    Generation --> SQL
    Pipeline --> SQL
    Pipeline --> Chroma
    Pipeline --> E5
    Pipeline --> Groq
    Pipeline --> ReleaseDirs
    ReleaseDirs -. pinned request view .-> Pin
```

**Key boundaries**

- The browser never sends raw question text, identifiers or personal data.
- SQLite is the authority for citations, applicability, freshness and release
  pointers. Chroma is only a semantic-search index.
- Groq never invents an answer. It either groups evidence during ingestion or
  confirms an exact, pre-reviewed answer sentence during serving.
- A request is pinned to one release, so ingestion can publish a new release
  without mixing versions inside a reply.

---

## 3. Repository map

```text
.
├── web/                         React 19 + TypeScript + Vite client
│   ├── src/main.tsx             Chat UI, language switch, API calls, dates
│   ├── src/resolver/question.ts Local privacy, scope, intent and clarification
│   ├── src/style.css            Responsive, accessible styling
│   ├── public/privacy-reference.json  Preverified SEBI safety reference
│   └── dist/                    Built assets served by FastAPI
├── app/
│   ├── api/main.py              FastAPI app, routing, static hosting, counters
│   ├── api/contracts.py         Pydantic request/reply contract
│   ├── answers/retrieval.py     Eligibility, freshness, ranking, Chroma query
│   ├── answers/generate.py      Template hash check + Groq confirmation
│   ├── answers/groww.py         Direct Growth listing lookup
│   ├── answers/activate.py      Validate and activate a staged collection
│   ├── answers/templates.json   Reviewed bilingual answers keyed by block ID
│   ├── answers/calibration.json Retrieval distance threshold
│   ├── ingest/catalogue.py      Four-scheme catalogue from AMFI identities
│   ├── ingest/disclosures.py    Reviewed source extraction and field matrix
│   ├── ingest/chunks.py         Scope filtering, boundaries, 512-token passages
│   ├── ingest/index.py          Pinned E5 embedding + staged Chroma collection
│   ├── ingest/groww.py          Groww Direct Growth listing index
│   ├── ingest/safety.py         SEBI safety + education guidance index
│   ├── ingest/refresh.py        Daily build, release, rollback and locking
│   ├── storage/db.py            SQLite connection, schema init, counters
│   ├── storage/schema.sql       Serving/evidence/release schema
│   ├── storage/releases.py      Release directories and active pointer
│   ├── runtime.py               Pinned model IDs + Groq access check
│   └── serve.py                 Uvicorn entry point, no access logging
├── data/
│   ├── amfi-identities.json     Checked-in dated AMFI identity extract
│   ├── disclosure-rules.json    Reviewed page/selector/row extraction rules
│   └── disclosure-observations.json  Reviewed dated observations
├── sources.json                 Source registry, four-scheme allowlist, aliases
├── reports/                     Catalogue, coverage, disclosures, index, phase 9
├── tests/                       Offline contract and failure tests
├── evaluations/                 Calibration, live API and browser checks
├── ops/install_daily_refresh.py macOS LaunchAgent installer
├── compose.yaml                 app + Chroma, durable volumes, health check
├── compose.ingest.yaml          Loopback Chroma + mounted E5 weights
└── Dockerfile                   Multi-stage frontend + Python runtime image
```

---

## 4. Serving architecture

```mermaid
flowchart TB
    subgraph Browser
        UI[Chat UI<br/>main.tsx]
        R[Resolver<br/>question.ts]
        UI --> R
        R -->|bounded JSON only| API
        Privacy[(privacy-reference.json)]
        UI --- Privacy
    end

    subgraph App["FastAPI app"]
        API[POST /api/ask<br/>strict Pydantic contract]
        SNAP[Pin release<br/>snapshot()]
        CAT[Chroma catalogue endpoint]
        ADV[Local refusal /<br/>clarification routing]
        GLOOK[Groww listing lookup]
        RET[Official evidence retrieval]
        GEN[Reviewed template +<br/>Groq confirmation]
        REF[Reviewed reference fallback]
        API --> SNAP
        SNAP --> ADV
        SNAP --> GLOOK
        SNAP --> RET
        SNAP --> GEN
        SNAP --> REF
    end

    DB[(SQLite)]
    CH[(Chroma)]
    E5[Local E5]
    GQ[Groq]

    SNAP --> DB
    RET --> DB
    RET --> E5
    RET --> CH
    GLOOK --> DB
    GLOOK --> CH
    GEN --> GQ
    REF --> CH
```

### 4.1 Client and local resolver

`web/src/resolver/question.ts` runs before any network call. It:

1. Normalises Unicode (NFKC), Devanagari digits, dashes and whitespace.
2. Detects PAN, Aadhaar, account/folio numbers, OTPs, emails and phone numbers.
   Blocked text is discarded and never echoed or transmitted.
3. Blocks out-of-scope funds (ETFs, other AMCs, Nifty 500/Next/Bank) and
   unsupported asks (portfolio, forecasts, uploads, transactions, tax
   calculations) with a local reply.
4. Resolves one of the four schemes from the published catalogue's names,
   aliases and Hindi terms.
5. Classifies intent for supported topics, statements, safety guidance,
   mutual-fund education, advice and performance.
6. Carries scheme, plan, option and topic in in-memory state for follow-ups
   such as “And its exit load?”.
7. Asks local clarification questions for multiple schemes/topics, Direct vs
   Regular plan, statement type, missing reporting month, or the Nifty 50
   Index Fund vs ETF distinction.
8. Emits only `{language, intent, scheme_id?, plan?, option?, channel?,
   document_type?, frequency?, reporting_period?}`.

`web/src/main.tsx` holds the conversation in React state only. Reload clears it.
It loads `/api/catalogue` and `/privacy-reference.json`, renders at most three
sentences, one source link with `rel="noopener noreferrer"`, and the shared
footer prefix `Last updated from sources:`. The SEBI safety reference is
packaged locally so privacy refusals work even when the server is unavailable.

### 4.2 API contract

`app/api/contracts.py` defines a strict, closed contract:

- `language`: `en` | `hi`
- `intent`: one of 18 enumerated intents, including scheme-free `account_safety`
  and `mutual_fund_education`
- `scheme_id`: one of the four stable IDs
- `plan`: `Direct Plan` | `Regular Plan`
- `option`: `Growth` | `Cumulative` | `IDCW` variants
- `frequency`: daily | weekly | monthly | quarterly
- `channel`: amc | groww | consolidated
- `document_type`: account | realised_capital_gains | elss_tax
- `reporting_period`: `YYYY-MM`, not in the future

`extra="forbid"` and strict typing reject unknown keys, raw text, invalid
combinations and future periods. Validation errors return a generic
`{"error":"invalid_request"}` with HTTP 422 and never echo the payload.
Transport errors return `{"error":"request_failed"}`. Missing Chroma or
retrieval failures return `{"error":"retrieval_unavailable"}` with HTTP 503.

`Reply` requires exactly:

```json
{
  "status": "fact | evidence_found | clarification | insufficient_evidence | refusal",
  "language": "en | hi",
  "sentences": ["one to three sentences"],
  "source": {"title": "official role", "url": "https://..."},
  "source_date": {"as_of": "optional", "last_verified_on": "YYYY-MM-DD"},
  "choices": [{"id": "scheme-or-plan", "label": "..."}]
}
```

### 4.3 Request state and privacy headers

`create_app()` loads the base catalogue and source registry once, initialises
SQLite, and mounts the built client at `/`. For every request it:

- pins the active release via `published_snapshot` and loads that release's
  catalogue, sources and `evidence.db` through a small LRU cache;
- disables OpenAPI/docs, access logging and redirect slashes;
- sets `Cache-Control: no-store`, `Referrer-Policy: no-referrer` and a strict
  `Content-Security-Policy` (`default-src 'self'`, no framing, no objects);
- rejects query strings or non-JSON content types on `/api/ask`;
- records only aggregate outcome counters (`invalid`, `clarification`,
  `insufficient_evidence`, `refusal`, plus a retrieval total). No question
  text, identifiers or request bodies are persisted or logged.

Compose binds the app to `127.0.0.1:8000`; the browser bundle contains no
server credential.

### 4.4 Routing order inside `/api/ask`

1. **Safety or education** → query the active SEBI guidance collection for the
   matching `safety` or `education` record, then have Groq confirm the reviewed
   bilingual wording against that exact passage.
2. **Advice** → refusal with the SEBI education reference.
3. **Missing scheme** (for non-statement intents) → clarification with the
   four scheme choices.
4. **Statement** → type clarification, verified CAMS consolidated route, or
   an explicit evidence gap for unsupported Groww/AMC routes.
5. **TER without plan** on a multi-plan scheme → Direct/Regular clarification.
6. **Performance** → refusal pointing to the official factsheet.
7. **Groww Direct Growth lookup** first for supported listing fields.
8. **Official disclosure retrieval** for the remaining supported intents.
9. **Reviewed reference fallback** when current evidence is unavailable but a
   registry-reviewed publication or service guide exists.
10. **Insufficient evidence** with the nearest official reference.

Guidance questions do not require a scheme and cannot carry plan, option,
channel or reporting-period fields. They read the `safety_index` pointer, query
only records tagged `safety` or `education`, and return the SEBI page URL and
check date with the answer.

### 4.5 Evidence retrieval

`app/answers/retrieval.py` implements a deterministic filter before any vector
search:

- The active index release must match the pinned E5 model and revision.
- Candidate parents are selected by `field` from `disclosure_metadata`.
- `applicable()` enforces:
  - exact scheme, field and statement provider/document-type route;
  - TER must be a **total** measure with a plan;
  - AMFI variant code, plan, option, frequency and channel consistency;
  - requested reporting period, otherwise current-period rules;
  - TER and Riskometer must use a recent monthly period;
  - `verified_through >= today`, `effective_on <= today`,
    `reporting_period <= today`;
  - addenda supersede earlier block IDs from their effective date.
- Candidates are ranked by `(authority, effective_on, reporting_period)`.
  Conflicting equal-rank evidence causes abstention.
- All surviving parents must reconstruct to the same text.
- The canonical question is embedded with the local E5 model and queried
  against Chroma, restricted to candidate parent IDs.
- The nearest hit must be within the calibrated squared-L2 threshold in
  `answers/calibration.json`.
- The complete parent evidence is recovered from SQLite, not Chroma, so all
  tiers, footnotes and citation anchors are preserved.

The separate Groww listing lookup uses the Groww collection keyed by
`{scheme_id}-{field}`. It only serves Direct Plan Growth/Cumulative listing
facts, checks the source is a registered Groww listing for that scheme, and
uses the listing's observation/reporting date.

### 4.6 Answer generation and validation

Official evidence is not free-form generated. `app/answers/generate.py`:

1. Requires exactly one recovered evidence block.
2. Looks up the reviewed bilingual template for that block ID in
   `answers/templates.json`.
3. Verifies the template's SHA-256 against the exact source text and checks
   scheme, field, plan, URL, reporting period and effective date.
4. Sends the canonical question, the single block, and the approved English or
   Hindi sentence to Groq `qwen/qwen3.8-27b` at temperature 0.
5. Accepts the answer only if Groq returns the approved JSON **exactly** —
   same sentence and same block ID. Any drift, model failure, rate limit or
   missing credential means abstention.

Groww listing answers and reviewed-reference answers go through the same
exact-match confirmation. The model therefore acts as a strict verifier, not
an author. New financial claims require a new reviewed template before they
can be published.

### 4.7 End-to-end question sequence

```mermaid
sequenceDiagram
    autonumber
    actor U as User
    participant B as React + resolver
    participant A as FastAPI
    participant S as SQLite
    participant E as Local E5
    participant C as Chroma
    participant G as Groq
    participant O as Official source

    U->>B: “Liquid Fund का exit load क्या है?”
    B->>B: Normalise, privacy check, resolve scheme + intent
    alt unresolved / private / out of scope
        B-->>U: Local clarification or refusal (no request)
    else resolved
        B->>A: POST /api/ask (bounded fields only)
        A->>S: Pin release + read applicability metadata
        A->>S: Filter by scheme, plan, variant, period, freshness
        A->>E: Embed canonical question
        A->>C: Query candidate parents with distance threshold
        C-->>A: Parent IDs + distances
        A->>S: Recover full parent blocks and citation anchors
        A->>G: Evidence + exact approved answer
        G-->>A: Approved JSON or {}
        alt exact match
            A-->>B: status=fact/evidence_found + one source + dates
        else mismatch or provider failure
            A-->>B: insufficient_evidence or 503
        end
        B-->>U: ≤3 sentences + one official link + date footer
    end
    Note over A,O: Citations are built from stored provenance,<br/>not from model output.
```

---

## 5. Ingestion and publication architecture

```mermaid
flowchart LR
    AMFI[AMFI identity file] --> CAT[Catalogue build]
    REG[sources.json] --> CAT
    CAT --> CATJSON[reports/catalogue.json<br/>coverage.md]

    RULES[disclosure-rules.json] --> DISC[Disclosure loader]
    SRC[Registered HTTPS sources] --> DISC
    DISC --> EDB[(evidence.db<br/>source_version<br/>evidence_block<br/>disclosure_metadata)]
    DISC --> DREP[reports/disclosures.json<br/>field matrix + gaps]

    CATJSON --> IDX[Chunker + indexer]
    DREP --> IDX
    EDB --> IDX
    IDX -->|Groq groups block IDs| GROQ[Groq]
    IDX -->|pinned ONNX| E5[E5 embeddings]
    IDX --> CHROMA[(staging Chroma collection)]
    IDX --> MAN[reports/index.json]

    CHROMA --> VAL[Activation validation]
    EDB --> VAL
    VAL --> ACTIVE[(active_index pointer)]

    GROWW[Four Groww Direct Growth pages] --> GIDX[Groww listing index]
    GIDX --> GCHROMA[(Groww Chroma collection)]
    GIDX --> GPOINTER[(groww_index pointer)]

    SAFE[SEBI education + account safety pages] --> SIDX[SEBI guidance index]
    SIDX --> SCHROMA[(Guidance Chroma collection)]
    SIDX --> SPOINTER[(safety_index pointer)]

    REFRESH[Daily refresh] --> CAT
    REFRESH --> DISC
    REFRESH --> IDX
    REFRESH --> GIDX
    REFRESH --> SIDX
    REFRESH --> RELEASE[(Immutable release directory)]
    REFRESH --> PUB[(published_snapshot pointer)]
```

### 5.1 Catalogue build (Phase 1)

`python -m app.ingest.catalogue`

- Reads `sources.json` and enforces exactly four allowlisted identities with
  unique stable IDs and registered HTTPS sources.
- Extracts exact AMFI name/plan/option/ISIN rows dated on the requested
  observation date. No fuzzy matching and no unrelated schemes.
- Binds aliases, official names, AMFI codes, ISINs and name-effective dates.
- Reconciles a rebuild against the existing catalogue: a variant cannot
  silently disappear and an older observation cannot overwrite a newer one.
- Emits `reports/catalogue.json` and `reports/coverage.md`.

### 5.2 Disclosure loading (Phase 3)

`python -m app.ingest.disclosures`

- Iterates reviewed `data/disclosure-rules.json` rules.
- Fetches only registered HTTPS URLs and permitted redirect destinations, with
  a redirect limit and a 40 MB size limit.
- Extracts from a specific PDF page, HTML selector or exact CSV/XLSX header row.
- Requires scope/date anchors and exactly one attributable span; optional
  footnotes are appended.
- Rejects personal data, performance tables and spans over 4,000 characters.
- Stores `source_version` (content hash, publication/effective/reporting dates,
  last verification), `evidence_block` (text + locator) and
  `disclosure_metadata` (scope such as scheme, plan, variant, provider,
  channel, frequency, measure, authority, `verified_through`, `supersedes`).
- If a document hash changes, `verified_through` is removed until a reviewer
  binds the new `reviewed_hash`; the field must not silently remain current.
- Builds a per-scheme/per-variant field matrix and a gap report. Failures stay
  visible; they do not overwrite previously stored versions.

### 5.3 Chunking, embedding and staging index (Phase 4)

`python -m app.ingest.index`

- `eligible_sections()` re-reads each report block from SQLite and verifies
  exact text and metadata agreement. A mismatch forces a disclosure rerun.
- Eligible uses are `scheme_evidence_candidate`, `require_textual_evidence`,
  `education_only` and `consolidated_route_only`. Listings, discovery shells
  and failed extractions produce zero financial chunks.
- Groq receives numbered blocks for one scope and proposes ordered block-ID
  groups. Code validates that every ID appears exactly once in order. One
  invalid proposal triggers a retry, then deterministic one-block fallback.
- `passage_parts()` renders `passage: ` + governing context (scheme, provider,
  field, plan, option, period, dates) + source rows. Complete rows/clauses stay
  intact; oversized units are split at safe boundaries; the 512-token ceiling
  is enforced with the pinned tokenizer.
- `LocalE5`:
  - model: `intfloat/multilingual-e5-small`;
  - revision: `614241f622f53c4eeff9890bdc4f31cfecc418b3`;
  - ONNX runtime on CPU, full precision, mean pooling, unit normalisation;
  - both model files verified against pinned SHA-256 hashes;
  - no tokenizer truncation, so overflow fails instead of silently losing text.
- Each passage stores a parent ID (complete section), ordinal, block IDs,
  locator, language, scope metadata and embedding revision.
- Chroma receives a new staging collection; SQLite stores `index_chunk` and
  `chunk_parent_block`; the build fails and deletes the collection on count
  mismatch. `reports/index.json` records passages, parents, max tokens,
  fallbacks and gaps. Phase 4 does not move the active pointer.

### 5.4 Activation (Phases 5–6)

`python -m app.answers.activate`

- Reads the manifest, checks model/revision compatibility.
- Compares the Chroma collection ID set with `index_chunk` in SQLite and the
  manifest passage count.
- In an immediate transaction, creates/reuses `index_release` and sets
  `active_index` to it.

### 5.5 Groww listing evidence

`python -m app.ingest.groww`

- Fetches the four canonical registered Direct Growth listing pages.
- Parses `__NEXT_DATA__`, validates the slug, Direct plan, Growth option and
  AMFI scheme code against the catalogue.
- Extracts NAV, AUM, minimum SIP/lumpsum, category, benchmark, exit load,
  launch date, TER (with reporting date), fund managers, Riskometer, ELSS
  lock-in and the five largest disclosed holdings.
- Also emits deterministic profile, objective, fund-house, registrar,
  minimum-investment, cost, portfolio-turnover, full-holdings, manager,
  STP/SWP, NFO, document-link and registered-source records. The full current
  portfolio is recorded per holding; expense history is reduced to the latest
  observation per month.
- Requires exactly one observation date for holdings and a current TER match.
- Excludes published return tables, SIP-return tables and editorial
  pros/cons/analysis so the corpus stays factual and the product's
  no-performance boundary remains intact.
- Stores one dated record per scheme/field, additional factual records, and
  registry reviewed references in a separate Groww Chroma collection. A
  fingerprint skips an unchanged rebuild; a readback verifies documents and
  metadata before the `groww_index` pointer moves.

### 5.6 SEBI safety and education guidance

`python -m app.ingest.safety`

- Fetches the registered `education_only` sources: SEBI's “Understanding
  Mutual Funds” and “Secure Your Investment Account” pages.
- Splits page sections into short passages, keeps public safety headings such
  as “Do not share your Trading Password!”, and records public safety-video
  links.
- Stores the passages in a separate `safety-guidance-…` Chroma collection with
  source role, section, URL and check date. The collection is intentionally
  separate from scheme facts and from the official disclosure index.
- Serves the scheme-free `account_safety` and `mutual_fund_education` API
  intents. Retrieval filters on the `safety` or `education` record tag, then
  Groq confirms the reviewed bilingual answer against the selected passage.
- Excludes private data through the shared disclosure privacy filter. The
  `safety_index` pointer and fingerprint skip an unchanged rebuild.

### 5.7 Daily refresh, atomic publication and rollback (Phase 8)

`python -m app.ingest.refresh` (also installed as a macOS LaunchAgent at 07:30)

1. Acquire a non-blocking exclusive writer lock next to `SQLITE_PATH`.
2. Mark a previous `building` attempt as `published` or `interrupted`.
3. If `--rollback`, restore `previous_id` and stop.
4. Refresh the Groww listing collection and the registered SEBI guidance
   collection.
5. Discover official links and visible factsheet periods; record unreviewed
   candidates and unreadable listings as gaps.
6. Build a new dated catalogue from AMFI and reconcile it with the prior one.
7. Run disclosure extraction into a new `evidence.db` inside a new release
   directory, reusing extraction only when URL, content hash and rule hash are
   identical.
8. Update source verification dates; compare against the previous report.
   A previously verified block that disappeared, a failed source read, a newer
   unreconciled factsheet period, or any other reconciliation gap **blocks
   publication**.
9. Compute a fingerprint of catalogue, registry, rules, report, discovery and
   model IDs. If unchanged, retain the active release and finish as
   `unchanged`.
10. Chunk and embed into a new staging Chroma collection, using a model-specific
    cache for unchanged grouping proposals and vectors.
11. Run representative retrieval checks that must resolve back to the exact
    source URL and content hash.
12. Activate the collection in the staging SQLite, then atomically publish the
    release ID in the serving SQLite `published_snapshot`.
13. Keep the previous release and its Chroma collection available for
    in-flight requests and rollback.

**Release layout**

```text
.runtime/catalogue.db                    serving DB + published_snapshot
.runtime/catalogue.db.releases/
  latest-attempt.json                    last status/release ID
  <release-id>/
    attempt.json                         final status, gaps, failure reason
    discovery.json                       crawled links, hashes, latest periods
    catalogue.json                       four-scheme snapshot
    sources.json                         registry with updated checked_on
    rule-hashes.json                     extraction-rule versions
    disclosures.json                     blocks, gaps, field matrix
    evidence.db                          release-specific evidence + index tables
    coverage.json                        identity date, fields, failures, gaps
    index.json                           collection, model, tokens, cache info
  cache/                                 validated grouping + vector cache
```

Requests pin the release directory once, so a publication cannot mix evidence
from two generations. The base state (before any refresh) uses the checked-in
`reports/` and `.runtime/catalogue.db`.

---

## 6. Data architecture

### 6.1 SQLite

| Table | Purpose |
| --- | --- |
| `scheme`, `variant` | Four-scheme catalogue, AMFI codes, plans/options, ISINs, observation date. |
| `source_version` | One row per URL + content hash, with published/effective/reporting/last-verified dates. |
| `evidence_block` | Extracted text, section/page locator, scheme, unique block ID within version. |
| `disclosure_metadata` | Scope, authority, freshness, addenda and provenance used for eligibility. |
| `field_verification` | Per-scheme/variant field status: verified, officially inapplicable, or unverified with a reason. |
| `chunk_parent_block` | Ordered source blocks that make up each recoverable parent. |
| `index_chunk` | Collection/chunk/parent/token count; enforces 1–512 tokens. |
| `refresh_run`, `index_release`, `active_index` | Build status, collection/model/revision, active collection pointer. |
| `published_snapshot` | Atomic serving release pointer with previous release for rollback. |
| `groww_index` | Active Groww listing collection + fingerprint. |
| `safety_index` | Active SEBI guidance collection + fingerprint. |
| `service_count`, `retrieval_count` | Aggregate outcome counters only; no request content. |

SQLite runs in WAL mode with foreign keys enabled. The serving database and a
release `evidence.db` are deliberately separate; publication copies the
release pointer, not the evidence rows.

### 6.2 Chroma

- **Official evidence collections** (`facts-stage-…`): one per release, fixed
  size 384 vectors, metadata restricted to parent/scope/citation fields.
- **Groww listing collection** (`groww-listings-…`): one document per
  scheme/field observation plus deterministic profile, holdings, manager,
  cost-history and source records, keyed by deterministic IDs.
- **SEBI guidance collection** (`safety-guidance-…`): public education and
  account-protection passages, tagged `education` or `safety`, with their
  source URL, section and check date.
- Old collections are retained while old requests/releases may reference them.
- Chroma is queried over the private network only; it is never exposed to the
  browser.

### 6.3 Build artefacts and verification

| Path | Contents |
| --- | --- |
| `reports/catalogue.json` | Four schemes, 22 variants, aliases, sources by use, current-field gaps. |
| `reports/coverage.md` | Human-readable scheme/variant coverage matrix. |
| `reports/disclosures.json` | Evidence blocks, extraction failures, per-variant field matrix. |
| `reports/index.json` | Staged collection, model revision, passage/token counts, fallbacks, gaps. |
| `reports/phase9-live.json` | Expected vs actual bilingual evaluation replies. |
| `reports/phase9-release.md` | Release decision, accuracy, privacy and browser results. |

---

## 7. Trust, privacy and correctness invariants

1. **Four-scheme allowlist is the catalogue boundary.** Shared pages may
   supply context but cannot expand the scheme universe.
2. **Raw input never leaves the browser.** Privacy detection is local; the
   server rejects anything outside enumerated fields.
3. **SQLite is the citation authority.** Chroma only proposes candidate
   parents; text, anchors, dates and applicability are read back from SQLite.
4. **One answer uses one source.** Multiple candidate documents produce an
   abstention rather than a blended claim.
5. **Current means current.** `verified_through`, `effective_on`,
   `reporting_period`, monthly recency and reviewed document hashes are all
   enforced at answer time, not just ingestion time.
6. **Authority beats recency.** Reviewed authority, effective date and
   reporting period rank evidence; equal-authority conflicts abstain.
7. **The model cannot author financial claims.** Only reviewed bilingual
   templates bound to exact block hashes can become answers, and Groq must
   reproduce them exactly.
8. **Publication is atomic and reversible.** A release pointer moves in one
   transaction; the previous release and collection remain available.
9. **Failures stay visible.** Unreadable sources, missing prior blocks,
   unreconciled links and gaps block publication and are recorded in release
   coverage.
10. **No observability leak.** No access logs, request bodies, rejected values,
    chats, clipboard data, analytics or session replay.

### Failure behaviour

| Condition | Behaviour |
| --- | --- |
| Missing/stale current evidence | `insufficient_evidence` plus nearest reviewed official reference. |
| Wrong/missing plan or option | Local or server clarification; never return a wrong-plan value. |
| Conflicting equally authoritative disclosures | Abstain; retain the prior release. |
| Groq unavailable/rate-limited/mismatched | Abstain or `503 retrieval_unavailable`; never invent an answer. |
| Chroma unavailable | `503 retrieval_unavailable`; privacy, clarification and refusal paths still work locally. |
| Refresh fails or a source regresses | Prior release remains active; failure and gaps recorded. |
| Interrupted refresh | Next run marks the attempt `interrupted`; serving is unaffected. |
| Duplicate/concurrent refresh | Writer lock rejects the second run. |
| Private/invalid API payload | Generic 422; no echo, no persistence, aggregate counter only. |
| Future reporting period | Generic 422. |

---

## 8. Deployment architecture

### Containers

```text
Browser ── HTTP ──► app container (127.0.0.1:8000)
                       ├── FastAPI + built React SPA (same origin)
                       ├── /state/catalogue.db        (catalogue volume)
                       └── HTTP ──► chroma container  (vectors volume)
                                      pinned chromadb/chroma:1.0.20
                                      telemetry disabled
```

- The Dockerfile builds the Vite client with Node 22, then runs the Python 3.12
  app as a non-root user. The Groq key exists only in the server environment.
- Health check: `/api/catalogue` plus the private Chroma heartbeat.
- Compose exposes only loopback. `compose.ingest.yaml` adds a loopback Chroma
  port (18000) and mounts pinned E5 weights for host-side ingestion.
- The daily scheduler runs the same refresh command from the app image or the
  host virtual environment; there is no separate ingestion service.

### Configuration

| Variable | Consumer | Meaning |
| --- | --- | --- |
| `GROQ_API_KEY` | server, ingestion | Server-side generation/grouping credential. Never in the frontend. |
| `SQLITE_PATH` | server, CLIs | Serving database path (default `.runtime/catalogue.db`; container `/state/catalogue.db`). |
| `CHROMA_URL` | server, CLIs | Chroma endpoint (Compose `http://chroma:8000`; host `http://127.0.0.1:18000`). |
| `E5_MODEL_DIR` | index, retrieval | Directory containing pinned `model.onnx` and `tokenizer.json`. |
| `INDEX_MANIFEST` | activation | Manifest to activate (default `reports/index.json`). |
| `APP_URL`, `CHROME_PATH`, `CHAT_SCREENSHOT` | evaluations | Browser smoke targets and optional capture path. |

Pinned constants live in `app/runtime.py`: Groq `qwen/qwen3.8-27b`, E5
`intfloat/multilingual-e5-small` at revision
`614241f622f53c4eeff9890bdc4f31cfecc418b3`.

---

## 9. Verification and release

- **Offline tests** (`tests/`): catalogue identity/coverage, disclosure
  extraction and conflicts, chunk boundaries and 512-token limits, API
  contract and privacy, release refresh/rollback and interrupted builds,
  generation validation.
- **Retrieval calibration** (`evaluations/retrieval_calibration.py`): labelled
  English/Hindi query–passage pairs set the squared-L2 threshold in
  `answers/calibration.json`.
- **Browser checks** (`evaluations/browser_smoke.cjs`,
  `chat_phase7.cjs`, `phase9_browser.cjs`, `phase9_routing.cjs`): citation
  reachability, both languages, keyboard-only clarification, follow-ups,
  reload, 320 px layout, local routing and zero requests for private input.
- **Live Phase 9** (`evaluations/phase9.py`): paired English/Hindi API cases
  with expected scheme, variant, value, source and date.
- **Release gate:** ≥95% correct per language, zero unsupported numeric claims,
  wrong-plan values or invented links, plus privacy and failure-path checks.

**Current snapshot (10 December 2026):** 35 offline tests passed; the live
evaluation scored 40/53 English and 42/53 Hindi, all misses being abstentions;
release decision is **hold** pending the accuracy target and a public hosting
run. See [reports/phase9-release.md](reports/phase9-release.md).

---

## 10. Project-flow map

| Phase | Deliverable | Architecture location | Artifact |
| --- | --- | --- | --- |
| 1 | Dated four-scheme catalogue and coverage | `app/ingest/catalogue.py`, `sources.json` | `reports/catalogue.json`, `coverage.md` |
| 2 | Runtime, API contract, privacy boundary | `web/`, `app/api/`, `app/storage/`, Compose | Built SPA + FastAPI |
| 3 | Disclosure loader and field evidence | `app/ingest/disclosures.py`, `data/disclosure-rules.json` | `reports/disclosures.json`, evidence DB |
| 4 | Validated chunks and versioned index | `app/ingest/chunks.py`, `index.py`, `chunks.LocalE5` | Staging Chroma collection, `reports/index.json` |
| 5 | Bilingual resolution and retrieval | `web/src/resolver/`, `app/answers/retrieval.py`, calibration | Threshold + candidate retrieval |
| 6 | Validated answers, clarifications, refusals | `app/answers/generate.py`, `templates.json`, API routes | Grounded replies + citations |
| 7 | Accessible bilingual chat | `web/src/main.tsx`, `style.css` | Chat UI |
| 8 | Daily refresh, atomic activation, rollback | `app/ingest/refresh.py`, `storage/releases.py`, `ops/` | Release dirs, LaunchAgent |
| 9 | Evaluation and release | `tests/`, `evaluations/`, `reports/phase9-*` | Release decision record |

This is the whole flow: **public sources → reviewed extraction → scoped
evidence → validated chunks → one-answer retrieval → template-bound
confirmation → citation → atomic release → pinned serving**.

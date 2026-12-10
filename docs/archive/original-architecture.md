# Original architecture proposal (historical)

For the current implementation, see [arch.md](../../arch.md).

The proposed deployment has two services. The app serves the React client and FastAPI API on one origin. A private Chroma service stores searchable public evidence. A daily scheduler runs the refresh CLI from the app image with access to the same SQLite volume and Chroma service. The four names in [sources.json](sources.json) define the catalogue boundary.

```mermaid
flowchart LR
    Registry[sources.json] --> CLI[Python refresh CLI]
    Sources[Registered public disclosures] --> CLI
    CLI --> SQL[(SQLite)]
    CLI --> E5[Local multilingual E5]
    E5 --> Vectors[(Chroma)]
    CLI -->|Eligible numbered blocks| Groq[Groq]
    Browser[React and local resolver] -->|Bounded fields| API[FastAPI]
    SQL --> API
    API -->|Canonical query| E5
    API -->|Filtered search| Vectors
    API -->|Selected evidence| Groq
    Groq --> Validator[Server validation]
    Validator -->|Sentences and citation metadata| Browser
```

## Code boundaries

| Proposed location | Responsibility |
| --- | --- |
| `web/src/resolver/` | Load the four-scheme lexicon, detect identifiers locally, resolve English/Hindi and transliterations, and remember clarified choices in memory. |
| `web/src/chat/` | Render local and server replies with one shared renderer. Show up to three sentences, one validated official link, and the source-date footer. |
| `app/api/` | Validate enumerated request fields and allowed combinations. Return generic validation errors. Serve the built client and published catalogue metadata. |
| `app/ingest/` | Parse the registry, deduplicate URLs, fetch and sanitise eligible source spans, resolve applicable clauses, chunk evidence, and produce coverage reports. |
| `app/storage/` | Own SQLite transactions, migrations, source provenance, release manifests, Chroma collections, and activation or rollback. |
| `app/answers/` | Route intent, enforce freshness, rank scoped evidence, build the canonical model request, validate claims, and assemble citations. |
| `tests/` | Separate pinned disclosure fixtures and bilingual expectations from credential-dependent live checks. |

## Refresh and publication

1. Read each source's scope, crawl observation, and ingestion use. Skip duplicate URLs. Groww supplies listing context. Discover eligible disclosures through official pages and verify redirect targets before fetching them. Extract only sections attached to an approved scheme or the relevant shared service route.
2. Start with the Liquid Fund KIM and Balanced Advantage Fund summary. For the two PDFs that yielded no readable lines, try table-aware local extraction, then find an official textual equivalent. For the JavaScript downloads shell, resolve its published document links. Keep a field gap until a dated, attributable span supports it.
3. Store a document version with content hash, URL, effective date, reporting period, publication date, last successful verification and precision. Store blocks with document-version ID, page or section, field, scheme and variant applicability. Process shared guides with provider, document type and delivery channel.
4. Ask Groq to group numbered blocks. Validate the groups, reconstruct source text locally and embed with normalised multilingual E5 vectors. Store block references and filter metadata in a release-specific Chroma collection. SQLite remains the authority for citations and applicability.
5. Record the four-scheme catalogue snapshot, field matrix, embedding revision and collection name under one release ID. Validate the staged release before switching the SQLite active pointer in one transaction. Serialise refresh writers and retain old collections while requests still reference them. Rollback selects the previous healthy release.

## One question from input to citation

For “Liquid Fund का exit load क्या है?”, the browser first checks for personal identifiers, then sends a bounded request such as `{"language":"hi","scheme_id":"icici_liquid","intent":"exit_load"}`. The ID illustrates the proposed catalogue convention. Raw input stays in memory. A privacy block uses preverified SEBI safety metadata locally. An explicit ETF request gives an out-of-scope reply.

FastAPI validates the request and pins the active release. SQLite identifies the applicable version and effective addenda. The server embeds the canonical question and searches Chroma within the eligible scheme, variant and field. Retrieved block IDs must resolve to that release. For a statement question, provider and document type determine applicability. The HDFC directory can support only a verified consolidated realised-gains route.

The generator receives selected evidence from one document and returns sentence text and block IDs. The validator checks units, dates, slab boundaries, exceptions and language against the source. If all conditions fit, the API returns the verified schedule. Otherwise it refers the user to the schedule or reports the evidence gap. The API constructs the official link from stored provenance. For an undated guide, the footer uses the last successful verification of that page.

## Failure handling and operations

| Condition | Behaviour to implement and test |
| --- | --- |
| Refresh fails or publication period is stale | Preserve the last healthy release and apply freshness rules to each answer. |
| Wrong plan, missing clause, or conflicting disclosures | Ask for the missing variant or return an evidence-gap response with the nearest verified official reference. |
| Chroma or Groq unavailable | Preserve local clarification and refusal paths. Report temporary unavailability for dependent requests. Check exact model access at setup. |
| Evidence exists only on a shared listing or filter form | Record the missing dated disclosure and skip the unsupported field. |
| User submits personal data or an invalid API payload | Block locally or reject invalid bounded fields generically. Keep only aggregate counters and omit identifying data from logs. |

Follow the phase gates and bilingual release criteria in [implementation.md](implementation.md). Deployment requires persistent volumes, a server-side Groq key, and a daily scheduler invoking the same refresh command used in development.

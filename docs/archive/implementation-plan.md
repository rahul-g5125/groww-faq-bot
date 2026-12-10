# Mutual Fund Facts implementation plan (historical)

Build a standalone English–Hindi app that answers factual questions about ICICI Prudential Mutual Fund. A user should be able to ask about a scheme, resolve any ambiguity, read a short answer, and open the disclosure that supports it. Groww provides the product context. The demo uses a neutral identity, its own URL, and public official sources.

Use [sources.json](../../sources.json) as the seed registry and [the original architecture](original-architecture.md) for the proposed component boundaries. See [arch.md](../../arch.md) for the current implementation.

## Delivery sequence

| Phase | Deliverable | Depends on |
| --- | --- | --- |
| 1 | Dated catalogue, source registry, and coverage report | Four-scheme allowlist and registered sources |
| 2 | Reproducible runtime, API contract, and privacy boundary | Phase 1 identifiers and source types |
| 3 | Disclosure loader and field-specific evidence rules | Phases 1–2 |
| 4 | Validated chunks and a versioned Chroma index | Phase 3 evidence blocks |
| 5 | Bilingual intent resolution and evidence retrieval | Phase 1 catalogue, Phase 2 contract, Phase 4 index |
| 6 | Validated answers, clarifications, and refusals | Phase 5 routing and candidate selection |
| 7 | Accessible bilingual chat wired to the API | Phase 2 contract and Phase 6 responses |
| 8 | Daily refresh, atomic activation, and recovery | Phases 1–6 and durable storage |
| 9 | Evaluation, live smoke check, and standalone deployment | Phases 1–8 |

After Phase 2, the browser resolver and UI can be developed against the agreed contract while ingestion is built. Use fixtures for that work. The integrated release checks use the real API and retrieved evidence.

## Phase 1 — Establish the scheme universe

1. Load the four identities in the registry's `scheme_allowlist`. Assign stable IDs and bind each official name, verified alias, plan, option, and published code to its identity. Shared listings can update those records but cannot expand the catalogue.
2. Dispatch URLs by `ingestion_use`. Deduplicate tracking variants by canonical URL. Keep Groww pages as listing context. Start extraction with the Liquid Fund KIM and Balanced Advantage Fund scheme summary. For ELSS Tax Saver and Nifty 50 Index Fund, seek a dated textual disclosure wherever the registered PDF fails extraction.
3. Use the AMC downloads page for document discovery and AMFI's TER form to locate dated plan rows. Register and verify each resulting official document before using its contents. Track missing procedures and disclosures in the registry's verification gaps.
4. Publish a four-row coverage matrix, expanded by applicable plan and option. Store each field's status as verified, officially inapplicable, or unverified with a reason. Report catalogue coverage out of four separately from field coverage.

**Exit check.** The catalogue contains exactly the four approved identities. An unrelated ETF on a shared page is excluded. A failed fetch leaves the identity intact and records the affected evidence gap.

## Phase 2 — Define the runtime and privacy boundary

1. Scaffold React, TypeScript, Vite, and plain CSS for the client. Use FastAPI and Pydantic for the same-origin API and Python for the ingestion CLI. Configure Docker Compose with the app and ChromaDB server, plus durable storage for SQLite and Chroma. FastAPI serves the built frontend.
2. Define the SQLite records for scheme identities and variants, source versions, eligible evidence blocks, field verification, refresh runs, and the active index pointer. Keep publication, effective, reporting, and last-successfully-verified dates separate and retain date precision. Give each evidence block a stable reference within its document version.
3. Specify `POST /api/ask`. Accept only bounded fields such as language, intent, known scheme ID, plan, option, frequency, channel, document type, and a supported reporting period where needed. Reject unknown keys, invalid combinations, and free text with a generic error. The response carries `status`, `language`, `sentences[]`, exactly one `source` object, source-date metadata, and optional catalogue choices. Keep transport errors separate from chat replies.
4. Make the model key server-side and supply an environment template. At setup, verify access to Groq's exact `qwen/qwen3.8-27b` model. On failure, report the required model and credential or access issue and keep deterministic offline tests runnable. Pin and record the local `intfloat/multilingual-e5-small` revision.
5. Configure app, proxy, and validation logging to omit identifiers, request bodies, and rejected values. Retain aggregate service and quality counts only. Disable clipboard logging, session replay, persistent chats, and third-party analytics.

**Exit check.** Compose starts with durable stores. Contract tests accept a valid structured request and reject a raw question without echoing or logging it. The browser bundle contains no Groq key.

**Signed off on 8 December 2026.** All 10 tests passed. On Colima, the app and Chroma passed the Compose health check before and after both containers were recreated. The SQLite clarification counter retained its value of 1, and Chroma returned the same test document and embedding from its named volume. The deployed API returned a generic HTTP 422 for raw input. The built frontend contained no Groq credential, and the server verified generation access to the required Groq model.

## Phase 3 — Load disclosures and establish which evidence governs

1. Fetch registered public HTTPS sources and verify each redirect destination before following it. Prefer machine-readable scheme summaries and spreadsheets, then published HTML and PDFs. Render public JavaScript pages only when necessary. Skip login shells, screenshots, snippets, blogs, social content, and pages without usable evidence.
2. Extract numbered source blocks with document version, scheme and variant, section or page, headers, units, row labels, footnotes, and dates. Preserve table relationships so a number can be traced back to its row and exceptions. Filter contact details and personal examples before persistence, embedding, or Groq transmission. Exclude performance tables from factual retrieval while retaining the factsheet URL for referrals.
3. Implement the following selection and freshness rules. Record each rule's authority and publication cadence so the same checks run at refresh and at answer time.

| Field or intent | Evidence and decision rule |
| --- | --- |
| TER | Prefer the latest applicable dated AMC or AMFI TER row for the exact plan. Distinguish total from base TER. Check the publication calendar before calling a rate current. If currency is uncertain, label a supported prior rate as historical or abstain. |
| Exit load, minimum SIP, ELSS lock-in | Resolve the operative SID, KIM, or summary and effective addenda. Preserve slabs, allotment conditions, frequency, instalment count, route, and exceptions. Verify the SIP purchase route for the selected plan. |
| Scheme Riskometer and benchmark | Use the applicable dated disclosure or benchmark notice. Distinguish scheme risk from benchmark risk and primary from additional benchmarks. Require a textual official risk label. Verify the reporting period even when a monthly URL still opens. |
| Statements | Verify public steps for account, realised capital-gains, and ELSS tax statements by provider, investor type, and delivery method. Name an AMC alternative when the requested Groww route is undocumented. Describe registered-email delivery explicitly. |
| General education and safety | Verify the applicable SEBI education and account-safety pages. Package the safety reference and its verification date with the client so a privacy refusal works locally. |

4. For a general consolidated realised-gains request, verify the specific consolidated route from the HDFC service directory to CAMS. Scope that directory's evidence to the consolidated route. Keep registrar pages outside the retrieval index. Verify an ICICI-specific procedure against a public guide applicable to ICICI investors.
5. Apply an addendum only from its effective date and only to the clause it changes. Abstain on unresolved conflicts between equally authoritative, equally dated sources. Populate the Phase 1 field matrix with provenance or the reason evidence is missing.

**Exit check.** Inspect representative source rows against their extracted blocks, including a tiered exit load, a plan-specific TER, and an amended term. A reviewer can open the cited page or section and recover the qualifiers. A missing SIP amount stays unverified unless a disclosure establishes inapplicability.

## Phase 4 — Chunk and embed verified evidence

Use **structure-aware semantic chunking**. The retrieval unit is the smallest passage that supports one answer with its conditions intact. A TER value needs its plan, date and column label. A tiered exit load may need an entire table. The 512-token embedding limit is a ceiling. A complete one-row fact can be much shorter.

### Choose the unit from the registry

Dispatch on `ingestion_use` before calling the chunker. Apply the four-scheme allowlist and the Phase 3 privacy and performance filters first.

| Registry use | Chunking decision |
| --- | --- |
| `listing_context`, `skip_duplicate` | Groww listings supply catalogue context only. Resolve tracking URLs to the canonical listing. Both paths produce zero evidence chunks. |
| `disclosure_discovery` | Use the four AMC factsheet landing pages and the AMC downloads shell to locate disclosures. Chunk the registered, verified target document. Navigation labels and download menus produce zero chunks. |
| `dated_row_discovery` | From the AMFI TER form, resolve the dated disclosure. Create one unit per scheme, plan, applicable option and observation date. When Direct and Regular are adjacent columns, pair each value with its own column heading, unit, date and applicable notes. Preserve the distinction between total and base TER. |
| `scheme_evidence_candidate` | In the Liquid Fund KIM, group each operative clause or schedule with its heading, qualifying text and exceptions. In the Balanced Advantage summary, use the labelled field as the boundary. Keep all clauses of a tiered exit load together. Give a benchmark name and a dated scheme Riskometer label separate units. |
| `require_textual_evidence` | The ELSS and Nifty 50 Index Fund PDFs returned zero readable lines in the registry check. Try table-aware local extraction and verify reading order, labels and footnotes against the page. If that fails, seek a dated official textual equivalent. Leave the field unverified until usable text exists. |
| `consolidated_route_only` | Extract the HDFC directory entry for the consolidated realised-gains route with its heading and destination. Keep a procedure's published steps in order with any eligibility and delivery conditions. Exclude adjacent HDFC account services. Index this once under provider and document type for shared use. |
| `education_only` | Select a SEBI topic heading and its explanatory passage for education intents. Keep education evidence outside scheme-field searches. Store the verified reference separately for templated replies that need only a citation. |

### Build and validate each chunk

1. **Extract numbered blocks.** Within one document version, identify headings, paragraphs, list items, table rows and footnotes in reading order. Record page or section anchors. Bind each fact to its governing headers, dates and notes before grouping. A page break inside a table is a continuation when the columns and heading match. Keep an addendum in its own version and link it to the clause it supersedes.
2. **Choose boundaries.** Give Groq's `qwen/qwen3.8-27b` the eligible blocks of one section and request ordered groups of block IDs. Permit grouping only within one scheme or shared procedure, field, applicable variant and period. Materialise the passage from the referenced source text in code. Check that the IDs exist, cover every eligible body block exactly once in order, and retain required context. Retry an invalid proposal once, then group deterministically at verified clause, row or procedure boundaries and record the fallback.
3. **Fit the embedding budget.** Count the final input with the pinned `intfloat/multilingual-e5-small` tokenizer, including `passage: `, headings and special tokens. For inputs above 512 tokens, split at complete clauses, rows or steps. Repeat only the context governing each part, such as table headers, units and shared exceptions. Use zero sliding-window overlap. Give split parts the same parent ID and an ordinal. On a retrieval hit for one slab or step, load the complete parent evidence from SQLite before composing an answer. If even one row with its conditions cannot fit safely, flag the field for review and exclude the incomplete evidence.
4. **Preserve provenance.** Store ordered block IDs, parent membership and page or section anchors in SQLite. Key Chroma entries by document version and block membership. Attach source ID, scheme or provider, field or procedure type, applicable variant, language, relevant dates and embedding revision. Embed verified text in its published language and normalise the vector. Use `query: ` for canonical English or Hindi questions. Rebuild the collection when the embedding model changes.

**Exit check.** Use a Liquid Fund KIM schedule and a Balanced Advantage summary field to reconstruct the indexed text against the cited pages. Exercise a table split across pages, a shared footnote, two plan columns, an oversized schedule and an invalid model grouping. Assert the 512-token limit for every passage. A hit on one tier must recover every governing tier and exception. Groww duplicates, discovery shells and PDFs with failed extraction must yield zero financial evidence chunks.

**Verified on 8 December 2026.** The live staging build produced eight normalised 384-dimensional E5 vectors from nine source blocks. The SEBI safety reference stays local. The longest passage used 197 tokens, and Groq returned valid block groups throughout. Filtered English and Hindi queries recovered the complete Balanced Advantage exit-load schedule on page 1 and the Liquid Fund KIM schedule and exception on page 4. The [staging manifest](reports/index.json) identifies the collection and model revision.

## Phase 5 — Resolve the question and retrieve one supporting document

1. Generate the browser lexicon from the published catalogue. Cover official names, aliases, Hindi spellings, transliterations, and abbreviations such as “SIP kitne se shuru hoti hai?” Keep resolved scheme, variant, and topic in browser memory for follow-ups.
2. Before submission, normalise Devanagari digits, whitespace, and common separators. Detect PAN, Aadhaar, account and folio numbers, OTPs, email addresses, and phone numbers in typed or pasted input. Discard blocked text without echoing it. Use context to allow “₹500 SIP” and “Nifty 500”.
3. Detect advice and performance before factual keywords, while preserving the procedural intent of “capital-gains statement”. Clarify unresolved phrases locally. For “ICICI Nifty 50 fees?”, ask whether the user means the supported Nifty 50 Index Fund. Route explicit ETF requests to an out-of-scope reply. Ask Direct or Regular only when the resolved scheme and field require it. Send only resolved bounded fields.
4. Revalidate fields on the server, build the canonical question, and filter candidates to the active version, scheme, field, and applicable variant before ranking. Admit scheme-wide evidence only for verified plan-independent fields. Filter procedures by document type, provider, and applicable route. For dated questions, select evidence applicable to the requested period.
5. Rank a small candidate set by field authority, effective date, and relevance. Calibrate rejection thresholds on labelled English and Hindi queries and reserve separate cases for release evaluation. Select one document supporting the whole reply. Ask which part to answer first when a multi-part question requires different sources.

**Exit check.** Inspect browser network traffic using fictional inputs. A valid question submits only bounded fields, blocked input causes no request, and unknown phrasing prompts a local clarification. Retrieval tests distinguish the index fund from the ETF, reject a wrong-plan TER row, and resolve “And its exit load?” against the selected scheme.

**Checked on 9 December 2026.** Six labelled query–passage pairs established an initial squared-distance cutoff of 0.3696. A Chrome network check confirmed local privacy and ambiguity handling and bounded follow-up requests. Wrong-plan and undated requests for the historical TER row abstained. Release accuracy remains a Phase 9 measurement.

## Phase 6 — Generate, validate, and cite the answer

1. Send the canonical question, resolved context, and selected evidence to `qwen/qwen3.8-27b`. Treat disclosure text as data. Request up to three plain-text sentences in the selected language with supporting block IDs. Use source-backed templates for numbers and slabs.
2. Verify that every cited block belongs to the selected document and supports all quantities, units, dates, qualifiers, exceptions, and negations. Check Hindi output against the same evidence. If a tiered exit load cannot fit faithfully, state that it has multiple tiers and link to the schedule. If validation fails, name the unverified fact and link to the nearest relevant official disclosure.
3. Implement explicit routes for advice, performance, statement help, missing evidence, and clarification. Use the PRD's Hindi advice wording and the SEBI education reference. For performance, clarify the scheme if needed, then link its official factsheet without displaying return figures or rankings. Handle requests for transactions, portfolio analysis, forecasts, personal tax calculations, account lookup, or uploads with an in-scope explanation and applicable official reference.
4. Construct one official source link from verified metadata, ideally anchored to the supporting PDF page or section. Render the literal footer prefix `Last updated from sources: ` in both languages. Use the fact's effective or reporting date at its published precision. For undated guides use `publication date unavailable (checked DD Mon YYYY)` with the last successful check of that page. For refusals, use the linked reference's date. Share this rendering contract with local replies.

**Exit check.** Every chat outcome, including local clarification and privacy refusal, renders at most three sentences, one official link, and the footer. Tests reject invented links and unsupported numbers, preserve material Hindi qualifiers, and verify that starting a chat or failing a fetch cannot advance the date.

**Checked on 9 December 2026.** The active local index and Groq served a dated English Liquid Fund risk label and a Hindi Direct-plan TER reply. Each reply linked to its supporting PDF page. Offline tests covered changed evidence, wrong block IDs, unsupported quantities, invented links and missing Hindi qualifiers. Current fields and statement routes without sufficient evidence still abstain.

## Phase 7 — Deliver the bilingual chat experience

1. Build one responsive column with language switch, input, send button, and a nearby prompt to omit personal details. Use the exact English and Hindi welcome text, three examples, and facts-only notice from PRD section 2. Preserve official scheme names.
2. Wire example taps, typed questions, clarification choices, and follow-ups through the normal resolver and API flow. Render plain text and the one approved source link. Keep chat state in browser memory and clear it on reload. Keep financial actions and account-specific steps on the official service.
3. Provide visible keyboard focus, accessible control labels, screen-reader announcements for answers and clarifications, a Devanagari-capable font stack, and readable source titles on narrow screens.

**Exit check.** Run all six example/language combinations through the UI. Complete a clarification and follow-up with only the keyboard. Inspect Hindi text and long source titles on a mobile viewport and confirm each link opens the evidence used.

**Phase 7 verification.** A live Chrome check exercised all three examples in each language through the resolver and API. At 320 CSS pixels, Hindi text and the long-title citation test wrapped within the viewport. Keyboard-only scheme and plan clarification preserved the scheme for a follow-up. Reload cleared the conversation. The three distinct citation destinations returned successful responses. The examples report the available evidence status.

## Phase 8 — Refresh daily and recover safely

1. Expose one refresh CLI for local use and the daily host or platform scheduler. Check listings, notices, addenda, and newer issues even when existing URLs still respond. Use content hashes and stable IDs to reprocess changes. Advance a page's last-verified date only after successful verification.
2. Stage the catalogue, evidence, field report, and Chroma collection under one version. Serialise competing refreshes. Before promotion, validate reconciliation, block-to-source references, index completeness, and representative queries. An unexplained disappearance or unreadable source list prevents promotion.
3. Activate the fully built version with a single SQLite pointer update in a transaction. Pin each request to the version it read. Keep the previous healthy version available for rollback. On partial failure, record affected sources and continue to enforce field freshness against the last healthy version.

**Exit check.** Exercise a failed crawl, duplicate refresh, interrupted build, stale monthly issue, and rollback. No reader sees mixed versions. A failed run preserves prior records, exposes the failure in the coverage report, and cannot make a stale TER appear current.

**Phase 8 verification, 9 December 2026.** All 31 automated tests passed, including failed crawls, concurrent refreshes, interrupted builds, stale monthly disclosures, promotion and rollback. The host scheduler is configured for 07:30 local time daily. Its live refresh observed all four schemes and 22 variants in the 8 December AMFI data. The ICICI downloads page returned HTTP 404, the AMFI TER page supplied no readable list, and newly discovered documents still required reconciliation. The refresh recorded these issues and kept the previous collection active. A live retrieval check against that collection found the March 2026 TER disclosure for a dated query and abstained on the current TER query.

## Phase 9 — Evaluate and release

| Release check | Acceptance evidence |
| --- | --- |
| Catalogue | Dated reconciled numerator and denominator, category totals, scheme-level field statuses, source failures, and unresolved classifications. A claim of full coverage requires all four allowlisted schemes. |
| Factual accuracy | Manually reviewed paired English/Hindi cases cover every supported field, category, statement type, and all four schemes, with an explicit ETF request as an out-of-scope case. Save expected scheme, variant, field value, source, date, and outcome. Require at least 95% correct in each language, counting abstentions on answerable questions as misses. Require zero unsupported numeric claims, wrong-plan values, or invented links. |
| Dates and conditions | Use the PRD's May 2026 ELSS fixture for a dated question. Separately test present-tense lookup, future and superseded addenda, image-only risk labels, tiered exit loads, and conflicts. |
| Privacy and routing | Test every prohibited identifier with fictional pasted and Hindi-digit variants. Verify zero raw-question transmission or persistence, zero body logging, and zero Groq calls for blocked input. Exercise advice, returns, comparisons, statement navigation, and generic invalid-API errors. |
| Failure and UX | Exercise unavailable Groq and Chroma, failed refresh, and recovery. Check truthful user-facing outcomes, both languages, mobile layout, keyboard navigation, and citation landing pages. |

Package Compose, the environment template, a short README, and exact setup, run, refresh, evaluation, and rollback commands. Keep deterministic fixtures separate from live data. Deploy at the standalone URL and run a live browser-to-API smoke check through Chroma and Groq in each language when credentials and network access are available. Include a verified capital-gains statement route. Record snapshot date, scheme counts, verified fields, source failures, test outcomes, and any specific blocked live checks in the release report.

**Phase 9 evaluation record, 10 December 2026.** See [release evaluation](reports/phase9-release.md) for the bilingual acceptance results, privacy checks, citation reachability, and deployment status.

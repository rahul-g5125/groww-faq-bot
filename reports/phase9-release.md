# Phase 9 release evaluation · 10 December 2026

**Decision: hold public release.** The localhost app passed the four-scheme citation check. The broader live evaluation missed the 95% target in both languages. A public hosting project and standalone URL have not been specified.

## Groq answers and citations

| Direct Growth scheme | English passes | Hindi passes | Groww destination |
| --- | ---: | ---: | --- |
| ELSS Tax Saver (including the historical AMC case) | 12/14 | 13/14 | HTTP 200 |
| Liquid | 9/12 | 8/12 | HTTP 200 |
| Balanced Advantage | 9/12 | 7/12 | HTTP 200 |
| Nifty 50 Index | 7/12 | 11/12 | HTTP 200 |
| Shared statement cases | 3/3 | 3/3 | CAMS responded in the browser check but returned HTTP 500 to the independent HTTP client |
| Overall | 40/53 (75.5%) | 42/53 (79.2%) | Target ≥95% per language |

The 53 paired cases comprise 49 Groww fields, the May 2026 AMC ELSS fixture, the CAMS realised-gains route and two expected abstentions (account and ELSS tax statements). All 24 misses were abstentions on answerable questions. Actual answers matched the checked field values, dates and source URLs when returned. The expected values for Groww use a fresh fetch with the same extraction code as ingestion. The Chrome NAV test uses four independently specified amounts. The Hindi score checks values and source attribution and does not measure translation quality.

The initial run scored 4/53 per language. A live diagnostic observed HTTP 429 from Groq. Bounded retries improved the repeat score, but the app's abstentions do not distinguish every provider error from model output rejected by the validator. The browser's May fixture and present-day lookups should use different evidence dates. The API passed the May fixture in both languages using the verified PDF on page 22.

[Expected and actual replies](phase9-live.json) · [Dated expectations](../evaluations/fixtures/phase9-2026-12-10.json)

## Catalogue and operational checks

AMFI identities covered 4/4 schemes and 22 variants. The serving base catalogue is dated 7 December 2026. A staged refresh observed identities dated 9 December. Equity ELSS, debt liquid, hybrid balanced advantage and Nifty 50 index each have one scheme. In this order their variant counts are 4, 8, 6 and 4. No scheme classification is pending. Direct Growth listing coverage is 13, 12, 12 and 12 fields respectively. The base catalogue separately reports 0/6 current official fields for each scheme. The failed official refresh retained its previous release after an AMC 404, an unreadable AMFI fee index, unreconciled PDF links and periods, and a historical PDF timeout. The old HDFC statement guide returned HTTP 403.

35 offline tests passed, covering conflict and plan handling, future and superseded addenda, image-only risk labels, API validation, Chroma outage and recovery, Groq failure, refresh interruption and rollback. The frontend build and Compose config validation passed. The browser exercised both languages at a 320-pixel viewport, a long citation, keyboard-only clarification, follow-ups and reload. A separate browser test observed zero network requests for 13 fictional identifier inputs, an ETF query and a comparison. Live API checks refused advice and performance, abstained for an unsupported Regular Plan NAV and rejected a future reporting period.

The public deployment and public-host browser smoke remain outstanding. The local run used the native app with Docker-hosted Chroma. Compose configuration validation alone does not verify a fresh production deployment. Re-run both languages on the intended host before sign-off.

The dedicated NAV browser check passed all eight scheme/language combinations, including the exact reporting date, value and rendered link. The broader historical TER browser smoke did not finish its final sequence before the browser context closed. That smoke remains open alongside the overall accuracy gate.

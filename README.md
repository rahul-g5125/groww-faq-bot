# Mutual Fund Facts Assistant

**Explore mutual fund facts in English and Hindi—with source links you can check.**

Mutual Fund Facts Assistant helps users understand published information about
four ICICI Prudential mutual fund schemes. Ask about fees, lock-in periods,
holdings, Groww ratings, or stamp duty, and get an answer grounded in the
available evidence rather than a recommendation to buy or sell.

The app combines a responsive chat interface with a source-controlled retrieval
pipeline. Answers include their source and reporting or verification date, making
it easier to distinguish a dated observation from a current fact.

## A look at the app

### A simple place to start

Choose English or Hindi, explore scheme categories, or select one of the six
sample questions. The welcome screen brings common questions and the chat
composer together in a clean, responsive workspace.

![Desktop welcome screen with language controls, scheme categories, and six sample questions.](docs/images/welcome-desktop.png)

### Answers with evidence

Each answer card displays the response, a link to the cited source, and its
source date. A Copy button makes it easy to reuse the answer, while follow-up
questions can continue the current scheme context.

![A factual answer with its source link, date, and Copy button.](docs/images/factual-answer.png)

### English and Hindi, on desktop and mobile

The language toggle changes the interface and requested answer language.
On smaller screens, the layout adapts to touch interaction with a bottom
composer and readable answer cards. Some source-derived names and descriptions
remain in their published language.

![Mobile Hindi interface showing a scheme question and its cited answer.](docs/images/hindi-mobile.png)

### Facts-first conversations

Investment-advice requests receive a neutral response rather than a buy/sell
recommendation. Personal-information checks run in the browser: detected
sensitive input is discarded before transmission, and a warning appears above
the composer.

![An amber privacy warning above the composer, with no sensitive input displayed.](docs/images/privacy-warning.png)

## What you can ask

| Topic                      | Available information                                                                       |
| -------------------------- | ------------------------------------------------------------------------------------------- |
| Scheme basics              | Category, benchmark, NAV, fund size, launch date, and fund managers                         |
| Costs and investment terms | Expense ratio, exit load, lock-in, minimum investments, and stamp duty                      |
| Portfolio facts            | Top holdings, sector allocation, and portfolio turnover                                     |
| Additional Groww details   | Rating, fund house, registrar, document links, STP/SWP details, and selected published FAQs |
| Investor guidance          | Mutual fund basics and account-safety guidance from SEBI                                    |
| Statements                 | Supported public statement instructions and source references                               |

Coverage depends on the scheme, plan, reporting period, and records in the
active collection. Groww listing answers describe the registered **Direct
Growth** listings. When evidence is missing or cannot be confirmed, the app
reports that gap instead of filling it with an unsupported answer.

### Supported schemes

- ICICI Prudential ELSS Tax Saver Fund
- ICICI Prudential Liquid Fund
- ICICI Prudential Balanced Advantage Fund
- ICICI Prudential Nifty 50 Index Fund

### Try these questions

- What is the lock-in for ICICI Prudential ELSS Tax Saver Fund?
- What is the exit load for ICICI Prudential Liquid Fund?
- What is the Groww rating for ICICI Prudential Balanced Advantage Fund?
- What is the sector allocation of ICICI Prudential Nifty 50 Index Fund?
- What is the stamp duty on ICICI Prudential Liquid Fund?
- How do I get my mutual fund capital-gains statement?

The app is facts-only: it does not provide personalised investment advice,
execute transactions, or calculate and compare returns.

## How it works

1. **Ask a question.** The browser checks for personal information and resolves
   the question into a supported topic, scheme, and optional plan or period.
   Ambiguous questions prompt clarification.
2. **Send bounded fields.** The API receives structured fields—not the raw
   chat text. For example, a stamp-duty question becomes a `groww_fact`
   request with the `stamp_duty` topic.
3. **Retrieve applicable evidence.** FastAPI selects the matching Groww,
   official-disclosure, or SEBI-guidance record. Vercel uses a packaged snapshot
   of the published evidence; local ingestion uses Chroma and SQLite.
4. **Confirm the answer.** Groq receives the selected passage and approved
   wording. The backend accepts only the expected answer and evidence IDs.
   Groq does not browse the web.
5. **Show the source.** The interface displays the answer, citation, and date,
   or an evidence-gap response if confirmation fails.

Public data enters the index through ingestion and refresh jobs using the
registered sources in [`sources.json`](sources.json), rather than live browsing
during each chat request.

## Architecture at a glance

```mermaid
flowchart TD
    User[User question] --> UI[React UI and local resolver]
    UI -->|Bounded fields| API[FastAPI on Vercel]
    API --> Bundle[Published evidence snapshot]
    Bundle --> Confirm[Groq answer confirmation]
    Confirm --> API
    API -->|Answer, source and date| UI

    Sources[Registered Groww, AMC, AMFI and SEBI sources] --> Ingest[Ingestion and refresh jobs]
    Ingest --> E5[Local multilingual E5 embeddings]
    E5 --> Chroma[(Local Chroma and SQLite)]
    Chroma --> Export[Export and redeploy]
    Export --> Bundle
```

The frontend and Python backend both run on Vercel. Published public evidence is
bundled with the deployment; SQLite is restored into temporary per-instance
storage. Exact-key and metadata-filtered retrieval replace live vector search
in this mode. Groq confirmation and source attribution remain in place.

Chroma and E5 run during local ingestion, not on Vercel. New source data becomes
available online only after exporting and redeploying the snapshot.

| Layer               | Technology                                               |
| ------------------- | -------------------------------------------------------- |
| Interface           | React, TypeScript, Vite, responsive CSS                  |
| API                 | Python, FastAPI, Pydantic                                |
| Evidence storage    | Bundled snapshot on Vercel; Chroma and SQLite locally     |
| Embeddings          | Local multilingual E5 via ONNX during ingestion/export   |
| Answer confirmation | Groq                                                     |
| Deployment          | Vercel frontend and Python serverless backend           |

For detailed routing, evidence checks, and refresh behaviour, see
[`architecture.md`](architecture.md).

## Run locally

Use **Python 3.12**, **Node.js 22**, and **Docker Compose v2**.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-index.lock
npm ci --prefix web
npm run build
docker compose -f compose.yaml -f compose.ingest.yaml up -d chroma
```

Before starting the API:

- Export `GROQ_API_KEY` in the server shell. The native server does not
  automatically load `.env`; Docker Compose reads it.
- Install the pinned E5 model assets and populate the evidence collections.
  The [archived setup notes](docs/archive/phasewise-implementation.md#phase-4-staging-index)
  include model-download and index setup commands.
- Keep ingestion and serving connected to the same SQLite database and Chroma
  instance. Host-side and container-side SQLite databases are separate.

```sh
.venv/bin/python -m app.serve
```

Open **http://localhost:8000**. A fresh checkout does not include the active
database, embedding weights, or Chroma volumes; it needs ingestion before
Chroma-backed queries can be answered. To use the packaged evidence instead,
run `EVIDENCE_MODE=bundle .venv/bin/python -m app.serve`; this mode needs
`GROQ_API_KEY` but no Chroma service or model weights.

### Checks

```sh
npm run build
.venv/bin/python -m unittest discover -s tests
```

## Deploy

Import the repository into Vercel with the **repository root** as the Root
Directory. The checked-in `vercel.json` configures the build and output.

Set **`GROQ_API_KEY`** as a server-side environment variable on Vercel.
No `BACKEND_URL` is required. See the [deployment guide](docs/DEPLOYMENT.md)
for snapshot updates, limitations, and verification steps.

## Project structure

```text
web/             React interface and local question resolver
app/             Python API, retrieval, ingestion, and storage
api/             Vercel Python entry point
data/            Public evidence snapshot, identity extracts and disclosure rules
reports/         Catalogue and evidence reports
tests/           Automated backend and serverless checks
evaluations/     Retrieval and browser evaluation scripts
ops/             Scheduled refresh and serverless export tooling
docs/            Deployment guide, screenshot guide, and archived plans
sources.json     Registered public sources
architecture.md  Detailed architecture
```

Secrets, dependencies, generated frontend builds, and local runtime data are
excluded from Git. Conversation state stays in memory for the current page;
reloading clears the chat.

For the **phasewise implementation**, visit [`docs/archive/`](docs/archive/),
including the [implementation notes](docs/archive/phasewise-implementation.md)
and [original plan](docs/archive/implementation-plan.md).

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

SCREENSHOT 1: Add docs/images/welcome-desktop.png, then uncomment:
![Desktop welcome screen with language controls, scheme categories, and six sample questions.](docs/images/welcome-desktop.png)

### Answers with evidence

Each answer card displays the response, a link to the cited source, and its
source date. A Copy button makes it easy to reuse the answer, while follow-up
questions can continue the current scheme context.

SCREENSHOT 2: Add docs/images/factual-answer.png, then uncomment:
![A factual answer with its source link, date, and Copy button.](docs/images/factual-answer.png)

### English and Hindi, on desktop and mobile

The language toggle changes the interface and requested answer language.
On smaller screens, the layout adapts to touch interaction with a bottom
composer and readable answer cards. Some source-derived names and descriptions
remain in their published language.

SCREENSHOT 3: Add docs/images/hindi-mobile.png, then uncomment:
![Mobile Hindi interface showing a scheme question and its cited answer.](docs/images/hindi-mobile.png)

### Facts-first conversations

Investment-advice requests receive a neutral response rather than a buy/sell
recommendation. Personal-information checks run in the browser: detected
sensitive input is discarded before transmission, and a warning appears above
the composer.

SCREENSHOT 4 (optional): Add docs/images/privacy-warning.png, then uncomment:
![An amber privacy warning above the composer, with no sensitive input displayed.](docs/images/privacy-warning.png)

See the [screenshot guide](docs/images/README.md) for exactly what to capture
and where to place each image.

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
3. **Retrieve applicable evidence.** FastAPI routes the request to the active
   Groww, official-disclosure, or SEBI-guidance collection. SQLite tracks
   catalogue metadata and active collection/release pointers.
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
    UI -->|Bounded fields| Proxy[Vercel API proxy]
    Proxy --> API[FastAPI on persistent backend]
    API <--> SQL[(SQLite: catalogue and active pointers)]
    API --> Chroma[(Chroma: indexed public evidence)]
    Chroma --> Confirm[Groq answer confirmation]
    Confirm --> API
    API -->|Answer, source and date| UI

    Sources[Registered Groww, AMC, AMFI and SEBI sources] --> Ingest[Ingestion and refresh jobs]
    Ingest --> E5[Local multilingual E5 embeddings]
    E5 --> Chroma
    Ingest --> SQL
```

Locally, FastAPI serves the frontend and API on one origin. In the Vercel
deployment, the frontend and proxy functions run on Vercel, while the Python
service, SQLite, Chroma, and embedding assets remain on a persistent backend
host.

| Layer               | Technology                                               |
| ------------------- | -------------------------------------------------------- |
| Interface           | React, TypeScript, Vite, responsive CSS                  |
| API                 | Python, FastAPI, Pydantic                                |
| Evidence storage    | Chroma and SQLite                                        |
| Embeddings          | Local multilingual E5 via ONNX                           |
| Answer confirmation | Groq                                                     |
| Deployment          | Vercel frontend/proxy; Docker-capable persistent backend |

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
current-fact queries can be answered.

### Checks

```sh
npm run build
npm run test:proxy
.venv/bin/python -m unittest discover -s tests
```

## Deploy

Import the repository into Vercel with the **repository root** as the Root
Directory. The checked-in `vercel.json` configures the build and output.

Set **`BACKEND_URL`** on Vercel to the HTTPS origin of your hosted FastAPI
service. Keep **`GROQ_API_KEY`** on the backend only.

**Vercel alone does not host the persistent Python/Chroma backend.** See the
[deployment guide](docs/DEPLOYMENT.md) for prerequisites and verification steps.

## Project structure

```text
web/             React interface and local question resolver
app/             Python API, retrieval, ingestion, and storage
api/             Vercel API endpoints
server/          Shared Vercel-to-backend proxy
data/            Identity extracts and disclosure rules
reports/         Catalogue and evidence reports
tests/           Automated backend and proxy checks
evaluations/     Retrieval and browser evaluation scripts
ops/             Scheduled refresh tooling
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

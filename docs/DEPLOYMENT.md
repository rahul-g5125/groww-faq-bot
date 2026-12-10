# Deploying the app

## Architecture

Vercel hosts the React UI and the same-origin `/api/ask` and `/api/catalogue`
proxy functions. A separate persistent host runs FastAPI, SQLite, Chroma,
the pinned local E5 model and scheduled ingestion. A Vercel deployment alone
cannot run the current persistent backend.

## Backend prerequisite

Deploy the provided Docker Compose stack on a persistent Docker host. Set
`GROQ_API_KEY` in its environment. Keep the SQLite `catalogue` and Chroma
`vectors` volumes. Install the E5 assets and perform ingestion as described in
the README before sending traffic. Put an HTTPS reverse proxy in front of
port 8000; expose only FastAPI, not Chroma. Keep request bodies and access logs
disabled. Local `.runtime` files and Docker volumes are not included in Git.

Check the hosted `/api/catalogue` and a POST to `/api/ask` before deployment.
An empty index cannot answer current facts.

## Vercel

1. Import the GitHub repository.
2. Keep **Root Directory** at the repository root, not `web`.
3. Use Node 22 and the checked-in `vercel.json` settings:
   install `npm ci --prefix web`, build `npm run build`, output `web/dist`.
4. Add the server-side environment variable
   `BACKEND_URL=https://your-python-backend.example.com` for Production
   and Preview as appropriate. Use a reachable HTTPS origin; localhost is
   not reachable from Vercel.
5. Deploy, then check `/api/catalogue` and submit an example question.

Do not put `GROQ_API_KEY` into a `VITE_*` variable or into the frontend.
The proxy timeout is 110 seconds; the configured function maximum is 120 seconds.
Ensure the selected Vercel plan/runtime supports that duration.

## Local verification

```sh
npm ci --prefix web
npm run build
npm run test:proxy
.venv/bin/python -m unittest discover -s tests
```

The existing Python server continues to serve `web/dist` locally at port 8000.
To exercise the Vercel functions locally, use `vercel dev` with `BACKEND_URL`
pointing to that running Python server.

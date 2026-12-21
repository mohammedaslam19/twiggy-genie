# Genie web UI

Vite + React (plain JS). In production the Docker image builds it into `web/dist`, which FastAPI serves at `/`.

Development (FastAPI on :8000, Vite proxies `/api` and `/mcp` to it):

    npm install
    npm run dev

# Contributing

Issues and pull requests are welcome.

## Set up

```bash
docker run -d --name pm-db -p 5432:5432 -e POSTGRES_USER=parcelmend -e POSTGRES_PASSWORD=parcelmend -e POSTGRES_DB=parcelmend_test pgvector/pgvector:pg16
cd api && uv sync && uv run pytest
uv run ruff check . && uv run mypy parcelmend
cd ../web && npm ci && npm run lint && npm run types
```

Browser tests run only inside a Linux container, never against a browser on your computer:

```bash
SESSIONS_PER_HOUR_IP=500 RUNS_PER_HOUR_IP=500 docker compose up --build --wait web
docker compose run --rm e2e
```

## Rules of the house

- Money moves only through `actions.resolve`. A limit or permission belongs in code, never only in a prompt.
- A bug fix comes with a test that fails without it.
- Never tune on the held-out cases in `api/parcelmend/evals/cases_heldout.yaml`. A checksum in the tests guards them.
- Never commit a key. `.env` is ignored by git.

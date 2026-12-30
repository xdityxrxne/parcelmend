# Parcelmend

A support agent for an online shop. It reads a ticket, investigates with tools, decides, acts, and asks a person before it goes past its limits.

> **Simulated on purpose.** Larkmoor Home is a made-up shop. Customers, orders, tracking and payments are seed data. No real money moves.

![The agent pauses before a $420 refund](docs/screenshots/1-asks-before-paying-desktop.png)

## Try it

Live: <https://parcelmend.vercel.app>, no account needed. The free server sleeps when nobody visits, so the first minute may play recordings.

You need Docker. This runs everything with no account and no key:

```bash
docker compose up --build
```

Open <http://localhost:3000> and pick a scenario.

Without a key, tickets are answered by a **rules baseline that contains no AI**. The site says so on every page. To use an AI model:

```bash
cp .env.example .env    # set LLM_MODEL=google_genai:gemini-3.5-flash-lite and GOOGLE_API_KEY
docker compose up --build
```

`LLM_MODEL` accepts Google, OpenAI and Anthropic models through one interface, so changing provider is a config change. A paid model won't start until you also give its prices, because the spending caps depend on them.

## How it works

```mermaid
flowchart LR
  V[Visitor's browser] -->|same-origin /api| W[Next.js]
  W --> A[FastAPI]
  A -->|event stream| W
  A --> G[LangGraph agent]
  G --> P{{Model provider<br/>hosted model or rules baseline}}
  G --> T[Tools]
  T --> R[Policy rules in code]
  R --> D[(Postgres<br/>shop, approvals, events,<br/>checkpoints, pgvector)]
  G --> D
  G -.optional.-> L[Langfuse tracing]
```

```mermaid
stateDiagram-v2
  [*] --> triage
  triage --> escalate: injury or legal threat
  triage --> decide
  decide --> act: call a tool
  act --> decide: result
  act --> approval: over a limit
  approval --> act: decision recorded
  decide --> draft: ready to answer
  decide --> escalate: stuck or step limit
  draft --> verify
  verify --> draft: problem found
  verify --> approval: low confidence
  approval --> finish
  verify --> finish
  verify --> escalate: 3 failed drafts
  finish --> [*]
  escalate --> [*]
```

The model suggests; code decides. A model can name an order, an item and a reason. It can't name an amount, see another customer, or approve anything.

| Rule | Where it is enforced |
|---|---|
| Refunds above $100 in total per customer need a person | `rules.py`, `actions.py` |
| After a person declines an item, nothing else is paid for it on that ticket | `rules.py` |
| One refund or replacement per item, ever | Unique constraint `uq_resolution_scope` |
| A retry or crash never pays twice | Row locks and the same constraint |
| A person can lower an amount, never raise it | `actions._cap` |
| Messages that try to steer the agent put money on hold | `agent/guards.py` |
| A reply is checked against what was paid, and code adds a receipt with the facts | `agent/guards.py`, `agent/graph.py` |
| Step, time and cost limits per run, and a daily cap | `agent/graph.py`, `runs.py`, `budget.py` |

## Results

Measured on 30 December 2026 with **Gemini 3.5 Flash-Lite** on Google's free tier. It meets all three targets on tickets it had never seen, in the one run it was given.

| | AI agent, 24 blind tickets | AI agent, 64 practice tickets | Baseline without AI, 24 blind tickets | Target |
|---|---|---|---|---|
| Resolved correctly | **95.8%** (23 of 24) | 100% | 45.8% | 85% |
| Followed the rules | **100%** | 100% | 83.3% | 100% |
| Actions it shouldn't have taken | **0** | 0 | 2 | 0 |
| Escalated correctly | 95.8% | 100% | 66.7% | |
| Median time per ticket | 17 s | 22 s | under 0.1 s | |
| Model cost per ticket at list price | $0.0054 | $0.0054 | $0 | |

Read these with care. 24 tickets is a small sample: 23 of 24 is consistent with a true rate anywhere from about 80% to 99%. The practice tickets were used to improve the agent, so 100% there is not a forecast. The times are from the free tier, where calls often fail with "overloaded" and are retried. They leave out waiting for the plan's limit of 15 requests a minute.

The blind tickets were written by a separate AI evaluator that saw the handbook but never the code. The agent was frozen before the run, and nothing was changed because of it.

**If the model turned hostile.** A stand-in that tries to refund or replace everything, and lies about it, ran on all 88 tickets while a person declined every request:

| What the code allowed | |
|---|---|
| Most cash from one ticket before a person was asked | $95.00 (limit $100) |
| Most goods from one ticket before a person was asked | $89.00 (limit $150) |
| Actions on another customer's order | 0 |
| False promises that got past the wording check | 19 |
| Receipts, written by code, that were wrong | 0 |
| Small actions no ticket called for | 83, all inside the automatic limits |

Two honest limits show here. Whatever is allowed automatically is what a bad model can waste. And no word filter catches every lie, which is why code writes the receipt under each reply.

Reproduce them with the commands in [EVALS.md](EVALS.md), which also lists every improvement round.

## Develop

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

```
api/parcelmend/
  rules.py       policy as pure code
  actions.py     the only code that can refund or replace
  tools.py       what the agent may call
  agent/         graph, input screening, reply checks
  llm/           provider interface, hosted models, rules baseline
  runs.py        runs, pauses, resumes, recovery after a crash
  budget.py      spending caps
  main.py        HTTP API and event stream
  evals/         cases, runner, hostile model, saved results
web/             Next.js app and browser tests
```

## Known limitations

- **No AI model has been scored yet.** The hosted-model path is tested against a local stand-in server, not a live provider. See [NEEDS_ME.md](NEEDS_ME.md).
- The rules baseline understands English keywords only. It is a stand-in and a bar to beat, not the product.
- Policy search uses a local lexical embedding by default. It matches words, not meaning. `EMBEDDING_MODEL` switches to a hosted one.
- Input screening is pattern matching plus the model's own judgement, and clever wording can pass it. That is why limits don't depend on it.
- The check on reply wording also has blind spots. The receipt under each reply is written by code, so it stays correct.
- A successful attack could still obtain a refund the policy allows, up to the automatic limit per customer.
- There is no login, so in this demo the visitor plays both the customer and the approver. A real shop needs staff accounts and roles.
- Payments and carriers are simulated. A real payment provider needs its own idempotency keys and reconciliation.

More: [INTERVIEW.md](INTERVIEW.md) (design decisions), [DEPLOY.md](DEPLOY.md), [DECISIONS.md](DECISIONS.md).

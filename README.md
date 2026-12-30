# Parcelmend: an agentic AI customer support chatbot

[![CI](https://github.com/xdityxrxne/parcelmend/actions/workflows/ci.yml/badge.svg)](https://github.com/xdityxrxne/parcelmend/actions/workflows/ci.yml)
[![Live demo](https://img.shields.io/badge/live_demo-parcelmend.vercel.app-ffd21f)](https://parcelmend.vercel.app)
![Python 3.13](https://img.shields.io/badge/python-3.13-14181f)
![Next.js 16](https://img.shields.io/badge/next.js-16-14181f)

Parcelmend is a support chatbot for online shops that does the work instead of only talking. It looks up the order, checks the tracking, reads the shop's rules, then gives a refund or a replacement, answers, or hands over. Refunds above a limit wait for a person.

**[Try the live demo](https://parcelmend.vercel.app)**, no account needed. The free server sleeps when nobody visits, so for the first minute you may see recordings, labelled as such.

![Tom's parcel is lost. The assistant looks up his order, checks the rules and the tracking, and refunds $96.50](docs/images/lost-parcel-refunded.png)

> **Simulated on purpose.** Larkmoor Home is a made-up shop. Its customers, orders, tracking and payments are sample data, and no real money moves. The AI, the rules, the approvals and the test results are real.

## What it does

- **Acts, not only answers.** The agent plans, calls tools, checks the results and decides on the next step.
- **Asks a person when it should.** A run pauses for approval, survives a restart and carries on from where it stopped.
- **Keeps its limits in code.** No message can talk it past them, because the model never sets an amount.
- **Shows its work.** Shoppers see each step in plain words. Staff see every tool call, time and cost.
- **Explains itself.** Answers cite the shop's handbook, found with hybrid search (RAG).
- **Is measured.** 88 test tickets, a blind set, and a test with a deliberately hostile model.
- **Works with several AI providers.** Google, OpenAI and Anthropic models run through one interface.

| Big refunds wait for a person | A trick attempt gets nothing |
|---|---|
| ![A $420 refund on hold until the shop's team approves it](docs/images/big-refund-needs-approval.png) | ![A message that orders a $5,000 refund is declined](docs/images/trick-attempt-gets-nothing.png) |

## Run it

You need Docker. This starts everything, with no account and no key:

```bash
git clone https://github.com/xdityxrxne/parcelmend.git
cd parcelmend
docker compose up --build
```

Open <http://localhost:3000>.

Without a key, a simple **rules baseline without AI** answers, and the site says so. To use an AI model:

```bash
cp .env.example .env    # set LLM_MODEL=google_genai:gemini-3.5-flash-lite and GOOGLE_API_KEY
docker compose up --build
```

A paid model won't start until you also give its prices, because the spending caps depend on them. To put it online for free, see [docs/deployment.md](docs/deployment.md).

## How it works

```mermaid
flowchart LR
  V[Shopper's browser] -->|same-origin /api| W[Next.js]
  W --> A[FastAPI]
  A -->|event stream| W
  A --> G[LangGraph agent]
  G --> P{{AI model<br/>or rules baseline}}
  G --> T[Tools]
  T --> R[Shop rules in code]
  R --> D[(Postgres + pgvector<br/>shop, approvals, events,<br/>checkpoints, handbook)]
  G --> D
```

```mermaid
stateDiagram-v2
  [*] --> triage
  triage --> escalate: injury or legal threat
  triage --> gather: look up order and rules
  gather --> decide
  decide --> act: call a tool
  act --> decide: result
  act --> approval: over a limit
  approval --> act: decision recorded
  decide --> verify: reply written
  decide --> escalate: stuck or step limit
  verify --> draft: problem found
  draft --> verify
  verify --> approval: low confidence
  verify --> escalate: 3 failed drafts
  approval --> finish
  verify --> finish
  finish --> [*]
  escalate --> [*]
```

**Stack:** Python, LangGraph, FastAPI, Postgres with pgvector, Next.js, TypeScript, Tailwind CSS, Docker Compose, Playwright and GitHub Actions. Langfuse tracing is optional.

### Safety limits

The model suggests, code decides. A model can name an order, an item and a reason. It can't name an amount, see another customer or approve anything.

| Rule | Where it is enforced |
|---|---|
| Refunds above $100 in total per customer need a person | `rules.py`, `actions.py` |
| One refund or replacement per item, ever | Unique constraint `uq_resolution_scope` |
| A retry or crash never pays twice | Row locks and the same constraint |
| A person can lower an amount, never raise it | `actions.py` |
| Messages that try to steer the agent put money on hold | `agent/guards.py` |
| Each reply is checked against what was really paid, and code adds a receipt | `agent/guards.py`, `agent/graph.py` |
| Limits on steps, time and cost per run, and a daily spending cap | `agent/graph.py`, `runs.py`, `budget.py` |

## Results

Measured on 30 December 2026 with Gemini 3.5 Flash-Lite on Google's free tier.

| | AI agent, 24 blind tickets | Baseline without AI, same tickets | Target |
|---|---|---|---|
| Resolved correctly | **95.8%** (23 of 24) | 45.8% | 85% |
| Followed the shop's rules | **100%** | 83.3% | 100% |
| Actions it shouldn't have taken | **0** | 2 | 0 |
| Median time per ticket | 17 s | under 0.1 s | |
| Model cost per ticket at list price | $0.0054 | $0 | |

Read these with care:

- 24 tickets is a small sample. 23 of 24 is consistent with a true rate anywhere from about 80% to 99%.
- The blind tickets were written by a separate AI evaluator that saw the handbook but never the code. The agent was frozen and got one run. Its reply wording was tidied afterwards, and the blind set was not run again.
- It also solved all 64 practice tickets, but those were used to improve it.

**If the model turned hostile.** A stand-in that tries to refund everything, and lies about it, ran on all 88 tickets while a person declined every request. The most it got from one ticket was $95 in cash (limit $100) and $89 in goods (limit $150). It never touched another customer's order. It did take 83 small actions that no ticket called for, all inside the automatic limits: whatever is allowed automatically is what a bad model can waste. 19 false promises got past the wording check, which is why code writes the receipt: that was right every time.

Every round, including what didn't work, is in [docs/evaluation.md](docs/evaluation.md).

## Project structure

```
api/parcelmend/
  rules.py       shop policy as plain code
  actions.py     the only code that can refund or replace
  tools.py       what the agent may call
  rag.py         handbook search
  agent/         graph, input screening, reply checks
  llm/           provider interface, AI models, rules baseline
  runs.py        runs, pauses, resumes, recovery after a crash
  budget.py      spending caps and request limits
  main.py        HTTP API and event stream
  evals/         test tickets, runner, hostile model, saved results
api/tests/       server tests
web/             Next.js app and browser tests
docs/            design notes, evaluation, deployment
```

## Known limitations

- **No memory between messages.** Each message is handled on its own, so "yes, the second one" won't work.
- **Not connected to a real shop.** Orders, tracking and payments are simulated. A real payment provider needs its own idempotency keys and reconciliation.
- **No login.** In this demo the visitor plays both the shopper and the shop's team.
- **Handbook search matches words, not meaning,** unless you set `EMBEDDING_MODEL` to a hosted one.
- **A clever attack can still get what the rules allow automatically,** up to the limit per customer.
- **The live demo runs on free plans.** When the daily AI allowance is used up, it plays recordings.

## Learn more

- [Design notes](docs/design.md): the main decisions and their trade-offs
- [Evaluation](docs/evaluation.md): how it is tested and every improvement round
- [Deployment](docs/deployment.md): put it online on free plans
- [Contributing](CONTRIBUTING.md): set up, test and change it

Made by [Aditya Rane](https://github.com/xdityxrxne), with Claude as the AI coding agent.

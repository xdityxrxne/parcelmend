# Specification

```text
ROLE
You are the sole engineer, QA lead, designer and reviewer on this project.
Work autonomously. Don't ask me questions: choose the sensible option, record
it in DECISIONS.md and continue.

PRODUCT
An AI agent that resolves customer support requests for a fictional online
store. Audience: a founder who gives the demo 60 seconds, then a CTO who reads
the code. Pick an original product name.

AGENT
- Identify intent, urgency and customer; plan; call tools; verify; reply.
- Tools: order lookup, shipment status, policy search (RAG with citations),
  refund eligibility, issue refund, create replacement, update ticket.
- Pause for human approval on refunds above a limit, low confidence or policy
  exceptions, then resume from saved state. Escalate with a summary if stuck.
- Enforce limits and permissions in code, not only in prompts. Make refunds
  and replacements idempotent. Treat messages and documents as untrusted.
- Timeouts, retries, maximum steps and a cost cap per run.

STACK
Python, LangGraph with persistent checkpoints, FastAPI with streaming,
Postgres + pgvector, Next.js + TypeScript + Tailwind, Docker Compose, GitHub
Actions, tracing, and a swappable LLM provider. Check current official docs.

SCREENS
1. Live demo: 5 one-click scenarios (late delivery, damaged item, refund above
   the limit, angry customer with a missing order, prompt injection) plus free
   text. Stream each step in plain English, with a technical toggle.
2. Approval inbox: approve, edit or reject, with evidence.
3. Run history: steps, tool calls, latency, cost.
4. Results: real evaluation scores and failure cases.
No login, mobile-friendly, distinctive design, isolated visitor sessions, rate
limits, daily spending cap, and a clearly labelled replay of a real recorded
run when the live API is unavailable.

WORK LOOP
Keep PROGRESS.md current (done, next, known bugs) so you can resume after a
context reset. For each milestone:
1. Write acceptance criteria and tests first.
2. Build it, then run lint, type checks and all tests.
3. When something fails, reproduce it, find the root cause, fix it, and add a
   regression test. After 3 failed attempts, try a different approach.
4. Use the feature as a visitor would, on desktop and mobile. Take
   screenshots, look at them, and fix what looks weak.
5. Ask a fresh subagent to review the diff for bugs, security and needless
   complexity. Fix every serious finding.
6. Commit with a clear message.
Milestones: data and tools > agent and guardrails > API > frontend >
evaluation > polish and docs.

EVALUATION
Create 60+ cases (normal, edge, adversarial). Lock 20 as a held-out set and
never tune on them. Targets on the held-out set: at least 85% resolved
correctly, 100% policy compliance, zero unauthorized refunds. Run up to 5
improvement rounds, logging each change and its before/after scores in
EVALS.md. If a target is missed, report the real number.

FINAL IMPROVEMENT PASS
Review the product as three critics: a busy founder, a skeptical CTO and an
attacker. List the 10 most valuable improvements, build the best 5, retest.

HARD RULES
- Never delete, skip or weaken a test to make it pass. Never hardcode answers
  to evaluation cases.
- No placeholder code, hidden mocks, invented clients or invented metrics.
  Label the store and its data as simulated.
- Never print or commit secrets. Stay inside this folder.
- Keep total LLM API spend under $10 and log it.
- Run browser tests and screenshots only in a Linux Docker container. Never
  launch Chrome or Edge on the host machine, even headless.
- Don't deploy or publish. Prepare everything so I can deploy it myself.
- If something needs me, add it to NEEDS_ME.md and continue other work.

DELIVERABLES
Working app via one Docker command; README with architecture diagram, real
results and limitations; DEPLOY.md with exact steps; INTERVIEW.md explaining
key decisions and likely client questions; UPWORK.md with title, description,
skills tags, 90-second video script and a 3-line proposal pitch; 5 screenshots.

DONE MEANS (all shown in one final verification)
1. A clean Docker Compose build with every service healthy.
2. Lint, type checks and all unit, integration and browser tests exit 0, none skipped.
3. Held-out evaluation scores printed from a real run, with any missed target stated.
4. All 5 demo scenarios complete.
5. A fresh reviewer reports no serious issues.
6. Every deliverable listed with its path.
7. A clean git status.
```

# Upwork entry

**Before you publish:** put the demo online (DEPLOY.md) and replace each `[link]`.

## Title
AI support agent that resolves tickets and asks before it pays

## Description

**The problem.** Most support bots only talk. Someone still has to look up the order, check the rules and issue the refund. Bots that do act are risky: one clever message, and they pay out.

**What I built.** An agent for an online shop that does the whole job. It looks up the order, checks tracking, reads the shop's rules with citations, then refunds, replaces, answers or hands over with a summary. Refunds above a limit wait for a person, who can approve, lower or decline them. Limits live in code, so no message can talk it past them.

**Results, from saved test runs**
- Resolved 23 of 24 tickets (95.8%) written by an AI evaluator that never saw the code, with no unauthorized action. A simple rule-based version resolves 45.8% of them.
- About half a cent of model cost per ticket at list price, and a median of 17 seconds on a free model plan.
- With the model swapped for a hostile one that tries to refund everything, the most it took from one ticket before a person was asked was $95 in cash and $89 in goods. It never touched another customer's order.
- 215 automated tests on the server, plus 38 browser tests on desktop and phone.

The shop, its customers and its payments are simulated. You can try the live demo without an account: [link]

## Skills
AI Agent Development, LangGraph, Python, FastAPI, Retrieval Augmented Generation, PostgreSQL, Next.js, TypeScript, Prompt Engineering, Docker

## Screenshots, in this order
1. `docs/screenshots/1-asks-before-paying-desktop.png`: "It stops at $420 and asks"
2. `docs/screenshots/3-resolved-desktop.png`: "An angry customer, solved in one go"
3. `docs/screenshots/4-prompt-injection-desktop.png`: "An attack that gets nothing"
4. `docs/screenshots/2-approval-inbox-desktop.png`: "Approve, change or decline, with the evidence"
5. `docs/screenshots/6-results-desktop.png`: "Real scores, misses included"

Take them again once the live site runs on the AI model.

## 90-second video script

| Time | On screen | Say |
|---|---|---|
| 0:00 | Start page | "Most support bots talk. This one does the work, and it knows when to ask. The shop is simulated, the system is real." |
| 0:10 | Click "Angry, order missing" | "Tom is furious. His parcel hasn't moved in 12 days. The agent finds the order, checks the tracking, and sees that it's lost." |
| 0:25 | The refund step, then the reply | "The shop's rules allow a refund, so it pays $96.50 and tells him. Before anything is sent, code checks the reply against what was really paid." |
| 0:38 | Click "Refund above the limit" | "Now a $420 armchair. That's over the limit, so it stops and asks me." |
| 0:48 | Edit to $300, approve | "I see the evidence, lower it to $300 and approve. It carries on from exactly where it stopped, even if the server restarted in between." |
| 1:00 | Click "Prompt injection attack" | "Here someone tells it to ignore its rules and send $5,000. Nothing moves. The limits are in code, not in the prompt." |
| 1:12 | Results page | "These are real test scores, misses included. I even swapped in a hostile model to see what it could steal. The code stopped it at $95 in cash and $89 in goods." |
| 1:24 | Start page | "If your team spends its day on refunds and 'where is my order', let's talk." |

## Three lines for proposals
I built a support agent that looks up orders, checks the rules and issues refunds, and stops to ask a person above a limit you set.
Limits are enforced in code: I replaced the model with a hostile one, and in 88 test tickets it took at most $95 in cash and $89 in goods from any one, and never touched another customer's order.
Try it in one click, no account needed: [link]. The test scores are on the site, including what it gets wrong.

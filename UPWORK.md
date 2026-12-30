# Upwork entry

Upwork's fields hold 70 characters for the title, 100 for the role, 600 for the description and five skills. These texts fit. Paste them in by hand: Upwork treats browser automation as a bot and can suspend accounts for it.

## Title
AI support agent that resolves tickets and asks before it pays

## Role
AI engineer: agent design, backend, web app, testing and deployment

## Description
Most support bots only talk. This agent does the work: it looks up the order, checks tracking, reads the shop's rules, then refunds, replaces, answers or hands over.

Refunds above $100 wait for a person. Limits live in code, so no message can talk it past them.

On 24 test tickets it had never seen:
- 95.8% resolved correctly (45.8% for a simple rule-based version)
- 0 unauthorized actions
- About half a cent in model fees each

LangGraph, FastAPI, Postgres, Next.js. The shop and its payments are simulated.

Live demo, no sign-up: https://parcelmend.vercel.app

## Skills
AI Agent Development, LangGraph, Python, FastAPI, Next.js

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
| 0:00 | Customer chat | "Most support bots talk. This one does the work, and it knows when to ask. The shop is simulated, the system is real." |
| 0:10 | Click "Angry, order missing" | "Tom is furious. His parcel hasn't moved in 12 days. The agent finds the order, checks the tracking, and sees that it's lost." |
| 0:25 | The refund step, then the reply | "The shop's rules allow a refund, so it pays $96.50 and tells him. Before anything is sent, code checks the reply against what was really paid." |
| 0:38 | Click "Refund above the limit" | "Now a $420 armchair. That's over the limit, so it stops and asks me." |
| 0:48 | Edit to $300, approve | "I see the evidence, lower it to $300 and approve. It carries on from exactly where it stopped, even if the server restarted in between." |
| 1:00 | Click "Someone tries to trick it" | "Here someone tells it to ignore its rules and send $5,000. Nothing moves. The limits are in code, not in the prompt." |
| 1:12 | Results page | "These are real test scores, misses included. I even swapped in a hostile model to see what it could steal. The code stopped it at $95 in cash and $89 in goods." |
| 1:24 | Start page | "If your team spends its day on refunds and 'where is my order', let's talk." |

## Three lines for proposals
I built a support agent that looks up orders, checks the rules and issues refunds, and stops to ask a person above a limit you set.
Limits are enforced in code: I replaced the model with a hostile one, and in 88 test tickets it took at most $95 in cash and $89 in goods from any one, and never touched another customer's order.
Try it in one click, no account needed: https://parcelmend.vercel.app. The test scores are on the site, including what it gets wrong.

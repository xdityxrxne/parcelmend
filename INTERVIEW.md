# Interview notes

Say it in your own words. If you can't explain an answer below without reading it, open the file it names first.

## The 30-second version
"It's a support agent that does the work, not just the talking. It looks up the order, checks tracking, reads the shop's rules, then refunds, replaces or answers. The model suggests and plain code decides, so it can't be talked into paying more than the rules allow. Anything over $100 waits for a person, and the run picks up where it stopped, even after a restart."

## Say this before they ask
- The shop, its orders and its payments are simulated.
- It is a portfolio project, not a client's system.
- If they ask how it was built, say it was built with an AI coding agent under your direction. The answers below are written so that you can own them once you understand the code.
- Say which engine is live and which scores belong to it: 95.8% on blind tickets is Gemini 3.5 Flash-Lite, 45.8% is the baseline without AI. Add that 24 tickets is a small sample.

## Design decisions

**Why LangGraph and not a simple loop?**
Pausing for a person. State is saved in Postgres after every step, so a run can wait for days and continue in a different process. A loop would need the same machinery written by hand. *(agent/graph.py)*

**What happens if the server dies right after paying?**
On restart the run continues from its last checkpoint and calls the refund tool again. The tool sees that this run already refunded that item and reports it, without paying. A database constraint backs that up. *(actions.py, test_crash_after_paying_does_not_pay_again)* The same path covers a database restart in the middle of a run.

**A resumed LangGraph node runs again from its start. How did you deal with that?**
The approval node does nothing except wait. Creating the request happens in the node before it, and is safe to repeat. After waking, the agent ignores the resume message and reads the recorded decision from the database.

**How do you stop prompt injection?**
I assume it will sometimes work. The model can't set amounts, see limits, see other customers or approve anything. Suspicious messages also put money on hold, but that is the second line. I measured the first by replacing the model with one that tries to refund everything.

**What did that test find?**
A real hole. My $100 limit applied to each item, so splitting a claim across two items got $191.50 out without a person. The limit is now cumulative per customer, with a lock so that two runs at once can't get around it.

**So what can a successful attack still get?**
What the rules allow anyway: a refund within the automatic limit on the attacker's own order. That is the same risk as a customer lying to a human agent. A real shop would add photo checks and a fraud score.

**How do you know the reply is true?**
Code compares it with the tool results: amounts, order numbers, claims that a refund was made, and citations. With an AI model, a second call also reviews it. After three failed drafts a person takes over. That check has blind spots: in the hostile test, 19 of 88 tickets got a false promise past it. So code also writes a receipt under every reply from the payment records, and that was right every time. *(agent/guards.py, agent/graph.py)*

**Why is your held-out score so much lower than the development score?**
Because the first held-out set was too easy. The same author wrote both the cases and the keyword rules, and it scored 100%. That wasn't believable, so a separate AI evaluator that never saw the code wrote new cases. On that set the baseline scores 45.8% and the AI agent 95.8%.

**Why pgvector for 25 sections?**
It isn't needed for speed at this size. It keeps policy, orders and approvals in one database, and hybrid search is ready for a larger handbook. I skipped an approximate index because exact search is instant here.

**How do you control cost?**
Before each model call the worst-case cost is reserved in the database, then corrected after. Parallel runs can't overshoot the daily cap because the reservation is one atomic update. When the cap is reached, the scenarios play as labelled recordings. *(budget.py)*

**How do I switch models?**
Change `LLM_MODEL` and its prices, then run the evaluation again. The switch is easy. Proving that the new model is good enough is the real work, which is why the evaluation comes with it.

## Questions a client may ask

**Can it work with Shopify, Zendesk or Gorgias?**
Not today. Each tool is one function, so an integration replaces those functions and leaves the rules and the agent alone. Payments need the provider's own idempotency keys, and staff need logins and roles.

**What would it take to use this in my shop?**
Real integrations, staff accounts, your policies as rules, and a few weeks in draft-only mode where people approve every reply. Then widen what it may do on its own, one ticket type at a time.

**How much will it cost to run?**
Quote the measured cost per ticket from the Results page for the model you scored. Don't quote the baseline's $0.

**Is customer data safe?**
The demo stores no real data, and deletes each visitor's shop after 48 hours. For a real shop, agree on where data is kept, for how long, and what the model provider may do with it.

**What would you do next?**
Score two models against each other, add photo checks for damage claims, and replace the local policy search with a hosted embedding, measured on the same cases.

# Design notes

Why Parcelmend is built the way it is, and what that costs.

## The main ideas

**The model suggests, code decides.** The model can name an order, an item and a reason. It can't name an amount, see the limits, see another customer or approve anything. Code sets every amount from the order.

**LangGraph instead of a simple loop.** The reason is pausing for a person. State is saved in Postgres after every step, so a run can wait for days and continue in a different process. (`agent/graph.py`)

**Paying twice is prevented by the database.** If the server dies right after paying, the run continues from its last checkpoint and calls the refund tool again. The tool sees that the item was already refunded and reports that, without paying. A unique constraint backs it up. (`actions.py`, `test_crash_after_paying_does_not_pay_again`)

**Approval is read from the database, not from the resume message.** Resuming only wakes the graph, so a forged or repeated resume can't approve anything.

**The rules answer claims, not the model.** In early tests the model read the handbook, did its own date arithmetic and refused claims that the rules allow. More instructions didn't help. Now, if it tries to answer or hand over a claim before asking the rules, it may only name the item, the wish and the reason, and code puts that to the rules.

**Prompt injection is assumed to work sometimes.** Suspicious messages put money on hold, but that is the second line of defence. The first is that the model has nothing worth stealing: a successful attack can still only get what the rules allow automatically, on the attacker's own order.

**Replies are checked, and code writes the receipt.** Code compares each reply with the tool results: amounts, order numbers, promises, citations and links. A second model call reviews it too. After three failed drafts a person takes over. No word filter catches every false claim, so code also writes a receipt under each reply from the payment records.

**Limits are cumulative per customer.** The first version checked each item on its own. The hostile-model test split a claim across two items and got $191.50 out without a person. The limit now covers everything a customer has received, with a lock so that two runs at once can't get around it.

## Smaller decisions

| Decision | Why |
|---|---|
| A rules baseline without AI | The project runs without any key, and the evaluation has something to beat. The site labels it wherever it is used. |
| Exact vector search, no index | The handbook has 25 sections. An approximate index would lose accuracy for nothing. |
| Local lexical embedding by default | It needs no key or download, keeps tests repeatable and fits a 512 MB server. |
| Search with the customer's words and the model's rewording | One often finds the right passage when the other doesn't. |
| Events are stored, then streamed from the database | A lost connection resumes where it stopped, and a run never depends on a browser being open. |
| The web app proves itself to the API with a shared secret | Visitor addresses in forwarding headers can be forged, so the API trusts them only from the web app. |
| The worst-case cost is reserved before each model call | Parallel runs can't overshoot the daily cap, because the reservation is one atomic update. |
| An outage is not scored as a wrong answer | An unfinished evaluation run is never saved. |
| The site carries recordings of the five situations | The free server needs about a minute to wake. A test fails if the recordings go stale. |
| The health check stays off the database | Otherwise a sleeping free database would never sleep. |
| Browser tests run only in a container | The same result on every machine, and nothing touches the browser on yours. |

## What a real shop would need

- Each tool is one function, so connecting a shop system means replacing those functions. The rules and the agent stay the same.
- Payments need the provider's own idempotency keys and reconciliation.
- Staff need accounts and roles. In this demo the visitor plays both sides.
- A few weeks in which people approve every reply, then more freedom one request type at a time.

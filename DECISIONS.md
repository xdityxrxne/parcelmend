# Decisions

Choices made without asking, with the reason for each.

| Decision | Why |
|---|---|
| Name: Parcelmend | Seven earlier ideas were dropped. Casewright, Mendwell, Deskwren, Tillhand, Amendry, Orderwick and Ordermend are in use, some in this field. A web, GitHub and npm search for "Parcelmend" found nothing on 30 December 2026. That is not a trademark search. |
| Ship a non-AI rules baseline | There was no model key while building. The options were a hidden mock, a dead demo, or an honest stand-in. The baseline is labelled everywhere and gives the evaluation something to beat. |
| Replace the first held-out set | The baseline scored 100% on it because one author wrote both. A separate agent that saw only the handbook and shop data wrote 24 new cases. The old 20 moved to the development set. |
| Add a hostile-model test | Accuracy says little about safety. A stand-in that tries to refund everything measures what the code guarantees. It found a real hole on its first run (see EVALS.md). |
| Limits are cumulative per customer | Per-item limits let a large refund be split into small ones. |
| Code sets every amount | A model that can't name an amount can't be talked into a bigger one. |
| Approval is read from the database, not the resume message | The resume call only wakes the graph, so a forged or repeated resume can't approve anything. |
| Exact vector search, no index | The handbook has 25 sections. An approximate index would add tuning and lose accuracy for nothing. |
| Local lexical embedding by default | It needs no key or model download, keeps tests repeatable and fits a 512 MB server. |
| Events are stored, then streamed from the database | A lost connection resumes where it stopped, and the run never depends on a browser being open. |
| Code writes a receipt under every reply | No word filter catches every false claim. In the hostile test, 19 of 88 tickets still got a false promise past it. The receipt states what was really paid, whatever the text above it says. |
| The web tier proves itself to the API | Visitor addresses in forwarding headers can be forged. The API now trusts only a header sent with a shared secret. |
| The page reveals steps at a readable pace | The baseline finishes in under a tenth of a second. The times shown on each step are the real ones. |
| Postgres 16 | It is the version everything was tested on. |
| TypeScript 6.0, not 7 | `eslint-config-next` 16.5 requires TypeScript below 6.1. |
| Browser tests only in a container | Rule in the spec. Automated Chrome or Edge on the host locks the owner's Windows account. |
| After a lost database connection, a run continues from its last checkpoint | Checkpoints and repeatable steps already existed for crashes, so the same path covers a database restart. |
| The health check doesn't touch the database, and background checks stop without visitors | Otherwise the app would keep a sleeping database awake and use up a free plan before the month ends. |
| Gemini 3.5 Flash-Lite on Google's free tier | Hugging Face gives free accounts no usable credits, and Groq's free plan allows 100 requests a day per model, too few for 88 test tickets. |
| The agent fetches the order and the relevant rules before the model decides, and the reply is written in the last decision | About 5 model calls per ticket instead of about 9, which matters on a plan that counts requests. |
| A ticket that fails because the provider is down or the allowance is used up is not scored | Otherwise an outage would look like a wrong answer. An unfinished run is never saved. |
| The website carries recordings of the five scenarios and plays them, labelled, while the free server wakes | A founder won't wait a minute for a blank page. A test fails if the recordings go stale. |
| Models are scored in GitHub Actions with the key in the repository's secrets | The key never touches a laptop, a chat or the code. |
| One review for the first four milestones, then two of the whole | Each review re-reads everything, so per-milestone reviews mostly repeated each other. This departs from the spec. |

## Final improvement pass

Ten ideas, seen as a busy founder, a skeptical CTO and an attacker. The best five were built.

| # | Critic | Improvement | Built |
|---|---|---|---|
| 1 | Founder | The prompt-injection reply talked about discount codes. It now declines the refund and says why | Yes |
| 2 | Founder | One sentence at the top says what happened and whether a person stepped in, with a link to the reply | Yes |
| 3 | Founder | The menu shows how many approvals are waiting | Yes |
| 4 | Attacker | Code writes a receipt under every reply, so a lie the checker misses is contradicted | Yes |
| 5 | CTO | The hostile test also takes replacements, uses fifteen different lies, and shows its worst numbers on the page | Yes |
| 6 | CTO | Compare two AI models side by side on the Results page | Needs a key |
| 7 | Attacker | Ask for a photo before a damage refund | No |
| 8 | CTO | Semantic policy search, measured against the current one | Needs a key |
| 9 | Founder | Reply in the customer's language | Needs a key |
| 10 | Attacker | Fraud score per customer across tickets | No |

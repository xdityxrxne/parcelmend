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
| The page reveals steps at a readable pace | The baseline finishes in under a tenth of a second. The times shown on each step are the real ones. |
| Postgres 16 | It is the version everything was tested on. |
| TypeScript 6.0, not 7 | `eslint-config-next` 16.5 requires TypeScript below 6.1. |
| Browser tests only in a container | Rule in the spec. Automated Chrome or Edge on the host locks the owner's Windows account. |
| One review for the first four milestones, one for the last two | Each review re-reads everything, so per-milestone reviews mostly repeated each other. This departs from the spec. |

# Progress

## Done
- [x] Data, seed shop, policy rules, protected actions, tools, policy search
- [x] Agent graph, approvals that survive a restart, reply checks, spending caps
- [x] API with event stream, visitor sessions, rate limits, replays
- [x] Four screens, tested on desktop and phone in a Linux container
- [x] Evaluation: 88 cases, blind held-out set, hostile-model test
- [x] First independent review: 19 findings, all fixed, with regression tests for the behaviour that changed
- [x] Final improvement pass: best 5 of 10 built (DECISIONS.md)
- [x] Second independent review: 20 findings, all fixed
- [x] Third independent review: one serious finding, about hosting, and eight lesser ones. All fixed
- [x] Fourth review, of the last fixes only: one serious finding and five minor ones, all fixed
- [x] Built with the official images in GitHub Actions, with all server and browser tests passing
- [x] Free hosting: Render blueprint, recordings while the server wakes, pacing for free model limits
- [x] AI model scored: 23 of 24 blind tickets
- [x] Online: Vercel, Render and Neon

## Next
Everything left needs the owner: see NEEDS_ME.md.

## Known bugs
None known. Known limits are in README.md.

## Picking this up again
Run the commands under "Develop" in README.md. `/api/docs` lists every endpoint. The rule that matters most: money moves only through `actions.resolve`.

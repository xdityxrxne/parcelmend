# Deploy

Three services: Postgres (Neon), the API (Render) and the web app (Vercel). Check current prices before you start. On 29 December 2026, Neon had a free plan and Render's smallest always-on service was $7 a month.

Vercel's free plan may not cover commercial use. Read its terms if you use the demo to win clients.

## 1. Before you start
1. Create an empty GitHub repository, then from this folder: `git remote add origin <url>` and `git push -u origin main`.
2. Wait for the CI run to pass.
3. Create a model API key **with a spending limit set at the provider**.

## 2. Database: Neon
1. Create a project with Postgres 16.
2. Copy the **direct** connection string, not the pooled one. The app uses advisory locks, which a transaction pooler breaks.
3. It must start with `postgresql://` and keep `?sslmode=require`.

The free plan sleeps after 5 minutes without use, so the first visitor after a quiet spell waits a little longer.

## 3. API: Render
1. New > Web Service > your repository. Root directory `api`, runtime Docker.
2. Choose a paid instance. Free ones sleep, and a founder won't wait for it to wake.
3. Health check path: `/api/health`.
4. Environment variables:

| Name | Value |
|---|---|
| `DATABASE_URL` | the Neon string |
| `LLM_MODEL` | `google_genai:gemini-3.1-flash-lite`, or `rules` to start without AI |
| `GOOGLE_API_KEY` | your key |
| `LLM_PRICE_IN`, `LLM_PRICE_OUT` | `0.25` and `1.50`, after checking Google's price page |
| `DAILY_CAP_USD` | `1.00` |
| `IP_HASH_SALT` | a long random string (`openssl rand -hex 32`) |
| `COOKIE_SECURE` | `true` |
| `TRUSTED_PROXY_HOPS` | see step 5 |

Run one instance. More than one works for the agent itself, but `MAX_CONCURRENT_RUNS` counts per instance.

## 4. Web: Vercel
1. Import the repository. Root directory `web`.
2. Set `API_URL` to the Render address (`https://<name>.onrender.com`), with no slash at the end. It is read at build time, so redeploy if it changes.

## 5. Check the visitor address
Rate limits need the visitor's real address. Requests pass through Vercel and Render, and each adds to `X-Forwarded-For`. Start with `TRUSTED_PROXY_HOPS=2`. Then open the site from your phone on mobile data and from your computer, start one run on each, and run this in Neon's SQL editor:

```sql
select ip_hash, count(*) from sessions where created_at > now() - interval '10 minutes' group by 1;
```

You should see two different values. One value means everyone shares a limit, so raise the number by one. If a request with a made-up `X-Forwarded-For` header creates a new value, lower it by one.

## 6. Check the live site
- [ ] All five scenarios finish on a phone and a computer.
- [ ] The $420 refund waits, and finishes after you approve it.
- [ ] The footer names the engine you meant to run.
- [ ] Set `DAILY_CAP_USD=0`, restart, and confirm that scenarios play as labelled replays. Then set it back.

## Undo
Render and Vercel both keep earlier deployments you can switch back to. The database has one migration, so there is nothing to roll back in it.

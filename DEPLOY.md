# Deploy

Three free services: Postgres (Neon), the API (Render) and the website (Vercel). Checked on 30 December 2026: Render's free web services need no payment card, sleep after 15 minutes without visitors and take about a minute to wake.

The website doesn't wait for that. It carries recordings of the five scenarios and plays them, labelled as recordings, until the live server is up. An always-on Render service costs from $7 a month if you want to skip the wait.

Vercel's free plan may not cover commercial use. Read its terms if you use the demo to win clients. Google may use text sent on Gemini's free tier to improve its products. The page asks visitors not to type personal details.

## 1. Before you start
1. The code is in a private GitHub repository, and CI has to be green.
2. Create a Gemini API key in Google AI Studio. Leave billing off and it cannot cost anything.

## 2. Database: Neon
1. Create a project called `parcelmend` with Postgres 16 in **AWS US East 1 (N. Virginia)**, next to the API.
2. Copy the **direct** connection string: turn "Connection pooling" off first. The app uses advisory locks, which a transaction pooler breaks. If you copy the pooled one by mistake, the app switches to the direct address itself.
3. It must start with `postgresql://` and keep `?sslmode=require`.

The free plan sleeps after 5 minutes without use and has a monthly allowance of compute hours. The app stays off the database when nobody is visiting, apart from one short clean-up an hour. Check the usage page in Neon after the first week.

## 3. API: Render
1. New > Blueprint > choose the repository. `render.yaml` holds every setting.
2. Render asks for two values: `DATABASE_URL` (from Neon) and `GOOGLE_API_KEY`.
3. Apply. When it is live, open Environment and copy the generated `PROXY_SECRET` for the next step. The API refuses requests without it, so nobody can bypass the website.

Run one instance. More than one works for the agent itself, but `MAX_CONCURRENT_RUNS` counts per instance.

## 4. Website: Vercel
1. Import the repository. Root directory `web`.
2. Environment variables:

| Name | Value |
|---|---|
| `API_URL` | the Render address, `https://<name>.onrender.com`, with no slash at the end |
| `PROXY_SECRET` | the value you copied from Render |
| `CLIENT_IP_HEADER` | `x-vercel-forwarded-for` |

If anything on the way cuts the event stream, the page reconnects and carries on from the last step.

## 5. Check the rate limits
Open the site from your phone on mobile data and from your computer. Then run this in Neon's SQL editor:

```sql
select ip_hash, count(*) from usage_log where at > now() - interval '10 minutes' group by 1;
```

You should see two different values. If there is only one, every visitor shares one limit: check `CLIENT_IP_HEADER`. Also confirm that `https://<name>.onrender.com/api/shop` answers 403.

## 6. Check the live site
- [ ] All five scenarios finish on a phone and a computer.
- [ ] The $420 refund waits, and finishes after you approve it.
- [ ] The footer names the engine you meant to run.
- [ ] Leave the site alone for 20 minutes, open it again, and confirm that scenarios play as recordings until the server is up.
- [ ] With an AI model connected, set `DAILY_CAP_USD=0`, restart, and confirm that scenarios play as labelled replays. Then set it back.

## Undo
Render and Vercel both keep earlier deployments you can switch back to. The database has one migration, so there is nothing to roll back in it.

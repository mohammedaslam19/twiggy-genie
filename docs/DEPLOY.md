# Deploying Twiggy Genie (free tier)

The whole app runs as one Docker container on Render (free). The data lives in Neon Postgres (free).
cron-job.org pings it every 10 minutes so the free instance never sleeps.
All three run in Singapore, the closest region to India.

## 1. Neon (database)

1. Go to https://console.neon.tech, then **New Project**.
2. Name: `twiggy`. Postgres version: the default. **Region: AWS Asia Pacific (Singapore)**.
3. On the project dashboard, click **Connect** and tick **Connection pooling**. Copy the connection string. It looks like
   `postgresql://neondb_owner:...@ep-xxxx-pooler.ap-southeast-1.aws.neon.tech/neondb?sslmode=require`
4. Keep it private. It goes into Render (step 2) and, if you want, into your local `.env`. Never put it in git.

The app creates its tables and loads the dataset automatically on first start.

## 2. Render (the app)

1. Go to https://dashboard.render.com and sign in with GitHub (account `mohammedaslam19`).
2. Click **New**, then **Blueprint**. Pick the `twiggy-genie` repo. Render reads `render.yaml`.
3. When it asks for the secret values:
   - `DATABASE_URL`: the Neon string from step 1
   - `GEMINI_API_KEY`: your key from https://aistudio.google.com/apikey
4. Click **Apply**. The first build takes about 5 minutes. The URL will be like `https://twiggy-genie.onrender.com`.
   `PUBLIC_URL` is not needed. Render provides `RENDER_EXTERNAL_URL` and the app uses it.
5. Check it: open `https://<your-app>.onrender.com/healthz`. It should show `{"ok":true}`.

## 3. cron-job.org (stay awake)

Render's free instances sleep after 15 minutes without traffic, and the first request then takes about 50 s.
The graders' tests must not hit that.

1. Sign up at https://cron-job.org, then **Create cronjob**.
2. URL: `https://<your-app>.onrender.com/healthz`. Schedule: **every 10 minutes**. Save.

The free plan has 750 instance-hours a month, which is enough for one service running 24/7.

## 4. Smoke test

```bash
curl -X POST https://<your-app>.onrender.com/api/eval/token \
  -H 'content-type: application/json' \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

Then open MCP Inspector (`npx @modelcontextprotocol/inspector`) and set it up as follows:
- **Transport:** Streamable HTTP
- **URL:** `https://<your-app>.onrender.com/mcp`
- **Header:** `Authorization: Bearer <token>`

Connect, list the tools, and call `get_menu` with `{"restaurant_id": "R001"}`.

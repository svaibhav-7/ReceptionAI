# ReceptionAI frontend

The React dashboard and customer-facing clinic preview are built with Vite.

## Local development

1. Start the FastAPI backend from the `Backend` directory and configure its `.env` first.
2. Copy `.env.example` to `.env` in this directory. Set `VITE_API_URL` to the backend URL and `VITE_DEMO_BUSINESS_ID` to your business ID.
3. Install dependencies and start the frontend:

   ```powershell
   npm install
   npm run dev
   ```

4. Open the Vite URL, create an owner account, then add services, opening hours, FAQs, and optional WhatsApp credentials in **Business & AI** settings.
5. Preview the customer website at `/demo/<business-id>`. The chat widget can answer questions, request human support, and make bookings when business hours and active services are configured.

For a fresh database, initialize it from `Backend` with `python -m app.database.init_db` before starting the API. Do not run that command against an existing database without first reviewing its migration requirements.

For WhatsApp webhook deployment, first apply the existing-database migration and configure backend Meta secrets as described in [Backend/WHATSAPP.md](../Backend/WHATSAPP.md).

The frontend `.env` contains local configuration and must not be committed.

## Free demo deployment

This project uses the `Backend` and `Frontend` directories (capitalized). The deployment providers and free-tier limits can change; treat this as a demo setup, not a 24/7 production service.

### 1. Prepare Supabase

Use the Supabase PostgreSQL connection string with the `postgresql+psycopg://` scheme. For a hosted service, use the Supabase session pooler connection details and URL-encode any special characters in the database password.

Initialize a brand-new database once from the `Backend` directory:

```powershell
python -m app.database.init_db
```

Do not use `init_db` as a migration for an existing database. For an existing database, review and apply the needed migrations in the Supabase SQL Editor before deploying. In particular, apply [`../Backend/migrations/20261224_whatsapp_webhooks.sql`](../Backend/migrations/20261224_whatsapp_webhooks.sql) before enabling WhatsApp on an existing database.

For Alembic-managed deployments, run `alembic upgrade head` from `Backend` after setting `DATABASE_URL`. Treat migrations as a reviewed deployment step: back up the database, run upgrades during a deployment window, and verify `/ready` before routing traffic.

### 2. Deploy the backend to Render

Create a Render Web Service from the GitHub repository and use:

- **Root directory:** `Backend`
- **Build command:** `pip install -r requirements.txt`
- **Start command:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT`

Add these environment variables in Render. Keep secret values in the provider’s environment settings, never in Git or frontend `VITE_` variables.

| Variable | Value |
| --- | --- |
| `DATABASE_URL` | Supabase PostgreSQL session pooler URL |
| `SECRET_KEY` | A strong, randomly generated secret |
| `GEMINI_API_KEY` | Your Gemini API key |
| `FRONTEND_ORIGINS` | The exact Vercel site origin, e.g. `https://your-project.vercel.app` (no trailing slash) |
| `ENABLE_IN_PROCESS_SCHEDULER` | Set to `false`; run the scheduler in a separate worker |
| `ENVIRONMENT` | `production` |

For production, create a second Render service for `Backend/worker.py`:

- **Start command:** `python worker.py`
- **In-process scheduler:** keep `ENABLE_IN_PROCESS_SCHEDULER=false`
- **Health check:** `/health` for the API and `/ready` before routing traffic

Generate a secret locally with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. After the first frontend deployment gives you its URL, set `FRONTEND_ORIGINS` to that origin and redeploy/restart the backend.

The backend exposes `GET /health` for a basic availability check. Render’s free web service may sleep when idle; scheduled reminders and WhatsApp retries only run while the backend process is running.

### 3. Deploy the frontend to Vercel

Import the same repository into Vercel and configure:

- **Root directory:** `Frontend`
- **Framework preset:** Vite
- **Build command:** `npm run build`
- **Output directory:** `dist`

Set these build environment variables:

| Variable | Value |
| --- | --- |
| `VITE_API_URL` | The Render backend origin, e.g. `https://your-api.onrender.com` (no trailing slash) |
| `VITE_DEMO_BUSINESS_ID` | The business ID to use for the login-page preview link |

`VITE_` values are included in the public browser bundle; only put public configuration such as URLs and IDs there. The Vercel rewrite in [`vercel.json`](./vercel.json) serves the React app for direct visits to routes such as `/login`, `/app`, and `/demo/1`.

Once Vercel has deployed, set its production origin in Render’s `FRONTEND_ORIGINS` and redeploy the backend if needed.

### 4. Verify the demo and optional WhatsApp webhook

1. Open `https://<render-service>.onrender.com/health`; expect `{"status":"healthy"}`.
2. Open the Vercel URL, register an owner account, add services and opening hours, then use the business ID from the dashboard in `/demo/<business-id>`.
3. Confirm login, dashboard requests, customer chat, and appointment booking work against the deployed API.
4. To enable WhatsApp, configure `WHATSAPP_VERIFY_TOKEN`, `META_APP_SECRET`, and `WHATSAPP_CREDENTIALS_ENCRYPTION_KEY` in Render and follow [the WhatsApp setup guide](../Backend/WHATSAPP.md). Set the Meta callback URL to `https://<render-service>.onrender.com/whatsapp/webhook` and subscribe to the `messages` webhook field.
5. Test webhook verification, a signed inbound message, duplicate delivery, and an outbound reply before using the integration with customers.

Use Render’s HTTPS backend URL exactly as the Meta callback base; the webhook route is `/whatsapp/webhook`, not `/webhook`.

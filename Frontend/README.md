# ReceptionAI frontend

The React dashboard and customer-facing clinic preview are built with Vite.

## Local development

This setup runs on your computer with SQLite and a deterministic mock receptionist. It does not require Render, Supabase, Redis, a Meta account, or an AI API key. Mock replies are for UI/workflow development only and are not real AI answers.

1. In PowerShell, prepare the backend environment:

   ```powershell
   Set-Location Backend
   py -3.13 -m venv venv
   .\venv\Scripts\Activate.ps1
   python -m pip install -r requirements.txt
   Copy-Item .env.example .env
   ```

   If `Backend/.env` already exists, do not overwrite it; set `DATABASE_URL=sqlite:///./receptionai_dev.db`, `AI_MODE=mock`, `ENVIRONMENT=development`, and `RATE_LIMIT_BACKEND=memory` in that local file instead. Redis is not needed locally. The example contains a development-only signing key and must never be used in production.

2. Create the local SQLite schema and start the API:

   ```powershell
   python -m app.database.init_db
   uvicorn app.main:app --reload
   ```

   Keep this terminal open. API docs are available at `http://localhost:8000/docs`; readiness is `http://localhost:8000/ready`.

3. In a second terminal, install frontend packages and start Vite:

   ```powershell
   Set-Location Frontend
   Copy-Item .env.example .env
   npm ci
   npm run dev
   ```

4. Open the Vite URL and create an owner account. You can provide an optional business website URL during signup; it appears as the website link on the Overview page. If you leave it blank, choose whether ReceptionAI should publish a hosted page in **Business & AI → Website** settings. The Overview link opens the selected destination, or prompts you to configure website services if neither option is set. Then add business details, services, opening hours, and FAQs in **Business & AI** settings. In **AI & FAQs**, set the receptionist name, tone, supported languages, human-escalation guidance, and whether web chat or WhatsApp should process messages. The hosted page uses the saved profile, active services, opening hours, assistant policy, and FAQs. Open it at `/b/<business-slug>`; the existing `/demo/<business-id>` link continues to work.
5. To test reminder scanning locally, open another backend terminal, activate `venv`, and run `python worker.py`. Without WhatsApp credentials and approved Meta templates, reminders are skipped; no real messages are sent.

## Google sign-in

Google sign-in is optional. Create a Google OAuth client ID for a **Web application**, add `http://localhost:5173` (and `http://127.0.0.1:5173` if used) as authorized JavaScript origins, then set the same client ID in `Backend/.env` as `GOOGLE_CLIENT_ID` and `Frontend/.env` as `VITE_GOOGLE_CLIENT_ID`. For a hosted deployment, also add the exact HTTPS frontend origin (for example, `https://your-project.vercel.app`) to the OAuth client's authorized JavaScript origins, set `GOOGLE_CLIENT_ID` in the backend provider's environment, and set `VITE_GOOGLE_CLIENT_ID` in the frontend provider's build environment. Redeploy the frontend after changing `VITE_` variables because Vite embeds them at build time. No client secret is needed for this Google Identity Services ID-token flow. If the OAuth consent screen is in testing mode, add your Google account as a test user. Apply database migrations with `alembic upgrade head` before using Google sign-in on an existing database.

Google signup still asks for the business name. The Google account email is used for owner sign-in; the optional preferred business email is saved separately as the business contact address. Google Calendar access is not requested during sign-in and will require a separate consent flow when that integration is implemented.

To use Gemini as the primary AI provider, set `AI_MODE=gemini` and provide `GEMINI_API_KEY`. `NVIDIA_API_KEY` is optional and enables NVIDIA NIM fallback if Gemini is unavailable. Alternatively, use `AI_MODE=nvidia` with `NVIDIA_API_KEY` to make NVIDIA primary. `NVIDIA_MODEL` and `NVIDIA_BASE_URL` have defaults shown in the backend example configuration. Keep both provider keys only in the backend environment, never in frontend variables. Provider pricing and free-tier limits can change; production configuration rejects mock AI mode.

For a fresh database, initialize it from `Backend` with `python -m app.database.init_db` before starting the API. Do not run that command against an existing database without first reviewing its migration requirements.

## Platform administrator dashboard

The platform dashboard is separate from business-owner accounts. From the `Backend` directory, apply the database migrations and create the first super administrator once:

```powershell
alembic upgrade head
python -m app.bootstrap_admin --email your-admin@example.com --name "Platform Admin"
```

The bootstrap command prompts for a password without displaying it. Choose a new password with at least 12 characters; do not put it in a command, source file, or `.env`. Bootstrap refuses to create another first administrator after one exists. Additional platform admins can be added from the dashboard by a super admin.

Start the API and frontend using the normal local-development steps, then open `http://localhost:5173/platform-admin/login`. If the local API is configured on port `8001`, start it with `python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8001`.

The dashboard can create owner/business accounts, inspect business and owner contact details, set monthly/yearly subscription metadata, and activate or suspend business accounts. Suspension blocks owner login, the public hosted page, website chat, new bookings, and WhatsApp processing/reminders while retaining existing records. The owner subscription page supports sandbox checkout for local development and Razorpay Checkout when both `RAZORPAY_KEY_ID` and `RAZORPAY_KEY_SECRET` are configured. Production checkout fails closed if those credentials are missing; sandbox verification is disabled in production. Subscription expiry enters a configurable grace period (`SUBSCRIPTION_GRACE_DAYS`, default 7); after the grace period, customer-facing chat, booking, and WhatsApp features are disabled while the owner can still access billing to renew. The worker scans subscription expirations every five minutes. Plan prices are proposed and must be finalized before live checkout. Admin removal is available only to a super admin; the final active super admin cannot be removed.

For WhatsApp webhook deployment, first apply the existing-database migration and configure backend Meta secrets as described in [Backend/WHATSAPP.md](../Backend/WHATSAPP.md).

The frontend `.env` contains local configuration and must not be committed.

## Optional hosted demo deployment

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
| `AI_MODE` | `gemini` for Gemini primary, or `nvidia` for NVIDIA primary |
| `GEMINI_API_KEY` | Your Gemini API key |
| `NVIDIA_API_KEY` | Optional when Gemini is primary; required when `AI_MODE=nvidia`; used for Gemini fallback |
| `GEMINI_MODEL` | Optional; defaults to `gemini-3.8-flash` |
| `NVIDIA_MODEL` | Optional; defaults to `nvidia/nemotron-3.5-lightning-30b-a3b` |
| `NVIDIA_BASE_URL` | Optional; defaults to `https://integrate.api.nvidia.com/v1` |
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
| `VITE_GOOGLE_CLIENT_ID` | The Google OAuth **Web application** client ID used by `GOOGLE_CLIENT_ID` on the backend |

`VITE_` values are included in the public browser bundle; only put public configuration such as URLs and IDs there. The Vercel rewrite in [`vercel.json`](./vercel.json) serves the React app for direct visits to routes such as `/login`, `/app`, and `/demo/1`.

If `VITE_GOOGLE_CLIENT_ID` is missing, the Google button is disabled. If `VITE_API_URL` is missing or incorrect, API requests cannot reach the separately deployed backend.

Once Vercel has deployed, set its production origin in Render’s `FRONTEND_ORIGINS` and redeploy the backend if needed.

### 4. Verify the demo and optional WhatsApp webhook

1. Open `https://<render-service>.onrender.com/health`; expect `{"status":"healthy"}`.
2. Open the Vercel URL, register an owner account, add services and opening hours, then use the business ID from the dashboard in `/demo/<business-id>`.
3. Confirm login, dashboard requests, customer chat, and appointment booking work against the deployed API.
4. To enable WhatsApp, configure `WHATSAPP_VERIFY_TOKEN`, `META_APP_SECRET`, and `WHATSAPP_CREDENTIALS_ENCRYPTION_KEY` in Render and follow [the WhatsApp setup guide](../Backend/WHATSAPP.md). Set the Meta callback URL to `https://<render-service>.onrender.com/whatsapp/webhook` and subscribe to the `messages` webhook field.
5. Test webhook verification, a signed inbound message, duplicate delivery, and an outbound reply before using the integration with customers.

Use Render’s HTTPS backend URL exactly as the Meta callback base; the webhook route is `/whatsapp/webhook`, not `/webhook`.

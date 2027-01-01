# ReceptionAI

An AI-powered receptionist platform with a FastAPI backend and a React + Vite frontend. It provides an owner/admin dashboard, appointment booking, a Gemini-powered AI chatbot with human handoff support, scheduled appointment reminders, and WhatsApp integration.

## Project Structure

```text
.
├── Backend/                 # FastAPI API, database models, services, and AI/WhatsApp integrations
│   ├── app/
│   │   ├── core/            # Configuration and settings
│   │   ├── database/        # Database connection and initialization
│   │   ├── routers/         # API endpoints (auth, admin, appointments, business, chatbot, public, services, whatsapp)
│   │   ├── schemas/         # Pydantic schemas
│   │   ├── services/        # Business logic and background reminder scanner
│   │   └── main.py          # FastAPI app & APScheduler lifespan
│   └── requirements.txt
└── Frontend/                # React + Vite + Tailwind CSS dashboard and customer demo widget
    ├── src/
    ├── .env.example
    └── package.json
```

## Tech Stack

- **Backend:** Python, FastAPI, Uvicorn, SQLAlchemy, Alembic, Pydantic Settings, APScheduler, Google GenAI (`google-genai`), PostgreSQL (`psycopg`)
- **Frontend:** React 19, Vite, Tailwind CSS v4, React Router, Axios, Lucide React

## Prerequisites

- Python 3.11+
- Node.js & npm
- A configured database (e.g., PostgreSQL) for `DATABASE_URL`
- A Google Gemini API key

---

## Getting Started

Run the backend and frontend in two separate terminals.

### 1. Backend Setup & Run

```powershell
cd Backend
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Create `Backend/.env` with your configuration (do not commit `.env` files):

```env
DATABASE_URL=postgresql+psycopg://user:password@localhost:5432/receptionai
SECRET_KEY=your_secret_key
GEMINI_API_KEY=your_gemini_api_key
AI_MODE=gemini
NVIDIA_API_KEY=your_nvidia_api_key_optional_fallback

# Optional (defaults shown)
GEMINI_MODEL=gemini-3.8-flash
NVIDIA_MODEL=nvidia/nemotron-3.5-lightning-30b-a3b
NVIDIA_BASE_URL=https://integrate.api.nvidia.com/v1
ACCESS_TOKEN_EXPIRE_MINUTES=60
FRONTEND_ORIGINS=http://localhost:5173,http://127.0.0.1:5173

# Optional WhatsApp integration
WHATSAPP_VERIFY_TOKEN=
META_APP_SECRET=
WHATSAPP_CREDENTIALS_ENCRYPTION_KEY=
WHATSAPP_GRAPH_API_VERSION=v27.0
```

For a **fresh database**, initialize the schema before starting the server:

```powershell
python -m app.database.init_db
```

> **Note:** Do not run `init_db` against an existing database without reviewing migration requirements.

Start the backend server:

```powershell
uvicorn app.main:app --reload
```

The API will be available at `http://127.0.0.1:8000` (health check at `/health`, interactive docs at `/docs`).

---

### 2. Frontend Setup & Run

In a second terminal:

```powershell
cd Frontend
Copy-Item .env.example .env
npm install
npm run dev
```

Update `Frontend/.env` as needed:

```env
VITE_API_URL=http://localhost:8000
VITE_DEMO_BUSINESS_ID=1
```

Open the local Vite URL printed in the terminal (typically `http://localhost:5173`), create an owner account, and configure services, opening hours, and FAQs in **Business & AI** settings. You can preview the customer-facing site at `/demo/<business-id>`.

## Available Frontend Scripts

From `Frontend/`:

- `npm run dev` — Start the Vite development server
- `npm run build` — Build for production
- `npm run preview` — Preview the production build locally
- `npm run lint` — Run `oxlint`

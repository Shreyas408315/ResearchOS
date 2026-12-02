# ResearchOS

ResearchOS gives each researcher a private place to save an investigation, keep its context, and return to it later. Signature 5.2 is the Phase 1 design foundation. The public Constellation and sample workspace introduce the workflow. Signed-in users can complete onboarding, search and manage their projects, and set their appearance preference. Project counts and dates come from records stored in PostgreSQL.

[Phase 1 release report](docs/phase-1-release.md) · [Architecture](docs/architecture.md) · [Design system](docs/design-system.md) · [Phase 2 handoff](docs/phase-2-handoff.md)

Phase 2 adds an optional backend-only Gemini gateway. Set a Gemini API key and server-owned models in the ignored local `.env` to enable generation. The app and all Phase 1 routes work without Gemini credentials. [Gateway configuration, API and testing](docs/phase-2-ai-gateway.md).

## Run with Docker

Install Docker with Compose and start the engine. Use Python 3 to generate local credentials, or set them manually as described below. From the repository root, run the following commands.

```sh
python scripts/init_env.py
docker compose up -d --build --wait
docker compose ps
```

Open [ResearchOS](http://127.0.0.1:8080). Choose **Create workspace**, register, log in, and complete onboarding to save your first project. Use **Ctrl/Cmd+K** to open the finder. The project menu provides contextual actions. Account settings and the account menu both provide logout.

The setup script preserves an existing `.env`. For manual setup, copy `.env.example` to `.env` and supply two independent random secrets. One way to produce each value is `python -c "import secrets; print(secrets.token_hex(32))"`. Credentials stay in the ignored environment file.

```sh
docker compose logs -f backend
docker compose down
docker compose up -d --wait
```

The named PostgreSQL volume survives `down`. The database initializes its password when the volume is first created. Coordinate subsequent database password changes with the database role.

## Architecture

The browser talks to a single origin. Nginx serves the Vite build, handles direct navigation to client routes and forwards `/api/` to FastAPI. Vite supplies the equivalent proxy during development. FastAPI validates requests with Pydantic v2, manages transactions with SQLAlchemy 2 and persists records in PostgreSQL 16. Alembic runs before the API starts. Compose waits for the database, then the API, then the frontend.

```text
backend/
  app/
    api/v1/endpoints/    HTTP routes for auth, users and projects
    core/                Configuration, security and injected dependencies
    db/                  SQLAlchemy metadata and session lifecycle
    models/              User, project and revocable login session
    schemas/             Validated request and public response types
    services/            Account and session transactions
    repositories/        Owner-scoped project queries
    main.py              API entry point, validation errors and health
  alembic/versions/      Version-controlled schema migrations
  tests/                 API and persistence tests
  Dockerfile
frontend/
  src/
    components/ui/       Locally styled shadcn/ui Base UI primitives
    components/          Workspace shell, chart, dialogs and shared controls
    lib/                 Typed API client, session store and query client
    pages/               Landing, auth, dashboard, projects and profile
    tokens.css           Semantic colors, typography, spacing and elevation
    style.css            Tailwind and responsive component styles
  tests/                 Browser flow, accessibility and screenshot checks
  Dockerfile
  nginx.conf
docs/                    Design system and visual review
scripts/init_env.py      First-run secret generation
docker-compose.yml       Three-service local stack
.env.example             Configuration reference
```

The frontend uses React, TypeScript, React Router, TanStack Query, React Hook Form, Zod, Lucide, Tailwind, Base UI and Sonner. Three.js, React Three Fiber and Motion support the public experience. Geist Sans is self-hosted. [Architecture](docs/architecture.md) · [Design system](docs/design-system.md).

### Authentication and ownership

- Registration normalizes email and enforces a database unique constraint. Passwords use Argon2id. Public response schemas omit credentials and hashes.
- Login returns a short-lived HS256 JWT. The browser holds it in memory. A random refresh credential is stored in an HttpOnly, SameSite=Strict cookie restricted to the auth route. PostgreSQL holds its SHA-256 digest.
- Refresh performs an atomic replacement and preserves the original session deadline. An old cookie becomes unusable. Logout revokes the session immediately, including outstanding access tokens. A custom request header protects cookie operations against browser cross-origin submission.
- The client coalesces concurrent refreshes and uses Web Locks where available to coordinate tabs. Session changes clear user-scoped cached data. Authentication errors and connection errors have separate UI states.
- All project reads and writes constrain both project and owner IDs. A foreign project returns the same 404 as an unknown project. The owner comes from the authenticated session.

## Configuration

| Variable | Meaning |
| --- | --- |
| `POSTGRES_PASSWORD` | Required database password. Generated by the setup script. |
| `JWT_SECRET` | Required JWT signing secret, at least 32 characters. The generator uses 32 random bytes. |
| `POSTGRES_DB`, `POSTGRES_USER` | Database and database role, both default to `researchos`. |
| `POSTGRES_HOST`, `POSTGRES_PORT` | Local Python connection, normally `127.0.0.1:5432`. Compose uses its private `db:5432` address internally. |
| `FRONTEND_PORT`, `BACKEND_PORT` | Host ports, default 8080 and 8000. Published services bind to loopback. |
| `ACCESS_TOKEN_MINUTES` | JWT lifetime, default 15 minutes. |
| `REFRESH_TOKEN_DAYS` | Absolute login session lifetime, default 7 days. |
| `COOKIE_SECURE` | The local HTTP example sets false. Use true when deploying behind HTTPS. |

## Local development

Use Python 3.13, Node.js 22.12+ and npm. Start PostgreSQL with Compose. These commands use PowerShell from the repository root.

```powershell
python scripts/init_env.py
docker compose up -d --wait db
python -m venv .venv
.\.venv\Scripts\python -m pip install -r backend/requirements-dev.txt
cd backend
..\.venv\Scripts\python -m alembic upgrade head
..\.venv\Scripts\python -m uvicorn app.main:app --reload --port 8000
```

In another terminal, start the React development server.

```powershell
cd frontend
npm ci
npm run dev
```

Open the local URL printed by Vite. To use another API port, set the shell variable `API_PROXY_TARGET` to its origin before starting Vite. Stop a Compose backend already using the same port with `docker compose stop backend frontend`. On macOS or Linux use `.venv/bin/python` for the Python executable.

## Migrations

```sh
docker compose exec backend alembic current
docker compose exec backend alembic upgrade head
docker compose exec backend alembic check
```

To author a revision, run `alembic revision --autogenerate -m "describe the change"` from `backend/` with the development virtual environment active. Review the generated migration and both directions before applying it. Store revisions in the checkout and rebuild the backend image when they change.

## API

Requests use JSON. Include `Authorization: Bearer <access_token>` for protected routes. Login, refresh and logout also require `X-ResearchOS-Request: 1`. Keep the refresh cookie between calls. [Swagger UI](http://127.0.0.1:8080/api/docs) · [OpenAPI](http://127.0.0.1:8080/api/openapi.json)

| Method | Path | Result |
| --- | --- | --- |
| POST | `/api/v1/auth/register` | 201, public user. Accepts full_name, email and password. |
| POST | `/api/v1/auth/login` | 200, access token and user. Sets refresh cookie. |
| POST | `/api/v1/auth/refresh` | 200, access token and user. Rotates cookie. |
| POST | `/api/v1/auth/logout` | 204, clears cookie and revokes session. |
| GET | `/api/v1/auth/me` | 200, current user. |
| GET, POST | `/api/v1/projects` | 200, own projects ordered by update time, or 201 for creation. |
| GET, PATCH, DELETE | `/api/v1/projects/{project_id}` | 200 for read/update, 204 for deletion. |
| POST | `/api/v1/ai/generate` | 200 with text and optional usage and cost measurements. Requires authentication and a configured Gemini route. |
| GET | `/health`, `/api/v1/health` | 200 when the API can query PostgreSQL, 503 when unavailable. Use backend port 8000 for `/health`. |

Project creation requires a nonblank name of up to 160 characters. Descriptions accept up to 4,000 characters. PATCH accepts either field. Registration passwords must be 12–128 characters. Errors use 401 for invalid authentication, 403 for missing session request headers, 404 for unavailable projects, 409 for duplicate email and 422 for invalid input.

## Tests

From `backend/` with the project virtual environment active, run the following commands. The default suite applies real Alembic migrations to temporary SQLite databases. The PostgreSQL run creates unique test schemas, migrates them, and removes them after each test.

```sh
python -m pytest -q
python -m pytest -q --postgres
```

From `frontend/`, run the frontend checks. Browser tests use the running Compose stack. They register disposable accounts under `example.org` and exercise real APIs. Use a development database.

```sh
npm ci
npm test
npm run build
npx playwright install chromium
npm run test:e2e
```

For an installed browser, set `PW_CHANNEL=chrome` or `PW_CHANNEL=msedge` in the shell. Set `E2E_BASE_URL` to test another origin. Set `REVIEW_DIR` and `LANDING_REVIEW_DIR` to separate writable folders for the authenticated and public captures, then run the full browser suite. The configuration covers six review viewports. For isolated Compose testing, set unused `POSTGRES_PORT`, `BACKEND_PORT`, and `FRONTEND_PORT` values and use a separate project name. Set `POSTGRES_PORT` to that database's published port when running Python's PostgreSQL tests from the host.

## Phase 1 boundaries

Email verification is represented in the account schema and has no delivery workflow in Phase 1. Recent activity lists surviving projects by last saved time. The dashboard chart counts currently owned projects by browser-local creation date. The loopback Compose configuration targets local HTTP. A hosted release needs HTTPS, secure cookies, managed secrets, backups, monitoring and environment-specific smoke tests. [Release scope and verification](docs/phase-1-release.md).

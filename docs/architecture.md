# ResearchOS Phase 1 architecture

## Deployment and request flow

Docker Compose runs Nginx, FastAPI and PostgreSQL 16 on a private network. Host listeners bind to loopback. Nginx serves the Vite output, falls back to the entry HTML for client routes, and proxies `/api/` to FastAPI. Vite's development server offers the same API path. Nginx and the backend run as nonroot users. The backend runs Alembic before Uvicorn, and Compose checks database, API and frontend health. The health endpoints check database connectivity and return a generic 503 on database failure.

## Browser application

React and TypeScript own route rendering. React Router lazy-loads the public page, authentication screens, workspace shell, dashboard, library, project detail and settings. Protected routes wait for session restoration and use the shell to enforce sign-in. TanStack Query scopes project cache keys to the user. The API client centralizes error parsing, bearer requests and session renewal. User changes clear the previous workspace cache.

The landing page coordinates native scrolling, HTML stage descriptions, sample records and one demand-rendered React Three Fiber desktop canvas. The scene loads lazily, pauses offscreen and releases its resources on route exit. Narrow or short viewports, reduced motion and WebGL failure use an SVG projection. The sample workspace uses local sample data.

The dashboard derives counts, seven browser-local calendar buckets and recent projects from the current owner's project list. Creation dates feed the chart and saved dates order activity. Browser-local state remembers the last opened project, appearance and onboarding step. Onboarding uses the real create API and routes to the saved project. Zod checks project forms before submission and Pydantic validates the API boundary. [Design system](design-system.md).

## API and data

- `app/api/v1/endpoints/` adapts HTTP requests. `app/schemas/` defines Pydantic request and response types. `app/services/auth.py` handles session transactions and `app/repositories/projects.py` constrains project queries to the authenticated owner.
- `app/core/dependencies.py` provides `DB`, `CurrentUser`, bearer validation and the required browser header for cookie operations. `app/core/config.py` reads typed environment settings. `app/db/session.py` yields SQLAlchemy sessions and hides bound parameters in error output.
- `users` stores UUID, name, normalized unique email, Argon2id hash, account flags and timestamps. `auth_sessions` stores session UUID, user UUID, unique refresh digest and expiry. `projects` stores UUID, owner foreign key, name, description and timestamps. The owner/update index serves the owned list. User deletion cascades to owned projects and sessions. Alembic owns the schema.

| Method and path | Contract |
| --- | --- |
| POST `/api/v1/auth/register` | Full name, email and 12–128 character password. Returns public user with 201. |
| POST `/api/v1/auth/login` and `/api/v1/auth/refresh` | Returns short-lived token and public user. Login accepts credentials. Refresh rotates the cookie within the original lifetime. |
| POST `/api/v1/auth/logout` | Revokes the session, clears its cookie and returns 204. |
| GET `/api/v1/auth/me` | Returns the current public user. |
| GET and POST `/api/v1/projects` | Lists the caller's projects or creates a project. A project name is required and limited to 160 characters. Description is optional and limited to 4,000 characters. |
| GET, PATCH and DELETE `/api/v1/projects/{id}` | Reads, partially updates or deletes the owner's project. A foreign or missing UUID yields the same 404. |

Protected calls use `Authorization: Bearer <token>`. Login, refresh and logout require `X-ResearchOS-Request: 1`. The refresh cookie uses HttpOnly, SameSite Strict and the `/api/v1/auth` path. HTTPS deployments enable `COOKIE_SECURE`. The access token lives in browser memory. The API resolves its session and active user on each protected request. Refresh uses atomic replacement, and logout invalidates the session immediately.

Validation returns 422 with field, message and type. Authentication and conflict cases use 401, 403, 404 or 409 as applicable. API responses use `Cache-Control: no-store`. Authentication event logging uses a generic message. Keep credentials, cookie values, request bodies and database parameters out of operational logs. [Local setup and API reference](../README.md).

## Phase 2 gateway

`POST /api/v1/ai/generate` is an authenticated text-generation boundary. The async gateway uses a server-owned task map and one Gemini client per backend lifespan. Project name and description are included only after explicit opt-in and owner validation. Usage and optional quota reservations live in the PostgreSQL tables introduced by `0002_ai_usage`. No transaction remains open during model generation. The frontend has a typed integration through the existing authenticated request wrapper. [Gateway implementation details](phase-2-ai-gateway.md).

# Attendrix project guide

This guide explains the Attendrix attendance and people-operations application from the user workflow down to its implementation. It is intended both as a developer reference and as an interview study guide. The repository's [README](README.md) remains the quick-start and deployment checklist; this document gives the longer explanation.

## 1. Project summary

Attendrix is a role-based company portal for employee attendance and common HR workflows. Employees sign in to record their workday, request leave or work-from-home days, submit activity reports, and view assigned tasks and company content. Managers review work for their team. HR and Admin users manage employees and company-wide settings and handle approved fallback workflows.

The app is a single-page React frontend backed by a JSON API. The API is built with FastAPI and SQLAlchemy and stores business records in PostgreSQL. Alembic manages schema versions. The frontend and API communicate over `/api/v1`; in local development Vite proxies those requests to the API, and in deployment nginx or the static-host redirect rules proxy them.

### Main capabilities

- Sign-in, sign-out, session restoration, and role-based permissions.
- Organization chart, teams, employee profiles, managers, and reporting relationships.
- Shift configuration, attendance check-in/check-out, breaks, attendance history, and correction requests.
- Leave, permission, and WFH requests with manager review and documented HR fallback delegation.
- Employee activity sheets, manager remarks, and team task assignment/status updates.
- Policies, news posts, events, event photo upload, and event deletion.
- Audit records for important changes and scheduled attendance/leave maintenance.
- Responsive desktop and mobile navigation with a light/dark theme.

## 2. Technology stack

| Layer | Technology | What it does here |
|---|---|---|
| Browser UI | React, Vite, JavaScript, CSS | Single-page interface, route-like page state, forms, tables, dialogs, notifications |
| Icons | lucide-react | Consistent interface icons |
| API | Python, FastAPI, Uvicorn | HTTP endpoints, request validation, authorization, API documentation |
| Validation | Pydantic | Validates JSON bodies, query parameters, dates, times, enums, and lengths |
| Data access | SQLAlchemy | Models, relationships, queries, and transactions |
| Database | PostgreSQL | Durable employee, attendance, request, task, and content data |
| Schema changes | Alembic | Versioned database migrations |
| Authentication | PyJWT, pwdlib Argon2 | Signed session token and password hashing |
| Image handling | Pillow | Checks uploaded event photo type and validity |
| Background work | APScheduler | Periodic attendance closing and scheduled leave jobs |
| Local/container deployment | Docker Compose, Docker, nginx | Runs database, API, and static frontend together |

## 3. Repository map

```text
.
├── src/                         React application
│   ├── App.jsx                  Shell, navigation, login, theme, global alerts
│   ├── api.js                   Fetch wrapper for /api/v1
│   ├── useResource.js           Read/loading/error state for API resources
│   ├── ui.jsx                   Shared buttons, cards, dialogs, notices
│   └── views/                   Dashboard and feature screens
├── public/_redirects            Static-host API proxy and SPA fallback
├── backend/
│   ├── app/main.py              FastAPI app, routers, scheduler lifecycle
│   ├── app/api/                 Endpoint groups and business workflows
│   ├── app/models.py            SQLAlchemy tables, enums, constraints
│   ├── app/db.py                Engine, sessions, request DB dependency
│   ├── app/config.py            Environment-backed settings
│   ├── app/jobs.py              Seed and scheduled job functions
│   ├── app/services/audit.py    Audit-record helper
│   ├── alembic/                 Versioned migrations
│   └── tests/                   Business-rule tests and manual workflow notes
├── Dockerfile                   Vite build served by nginx
├── backend/Dockerfile           API image; migrates and bootstraps before serving
├── docker-compose.yml           Local multi-service deployment
├── nginx.conf                   Static files, API proxy, SPA fallback
├── .env.example                 Local environment-variable template
└── README.md                    Quick start, local setup, hosting checklist
```

The legacy `app.js` and `styles.css` at the repository root are not the entry points used by the current Vite app. The browser entry point is `index.html` → `src/main.jsx` → `src/App.jsx`.

## 4. Architecture and request lifecycle

```mermaid
flowchart LR
  U[Browser] -->|React UI| F[Vite-built static assets]
  U -->|/api/v1 with session cookie| P[nginx or static-host proxy]
  P --> A[FastAPI routers]
  A --> V[Pydantic validation and role checks]
  V --> O[SQLAlchemy session]
  O --> D[(PostgreSQL)]
  A --> M[Audit records]
  S[APScheduler jobs] --> O
```

1. React submits a request through `src/api.js`. The shared wrapper sends the session cookie with `credentials: 'include'`, adds JSON content type when needed, and converts API errors into readable exceptions.
2. The proxy forwards `/api/*` to the API service. The browser continues to use the frontend's origin, which keeps the session cookie first-party.
3. FastAPI matches a router, validates inputs with Pydantic, checks the current user/role, and opens a SQLAlchemy session through `get_db()`.
4. The endpoint applies business rules, writes rows and any audit record, commits the transaction, and returns JSON.
5. React updates the screen, refreshes affected resources, and displays a toast or dialog.

The backend API is versioned under `/api/v1`. Health check: `GET /api/v1/health`. FastAPI's interactive schema is available at `/docs` when the API is running.

## 5. Authentication and authorization

### Password sign-in

1. `POST /api/v1/auth/login` accepts `login_id` and `password`.
2. The API looks up an active `User`, verifies the stored Argon2 hash, signs a JWT containing the user ID and expiry, and sets it in an HTTP-only `attend_session` cookie.
3. The browser sends the cookie on later API calls. `current_user()` validates the token and reloads the active user from the database.
4. `POST /api/v1/auth/logout` clears the cookie. `GET /api/v1/auth/me` restores the account on page load.

The JWT is signed with `JWT_SECRET`; it is not an encrypted store for personal data. The cookie is HTTP-only so application JavaScript cannot read the token. Set `COOKIE_SECURE=true` behind HTTPS. The UI's API helper sends credentials so the cookie is included.

An optional `POST /api/v1/auth/neon/link` endpoint can validate a Neon Auth JWT and link its verified email to an active employee profile when `NEON_AUTH_BASE_URL` and `NEON_AUTH_JWKS_URL` are configured. The regular sign-in screen uses the application's own login ID/password flow.

### Roles

| Role | Typical scope | Main responsibilities |
|---|---|---|
| `EMPLOYEE` | Own employee records | Punch attendance, submit requests/activities, update own task status, read published content |
| `MANAGER` | Assigned team | Review team records/requests, assign tasks, add activity remarks, publish news |
| `HR` | Company-wide HR operations | Employee/team setup, policies, events, delegated approvals, company-wide review |
| `ADMIN` | Company-wide administration | Full operational access, including account-role changes and Admin setup |

Authorization lives in the API. Frontend role checks hide or show controls for usability, but they are not the security boundary. Endpoints must enforce permissions even when someone calls the API directly.

### Request and approval security

- A Manager's authority is tied to the employee's team's configured manager, not simply the `MANAGER` role.
- HR can handle a manager approval step only after HR/Admin explicitly records a manager-unavailable delegation and its reason.
- Important mutations pass through `app/services/audit.py` and record actor, action, target entity, and before/after data where available.

## 6. Data model

IDs are UUIDs unless noted. Enums constrain common state values. The model definitions are in `backend/app/models.py`.

### People and organization

- **User** stores login ID, password hash, role, active flag, last login, and optional one-to-one employee link.
- **Employee** stores employee number, name, work email, job title, team, reporting manager, join date, timezone, and employment status.
- **Team** stores a name and optional assigned manager.
- **TeamSettings** is one-to-one with a team and stores shift mode, enabled shift codes, and WFH advance notice.
- **EmployeeTeamHistory** records historical team assignments.
- **Shift** stores start/end times, target work minutes, break allowance, and active status.
- **EmployeeShiftAssignment** associates an employee and shift over a date range when managers assign shifts.

### Attendance

- **AttendanceDay** is the per-employee/per-work-date aggregate and has a uniqueness constraint on `(employee_id, work_date)`.
- **AttendancePunch** stores check-in/check-out time, work mode, and office coordinates/accuracy when applicable.
- **AttendanceBreak** stores break start/end and duration.
- **AttendanceRegularization** stores a correction request and its decision/application state.

Punches and breaks are child rows of an attendance day. The day can retain derived work minutes, break minutes, late minutes, and status for efficient reporting while the punch/break rows preserve the underlying events.

### Requests and balances

- **LeaveType** defines CL and SL categories.
- **LeaveLedger** records balance changes as entries (accrual, approved request debit, carry forward, etc.). Balance is calculated from entries rather than overwriting a single total.
- **PermissionLedger** records monthly permission minutes and separates normal use from excess.
- **TimeOffRequest** represents leave, permission, or WFH request details and status.
- **TimeOffRequestDay** materializes each requested workday, supporting day-by-day WFH limits and partial-day details.
- **ApprovalStep** records the assigned reviewer, team, state, decision, note, and fallback delegation for an approval workflow.

### Tasks, activities, content, and history

- **Task** stores team, title/description, assigner, assignee, due date, priority, and status.
- **TaskStatusHistory** records each task transition and actor.
- **ActivitySheet** stores employee/date/shift/time/description and optional manager remark; it prevents non-positive activity intervals.
- **Policy** stores versioned policy content and publication state.
- **NewsPost** stores announcement content and publication state.
- **Event** and **EventMedia** store event details and uploaded image metadata/path.
- **ResignationRequest** stores the employee's proposed last day, reason, and workflow status. Its approval history is represented by `ApprovalStep` rows.
- **AppSetting** stores JSON settings by key.
- **Notification** is a notification data model. The current app's task and attendance alert presentation is also managed client-side; do not assume every alert is persisted through this table.
- **AuditLog** stores actor/action/entity and optional before/after JSON.

Database structure evolves through Alembic revisions in `backend/alembic/versions/`. `alembic upgrade head` applies the current revisions.

## 7. API reference by feature

Every endpoint below is prefixed with `/api/v1`. Bodies and responses are JSON unless the route uploads or streams a photo. See `/docs` for the live OpenAPI schema and exact field definitions.

| Router prefix | Main routes | Purpose |
|---|---|---|
| `/auth` | `POST /login`, `POST /logout`, `GET /me`, `GET /realtime-identity`, optional `POST /neon/link` | Session creation, clearing, and current identity |
| `/attendance` | `POST /check-in`, `POST /check-out`, `POST /breaks/start`, `POST /breaks/{id}/end`, `GET /me`, `GET /team`, `GET/POST /regularizations`, `POST /regularizations/{id}/decision`, `POST /regularizations/{id}/delegate-to-hr`, `GET /config` | Punches, breaks, history, shift config, correction review |
| `/time-off` | `GET /balances/me`, `GET/POST /requests`, `POST /requests/{id}/decision`, `POST /requests/{id}/delegate-to-hr` | Leave, permission, WFH, balances, approval and delegation |
| `/tasks` | `GET /`, `POST /`, `PATCH /{id}` | List, assign, and update tasks |
| `/activities` | `GET /`, `GET /config`, `POST /`, `PATCH /{id}/remark` | Activity logs and manager remarks |
| `/employees`, `/teams` | `GET/POST /employees`, `PATCH /employees/{id}`, `GET/POST /teams`, `PATCH /teams/{id}` | Employee and team administration |
| `/organization` | `GET /tree`, `PATCH /employees/{id}/team` | Organization hierarchy and reporting changes |
| `/resignations` | `GET/POST /`, `POST /{id}/decision`, `POST /{id}/delegate-to-hr` | Resignation submission/review |
| `/policies`, `/news` | `GET/POST`, `PATCH /{id}` | Read and manage company content |
| `/events` | `GET/POST`, `PATCH/DELETE /{id}`, `POST /{id}/media`, `GET /{id}/media/{media_id}` | Event management and photos |

The route names above are relative to their feature prefix. For example, the full check-in route is `POST /api/v1/attendance/check-in`.

## 8. Core workflows and rules

### Attendance

1. The employee selects an enabled shift and work mode.
2. For office work, the browser must provide geolocation with valid latitude/longitude and reported accuracy of 50 meters or better. WFH does not collect location.
3. The API validates the active shift, team settings, manager shift assignment when required, existing attendance state, and any approved WFH requirement.
4. Check-in/check-out and breaks are stored as event rows and summarized on the attendance day.
5. At shift end, a scheduled job creates an absent day for active employees who have no attendance record. Existing rows are not overwritten.
6. A missed punch can be submitted as a regularization request; a correction becomes effective through the approval flow.

Default reference shifts are Shift 1 (09:30–18:30) and Shift 2 (13:00–22:00), each with an 8-hour target and a 60-minute break allowance. Late/grace behavior is implemented in the attendance rules; review those rules before changing payroll policy.

### Leave, permission, and WFH

1. A request is validated for date range, duration, required reason, leave code or permission minutes, and applicable balance/advance-notice rules.
2. A pending manager step is created and assigned to the configured team manager when one exists.
3. A Manager can decide only requests routed to that Manager's team.
4. HR/Admin must explicitly delegate a manager-unavailable request before HR can complete that manager step.
5. Approval writes ledger entries; balances are derived from the ledger. Rejection changes workflow status without a debit.

Current defaults: 0.5 CL plus 0.5 SL accrue monthly; WFH has a 4-day monthly limit; permission allowance is 120 minutes per month. Approved WFH beyond the configured limit may be converted to CL subject to available balance. Payroll treatment of permission excess that cannot be covered by leave requires company policy confirmation.

### Tasks and activity sheets

- Managers/Admins assign tasks. A Manager is limited to their team; an assignee must be active and belong to a team. Employees can update their own task status and must provide a reason when marking a task pending.
- The employee activity sheet records date, shift, start/end time, description, and optional manager remark. Times must be positive, within the selected shift, and must not overlap another activity for the same employee/day.
- Manager remarks are limited to the assigned team manager (Admin can also review).

### Events and images

- HR/Admin create, edit, publish, and delete events.
- Uploads are bounded by `MAX_UPLOAD_MB`; the API validates that files are readable JPEG, PNG, or WebP images using Pillow.
- Event media rows are associated with the event and files are stored under `MEDIA_DIR`. Production must use persistent storage if photos should survive container replacement.

## 9. Background jobs

The FastAPI lifespan starts an APScheduler `BackgroundScheduler` in `backend/app/main.py`. It registers:

- `close_ended_shifts`: every minute, creates missing absent records after the configured local shift end.
- `accrue_monthly_leave`: on the first day of each month at 00:15, adds 0.5 days for CL and 0.5 days for SL to active employees if the accrual row does not already exist.
- `close_financial_year`: April 1 at 00:30 by default, closes balances and applies carry-forward/reset rules based on tenure.

The job functions use idempotency checks so a repeat run avoids duplicate accrual/close rows. Because this scheduler runs inside the API process, a multi-worker/multi-instance production setup can run the jobs more than once. For horizontal scaling, move scheduled work to one dedicated worker or add a distributed lock/leader mechanism.

## 10. Local development

### Recommended Docker path

1. Install and start Docker Desktop.
2. Copy `.env.example` to `.env` and set a strong database password, a random `JWT_SECRET` (32+ characters), Admin login, and Admin password (14+ characters).
3. From the repository root:

   ```powershell
   docker compose up --build
   ```

4. Open the frontend at `http://localhost:8080`; API docs are at `http://localhost:8000/docs`.

The Compose file starts PostgreSQL, the API, and nginx frontend. The API container runs migrations and the bootstrap command before Uvicorn. Named volumes persist Postgres data and event media.

### Native development

Requires Node.js/npm, Python 3.12+, and PostgreSQL. Create a PostgreSQL database and role matching `DATABASE_URL`, then in one terminal:

```powershell
cd backend
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e .
alembic upgrade head
python -m app.bootstrap
uvicorn app.main:app --reload --port 8000
```

In a second terminal from the repository root:

```powershell
npm ci
npm run dev
```

Vite normally serves the app on `http://localhost:5173` and proxies `/api` to `http://127.0.0.1:8000` as configured in `vite.config.js`.

### Useful commands

```powershell
# Frontend production bundle
npm run build

# Backend unit/business-rule tests (run from backend)
py -m unittest discover -s tests -p "test_*.py"

# Apply database migrations (run from backend with DB configured)
alembic upgrade head

# Inspect the current migration revision (run from backend)
alembic current
```

## 11. Configuration reference

Values are loaded from environment variables; Pydantic settings also reads the root/backend `.env` files in local development. Never commit real credentials.

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | SQLAlchemy PostgreSQL URL; use `postgresql+psycopg://...` |
| `JWT_SECRET` | Secret used to sign application session JWTs |
| `JWT_EXPIRE_MINUTES` | Session lifetime; default is 480 minutes |
| `COOKIE_SECURE` | Adds Secure to the session cookie; enable with production HTTPS |
| `CORS_ORIGINS` | Comma-separated browser origins allowed by the API |
| `MEDIA_DIR` | Directory for event photo files |
| `MAX_UPLOAD_MB` | Event upload size cap; default is 8 MB |
| `COMPANY_TIMEZONE` | Scheduler/business timezone; default `Asia/Kolkata` |
| `FINANCIAL_YEAR_START_MONTH` | Configured financial-year start month; default April |
| `ATTEND_ADMIN_LOGIN` | Initial Admin login used by bootstrap |
| `ATTEND_ADMIN_PASSWORD` | Initial Admin password; bootstrap requires at least 14 characters |
| `NEON_AUTH_BASE_URL` | Optional Neon Auth base URL for external-token linking |
| `NEON_AUTH_JWKS_URL` | Optional Neon Auth key-set URL used to verify Neon tokens |

The app's `.env.example` files provide local examples. Use unique production secrets and the correct database/provider URL in the hosting dashboard.

## 12. Deployment model

### Docker Compose

The root `Dockerfile` has two stages: Node builds `dist`, and nginx serves the static output. `nginx.conf` proxies `/api/` to the Compose service named `api` and sends other paths to `index.html` for client-side navigation. `backend/Dockerfile` installs the Python package, exposes the API, applies migrations, bootstraps the initial Admin if configured, then starts Uvicorn on the host-provided `PORT` or 8000.

### Separate static frontend and API hosting

- Build the frontend with `npm ci && npm run build` and publish `dist`.
- Configure `public/_redirects` to proxy `/api/*` to the correct API service URL and to fall back to `index.html` for SPA paths.
- Deploy the API using `backend/Dockerfile` (backend folder as build context), with PostgreSQL and required environment variables.
- Keep frontend requests same-origin through the proxy so cookie sessions work cleanly.
- Set `COOKIE_SECURE=true` for HTTPS and persist `/app/media` if uploaded images need durability.

After changing a deployed project, changes only reach the public app after the updated code is committed/pushed to the deployed branch and the frontend/API hosts finish their builds. Frontend-only UI changes require frontend redeployment; backend endpoint or business-rule changes require API redeployment as well.

## 13. Testing and quality

`backend/tests/test_business_rules.py` uses `unittest` and an isolated SQLite database to exercise request validation, attendance location rules, and workflow behavior without writing to the production database. `backend/tests/http_workflows.py` is a manual/HTTP workflow helper; `MANUAL_TEST_PLAN.md` records end-to-end scenarios. The frontend has a production build command (`npm run build`) that checks the Vite compilation pipeline.

For a complete change, consider checking: frontend build; backend unit suite; fresh database migration; manual sign-in for each role; attendance check-in/out and WFH; leave/approval/delegation; activity report; task assignment alert; event/photo CRUD; desktop and mobile layout.

## 14. Security and operational considerations

- Use HTTPS, a long random `JWT_SECRET`, secure cookies, and unique database credentials.
- Keep server-side role checks on every protected mutation. UI visibility alone is not authorization.
- Avoid logging passwords, raw session tokens, database URLs, or unnecessary precise location data.
- Office attendance stores coordinates and reported accuracy; obtain appropriate employee notice/consent and set retention rules.
- Back up PostgreSQL and persistent media, and test restores.
- Restrict CORS to actual origins when the frontend calls the API cross-origin. A same-origin proxy is generally simpler for cookie auth.
- The example initial Admin is only for local setup. Set a unique production password and provision accounts through protected admin flows.
- Review request/leave rules and payroll treatment with HR before using balances as payroll input.
- The in-process scheduler is appropriate for a single API process; multiple replicas need single-run job coordination.

## 15. Interview preparation

### 60-second project explanation

> “I built Attendrix, a role-based attendance and people-operations portal. The frontend is React with Vite, and it talks to a FastAPI REST API backed by PostgreSQL through SQLAlchemy. The API uses cookie-based JWT sessions, Argon2 password hashes, Pydantic validation, and server-side role/team authorization. Core workflows include location-validated office punches, WFH without location capture, leave and permission ledgers, manager approvals with explicit HR fallback delegation, task assignment, activity sheets, and company events. Alembic manages schema changes, Docker Compose runs the full stack locally, and the API includes scheduled jobs for attendance closing and leave accrual. I focused on keeping business rules in the API and recording sensitive workflow changes in an audit log.”

Only claim features you can demonstrate and explain. Be ready to show one end-to-end workflow and walk through its API, database rows, permission check, and failure cases.

### Likely interview questions and strong answer outlines

1. **Why split the frontend and API?**
   - React handles rendering and interactive forms; FastAPI owns validation, authorization, and business rules.
   - The API can serve the React client and other clients through a documented HTTP contract.
   - It also allows frontend and backend deployment/builds to be handled independently.

2. **How does authentication work?**
   - Passwords are verified with Argon2 hashes, never compared/stored as plaintext.
   - Successful login creates a signed JWT with subject and expiry and sets an HTTP-only cookie.
   - Each request verifies the token and reloads the active user. Logout expires the cookie.
   - HTTPS deployments should set `COOKIE_SECURE=true`; secrets live in environment settings.

3. **How do you prevent an employee from reading another employee's records?**
   - The API scopes queries based on role and employee/team IDs from the authenticated DB user.
   - Mutations validate that the caller owns the row or is the assigned team manager/authorized HR/Admin.
   - UI route visibility is only presentation; API checks enforce actual security.

4. **Why use a ledger for leave balance?**
   - Every accrual, debit, reversal, or carry-forward remains explainable as an entry.
   - The balance is reproducible by summing entries at a date, which helps audit and correction.
   - Request approval creates a debit rather than silently overwriting a total.

5. **How do you prevent invalid attendance punches?**
   - Validate active shift/team configuration, current attendance state, and work mode.
   - Office requires valid coordinates and location accuracy within policy; WFH requires no coordinates.
   - Constraints/unique keys protect important invariants in the database as well as API logic.

6. **Why store both punch events and daily totals?**
   - Punch rows preserve the source events and location context.
   - Daily aggregates simplify dashboards and history queries.
   - Aggregates must be updated consistently with source events and can be recalculated if rules change.

7. **How does manager fallback work?**
   - Requests route to the team's configured manager.
   - HR/Admin records an explicit delegation and reason when that manager is unavailable.
   - HR authorization checks the delegation state, preserving the approval trail.

8. **How are database changes deployed?**
   - Alembic revision files describe schema changes; `alembic upgrade head` brings a database forward.
   - The API container applies migrations before serving.
   - A production rollout should back up data, test the migration, and consider compatibility during rolling deploys.

9. **What does the background scheduler do? What is its scaling concern?**
   - It closes missing attendance days and performs monthly/financial-year leave jobs.
   - Jobs include duplicate checks, but an in-process scheduler starts in each API process.
   - Multiple replicas can duplicate runs; use one worker or distributed locking when scaling out.

10. **How does the app handle errors?**
    - Pydantic/FastAPI return validation and HTTP errors; the frontend API wrapper extracts `detail` and raises a JavaScript error.
    - Views catch errors and display them through the shared notification UI.
    - Business failures use explicit status codes/messages instead of silent success.

11. **What would you improve next?**
    - Add durable server-side notification delivery/realtime transport instead of relying on browser polling for some alerts.
    - Add structured request IDs/logging, metrics, health/readiness checks, and database connection/retry observability.
    - Move scheduled tasks to a dedicated worker with a distributed lock before horizontal scaling.
    - Expand API integration tests and browser tests for critical role-specific flows.
    - Formalize data-retention, location-consent, and payroll-policy requirements with stakeholders.

### Demo plan for an interview

1. Sign in as Admin and create a team and manager.
2. Add an employee and show their team/role in the organization chart.
3. Sign in as that employee and check in (WFH avoids geolocation setup for a quick demo; office mode demonstrates location validation).
4. Submit a leave/WFH request and show it appears for the assigned manager.
5. Sign in as Manager, approve it, and explain the ledger/approval step.
6. Assign a task and demonstrate the employee alert/status workflow.
7. Show the API docs, one SQLAlchemy model/constraint, and an Alembic migration.

### Topics to review before the interview

- HTTP methods/status codes, cookies, JWT signing, CSRF considerations, CORS, and HTTPS.
- SQL joins, foreign keys, unique/check constraints, transactions, indexes, and isolation.
- React state/effects, controlled forms, polling cleanup, error/loading states, and responsive CSS.
- Pydantic validation, FastAPI dependencies, SQLAlchemy sessions, and exception handling.
- Idempotency, retries, timezones, background jobs, and multi-instance coordination.
- Tradeoffs between derived values and stored aggregates, and how to test business rules.

## 16. Known boundaries to explain honestly

- The app is an operational prototype with configurable business rules; payroll/legal policy must be confirmed by the company.
- Some alerts are client-side/poll-based, so they are not guaranteed durable push notifications across devices or while a user is offline.
- Event image files need persistent storage; a container's ephemeral filesystem is not a durable media store.
- In-process scheduled jobs need coordination if the API is run in multiple replicas.
- The frontend uses a small API helper and local page state rather than a separate routing/data-cache framework; this keeps the project straightforward but may need refactoring as it grows.

## 17. Suggested code-reading order

1. `src/App.jsx` and `src/api.js` — learn the shell, session handling, and API client.
2. `backend/app/main.py` and `backend/app/api/auth.py` — learn FastAPI startup, dependencies, and session auth.
3. `backend/app/models.py` — map entities and relationships.
4. `backend/app/api/attendance.py` — trace a domain-heavy workflow and its validation.
5. `backend/app/api/requests.py` — understand ledgers, approvals, and fallback delegation.
6. `backend/app/services/audit.py` and `backend/app/jobs.py` — learn audit and scheduled operations.
7. `backend/alembic/versions/` and `backend/tests/` — see how schema evolution and business behavior are checked.
8. A representative UI such as `src/views/Attendance.jsx` or `src/views/Organization.jsx` — trace the full UI-to-database round trip.

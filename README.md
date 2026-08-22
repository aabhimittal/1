# Pulse — full-stack habit tracker

A small but complete end-to-end web app: track habits on whatever schedule they
actually run on, check them off in your own time zone, and watch streaks and a
GitHub-style heatmap grow.

| Layer    | Stack                                             |
| -------- | ------------------------------------------------- |
| Backend  | Django 5 + Django REST Framework (SQLite)         |
| Frontend | Next.js 15 (App Router, TypeScript, React 19)     |
| Infra    | Docker Compose, GitHub Actions CI                 |

## Features

- **Flexible schedules** — a habit can run every day, on chosen weekdays, every
  N days, or *N times per week*. Streaks follow the schedule: a Mon/Wed/Fri
  habit doesn't lose its streak every Tuesday, and a "3× per week" habit counts
  streaks in **weeks**, because the user picks the days.
- **Per-habit time zones** — every habit stores an IANA zone and resolves
  "today" in it. Checking in at 10pm in Los Angeles files under that day, not
  tomorrow's UTC date.
- **Streak freezes** — an optional monthly budget where each freeze absorbs one
  missed day. Computed during the streak walk rather than stored, so the same
  history always gives the same answer and there is no nightly job to run.
- **Insights** — per-weekday completion rates, best/worst day, momentum against
  the previous window, and an at-risk feed of what breaks if today is missed.
- **Offline sync** — batch check-ins in one request, each reporting its own
  outcome so one bad row doesn't discard the rest.
- **Idempotent writes** — clients send an `Idempotency-Key`; a retried toggle
  replays the original outcome instead of flipping it back.
- **Export / import** — versioned JSON, deterministically ordered so backups
  diff cleanly. Importing the same file twice changes nothing.
- **One-tap check-ins** — toggle today or any past day; future dates, duplicates
  and absurd backfills are rejected.
- **Dashboard** — progress against what's *due* today, per-habit 7-day strip,
  rest-day and at-risk badges, optimistic UI.
- **Demo seed** — `python manage.py seed_demo` generates ~90 days of history
  across all four schedule kinds.

## Architecture

```
browser ──► Next.js (:3000) ── /api/* rewrite ──► Django (:8000)
              app/            (server-side proxy,     └─ habits app
              components/      no CORS in browser)       ├─ models.py     Habit, CheckIn, IdempotencyRecord
              lib/api.ts                                 ├─ schedule.py   due days, streaks, freezes
                                                         ├─ clock.py      the only reader of wall time
                                                         ├─ insights.py   weekday stats, momentum, risk
                                                         └─ views.py      REST endpoints
```

The Next.js server proxies `/api/*` to Django (see `frontend/next.config.ts`),
so the browser only ever talks to one origin. `django-cors-headers` is also
configured in case you want to call the API directly from the browser.

### Design notes

**One clock.** Everything that needs "now" goes through `habits/clock.py`, so
tests can freeze time by patching a single function. Day-boundary bugs are the
entire genre of bug this app is exposed to, and they are untestable when
`timezone.now()` is scattered across the code.

**Schedules decide streaks.** `habits/schedule.py` owns which days a habit is
due and how a run is counted, with no ORM or HTTP in sight. Weekly targets are
the interesting case: an unfinished week that can still be met is *pending*
(it neither counts nor breaks), while a week that can no longer be met breaks
the streak straight away rather than reporting a number that quietly
disappears on Monday.

**Validation lives on the model.** `Habit.clean()` is the single source of
truth, called from `save()` and reused by the serializer, so the admin, a
management command and a shell session are held to the same rules as the API.
A Django `ValidationError` escaping into a view becomes a 400, and an
`IntegrityError` becomes a 409 (`habits/errors.py`).

## Quick start (local)

Backend:

```bash
cd backend
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo --timezone America/Los_Angeles   # optional demo data
python manage.py runserver   # http://localhost:8000
```

Frontend (in a second terminal):

```bash
cd frontend
npm install
npm run dev                  # http://localhost:3000
```

Open http://localhost:3000.

## Quick start (Docker)

```bash
docker compose up --build
```

Frontend on http://localhost:3000, API on http://localhost:8000.

## API reference

| Method | Path                          | Description                                    |
| ------ | ----------------------------- | ---------------------------------------------- |
| GET    | `/api/summary/`               | Dashboard payload; `?tz=`, `?due_only=1`, ETag |
| GET    | `/api/insights/`              | At-risk feed and trends; `?window=`            |
| GET    | `/api/habits/`                | List habits (`?include_archived=1`, `?due_only=1`) |
| POST   | `/api/habits/`                | Create a habit (name, schedule, timezone, …)   |
| GET    | `/api/habits/{id}/`           | Habit detail with live streak state            |
| PATCH  | `/api/habits/{id}/`           | Update (e.g. `{"archived": true}`)             |
| DELETE | `/api/habits/{id}/`           | Delete habit and its history                   |
| GET    | `/api/habits/{id}/checkins/`  | List check-ins                                 |
| POST   | `/api/habits/{id}/checkins/`  | Add a check-in (`409` on duplicate)            |
| POST   | `/api/habits/{id}/toggle/`    | Toggle a date (default: the habit's local today) |
| GET    | `/api/habits/{id}/stats/`     | Streaks, totals, `?days=` history window       |
| GET    | `/api/habits/{id}/insights/`  | Weekday breakdown, momentum, risk              |
| POST   | `/api/sync/`                  | Batch check-in operations (offline replay)     |
| GET    | `/api/export/`                | Full JSON snapshot                             |
| POST   | `/api/import/`                | Restore a snapshot (`merge` or `replace`)      |
| DELETE | `/api/checkins/{id}/`         | Remove a check-in                              |

### Schedule fields

`schedule_type` selects which of the remaining fields matter:

| `schedule_type`  | Uses            | Example                              |
| ---------------- | --------------- | ------------------------------------ |
| `daily`          | —               | `{"schedule_type": "daily"}`         |
| `weekdays`       | `weekdays`      | `{"weekdays": [0, 2, 4]}` (Mon=0)    |
| `interval`       | `interval_days` | `{"interval_days": 3}` from `start_date` |
| `weekly_target`  | `weekly_target` | `{"weekly_target": 3}` — streaks count weeks |

`timezone` (IANA, default `UTC`) and `freeze_budget` (freezes per calendar
month, default `0`) apply to every kind.

### Idempotent requests

Send `Idempotency-Key: <unique-string>` with `POST /api/sync/` or a toggle. The
first request's outcome is stored and replayed for any retry carrying the same
key, with `Idempotent-Replay: true` on the response. Reusing a key with a
different body is a `409` rather than a silently wrong replay. Records are
append-only — expire them with:

```bash
python manage.py purge_idempotency --hours 24
```

## Configuration

| Variable                | Default            | Notes                                       |
| ----------------------- | ------------------ | ------------------------------------------- |
| `DJANGO_SECRET_KEY`     | dev-only key       | **Required** when `DJANGO_DEBUG=0`; startup fails without it |
| `DJANGO_DEBUG`          | `1`                | `0` also enables secure-cookie/HSTS settings |
| `DJANGO_ALLOWED_HOSTS`  | `localhost,127.0.0.1` | Comma-separated                          |
| `DJANGO_DB_PATH`        | `backend/db.sqlite3` | SQLite file location                      |
| `THROTTLE_ANON`         | `600/min`          | General per-IP rate limit                   |
| `THROTTLE_SYNC`         | `60/min`           | Tighter limit for `/api/sync/` and `/api/import/` |
| `CORS_ALLOWED_ORIGINS`  | `localhost:3000`   | Only needed for direct browser→Django calls |
| `API_URL` (frontend)    | `http://localhost:8000` | Proxy target for the `/api/*` rewrite  |

## Tests

```bash
cd backend && python manage.py test   # 239 tests
cd frontend && npm run build          # type-checks and builds the app
```

The backend suite is organised by concern, and deliberately concentrates on the
cases that only show up in production:

| Module                | Covers                                                        |
| --------------------- | ------------------------------------------------------------- |
| `test_schedules.py`   | Due-day arithmetic and streaks for all four kinds; leap days, year and ISO-week boundaries, lookback bounds |
| `test_timezones.py`   | Cross-date-line disagreement, DST 23/25-hour days, 30- and 45-minute offsets, a day with no local midnight, withdrawn zones |
| `test_freezes.py`     | Monthly budgets, exhaustion, refresh across months, and freezes never inflating the record |
| `test_hardening.py`   | Malformed query strings, unicode and emoji, backfill bounds, forced write races, query-count budgets, ETags, rate limits |
| `test_sync.py`        | Partial batch failure, replay under a repeated key, key reuse with a changed body, in-flight claims |
| `test_portability.py` | Export/import round-trip, double-import as a no-op, transactional `replace` |
| `test_insights.py`    | Weekday breakdown, deterministic tie-breaks, momentum, risk reasons |
| `test_api.py`         | Endpoint behaviour end to end, including ten years of history |

Both suites run in CI on every push and pull request, along with a check that
no model change is missing its migration (`.github/workflows/ci.yml`).

## Project layout

```
backend/
  config/            Django project (settings, urls, wsgi/asgi)
  habits/
    clock.py         the single reader of wall-clock time
    schedule.py      due days, streaks, freezes
    insights.py      weekday stats, momentum, risk assessment
    idempotency.py   replay protection for retried writes
    errors.py        ValidationError → 400, IntegrityError → 409
    params.py        query-string parsing that 400s instead of 500ing
    throttling.py    per-scope rate limits
    models.py serializers.py views.py urls.py
    management/commands/   seed_demo, purge_idempotency
    tests/           239 tests across eight modules
frontend/
  app/               App Router pages (dashboard, habit detail)
  components/        HabitCard, WeekStrip, Heatmap, ScheduleFields, InsightsPanel
  lib/api.ts         Typed API client with idempotent writes
docker-compose.yml
.github/workflows/ci.yml
```

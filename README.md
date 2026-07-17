# Pulse — full-stack habit tracker

A small but complete end-to-end web app: track daily habits, check them off,
and watch streaks and a GitHub-style heatmap grow.

| Layer    | Stack                                             |
| -------- | ------------------------------------------------- |
| Backend  | Django 5 + Django REST Framework (SQLite)         |
| Frontend | Next.js 15 (App Router, TypeScript, React 19)     |
| Infra    | Docker Compose, GitHub Actions CI                 |

## Features

- **Habits CRUD** — create, edit, archive, and delete habits with emoji + color.
- **One-tap check-ins** — toggle today (or any past day) done/undone; future
  dates and duplicates are rejected by the API.
- **Streaks** — current streak (an unfinished *today* doesn't break it),
  longest streak, total check-ins, and 30-day completion rate.
- **Dashboard** — today's progress bar, per-habit 7-day strip, optimistic UI.
- **Habit detail** — stat tiles and a 13-week contribution heatmap.
- **Demo seed** — `python manage.py seed_demo` generates ~90 days of history.

## Architecture

```
browser ──► Next.js (:3000) ── /api/* rewrite ──► Django (:8000)
              app/            (server-side proxy,     └─ habits app
              components/      no CORS in browser)       ├─ /api/habits/            CRUD
              lib/api.ts                                 ├─ /api/habits/:id/toggle/ check/uncheck a date
                                                         ├─ /api/habits/:id/stats/  streaks + history
                                                         └─ /api/summary/           dashboard payload
```

The Next.js server proxies `/api/*` to Django (see `frontend/next.config.ts`),
so the browser only ever talks to one origin. `django-cors-headers` is also
configured in case you want to call the API directly from the browser.

## Quick start (local)

Backend:

```bash
cd backend
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo   # optional demo data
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

| Method | Path                          | Description                                  |
| ------ | ----------------------------- | -------------------------------------------- |
| GET    | `/api/summary/`               | Dashboard: today's progress + 7-day strips   |
| GET    | `/api/habits/`                | List habits (`?include_archived=1` for all)  |
| POST   | `/api/habits/`                | Create a habit                               |
| GET    | `/api/habits/{id}/`           | Habit detail (streak, checked_today)         |
| PATCH  | `/api/habits/{id}/`           | Update (e.g. `{"archived": true}`)           |
| DELETE | `/api/habits/{id}/`           | Delete habit and its history                 |
| GET    | `/api/habits/{id}/checkins/`  | List check-ins                               |
| POST   | `/api/habits/{id}/checkins/`  | Add a check-in (`409` on duplicate)          |
| POST   | `/api/habits/{id}/toggle/`    | Toggle a date (default today; `400` future)  |
| GET    | `/api/habits/{id}/stats/`     | Streaks, totals, `?days=` history window     |
| DELETE | `/api/checkins/{id}/`         | Remove a check-in                            |

## Tests

```bash
cd backend && python manage.py test   # 14 tests: streak logic + API behavior
cd frontend && npm run build          # type-checks and builds the app
```

Both run in CI on every push and pull request (`.github/workflows/ci.yml`).

## Project layout

```
backend/
  config/            Django project (settings, urls, wsgi/asgi)
  habits/            App: models, serializers, views, urls, tests
    management/commands/seed_demo.py
frontend/
  app/               App Router pages (dashboard, habit detail)
  components/        HabitCard, WeekStrip, Heatmap, NewHabitForm
  lib/api.ts         Typed API client
docker-compose.yml
.github/workflows/ci.yml
```

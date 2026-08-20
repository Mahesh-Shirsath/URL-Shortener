# Architecture — URL Shortener Learning Lab

One-page mental model of the system as built. For day-to-day commands see [RUNNING.md](./RUNNING.md); for the teach-by-building path see [LEARNING.md](./LEARNING.md); for the locked build checklist see [SPEC.md](./SPEC.md); for domain terms see [CONTEXT.md](./CONTEXT.md).

---

## 1. What it is

A **multi-user URL shortener**:

- Authenticated users create and list their short links.
- Anyone can **Resolve** a short code via HTTP **302** redirect.
- Clicks are counted (Redis hot path + Postgres durable total).
- Target URL lookups use **Redis cache-aside** in front of Postgres.
- A small React SPA provides register/login + analytics table.
- Locust compares Resolve latency with cache on vs off.

**Not in scope:** vanity codes, Alembic, OAuth, rate limiting, K8s/multi-region, refresh tokens, update/delete of links.

---

## 2. High-level diagram

```text
                    ┌─────────────┐
   Browser SPA      │  Vite :5173 │  Bearer JWT in localStorage
   (React)          └──────┬──────┘
                           │ CORS
                           ▼
┌──────────┐         ┌─────────────────────────────┐
│  Locust  │────────►│  FastAPI (Uvicorn) :8000     │
└──────────┘         │  sync SQLAlchemy + def routes│
                     └───────┬─────────────┬────────┘
                             │             │
              CACHE_ENABLED  │             │
              fail-open      ▼             ▼
                     ┌──────────────┐  ┌──────────────┐
                     │ Redis :6379  │  │ Postgres :5432│
                     │ URL cache    │  │ users         │
                     │ click INCR   │  │ short_links   │
                     │ dirty set    │  │ (SoT)         │
                     └──────────────┘  └──────────────┘
```

**Source of truth:** PostgreSQL. Redis accelerates reads and buffers click increments; it is not durable SoT.

---

## 3. Stack

| Layer | Choice |
| --- | --- |
| API | FastAPI, sync SQLAlchemy 2, plain `def` endpoints (threadpool) |
| DB | PostgreSQL 16 |
| Cache / counters | Redis 7, redis-py |
| Auth | `pwdlib` Argon2, PyJWT HS256, access token ~30 min |
| SPA | Vite + React + React Router (`frontend/`) |
| Load | Locust (`loadtests/`) |
| Schema | `create_all` on lifespan (no Alembic) |
| Local runtime | Docker Compose: `api` + `db` + `redis` (SPA runs on host) |

---

## 4. Repository map

```text
app/
  main.py           # FastAPI app, CORS, lifespan (create_all + click flush loop)
  database.py       # engine, SessionLocal, get_db
  models.py         # User, ShortLink
  schemas.py        # Pydantic request/response models
  auth.py           # hash/verify, JWT, OAuth2PasswordBearer, get_current_user
  redis_client.py   # CACHE_ENABLED, cache-aside helpers, fail-open
  clicks.py         # INCR/dirty, pending merge, flush_dirty_clicks
  routers/
    auth.py         # /auth/register, /token, /users/me
    urls.py         # /urls, /r/{short_code}
frontend/           # SPA
loadtests/          # Locust
tests/              # pytest (CACHE_ENABLED=false in fixtures)
```

---

## 5. Domain model

| Term | Meaning |
| --- | --- |
| **User** | Account identified by email; owns short links |
| **Short link** | Mapping short code → target URL + click count |
| **Short code** | Opaque 7-char `[A-Za-z0-9]` path segment |
| **Target URL** | Destination HTTPS/HTTP URL |
| **Resolve** | Public `GET /r/{short_code}` → 302 + `Location` |
| **Click** | One counted Resolve |

### Postgres tables

**`users`:** `id`, `email` (unique), `hashed_password`, `created_at`  
**`short_links`:** `id`, `short_code` (unique), `target_url` (≤2048), `click_count`, `owner_id` → users, `created_at`

Short codes: `secrets` random; on unique conflict retry ≤ 5, then 500.

---

## 6. HTTP API

Errors use FastAPI default `{"detail": ...}`.

| Method | Path | Auth | Success |
| --- | --- | --- | --- |
| `POST` | `/auth/register` | no | `201` `{id, email}` |
| `POST` | `/token` | no (form: `username`=email, `password`) | `200` `{access_token, token_type}` |
| `GET` | `/users/me` | Bearer | `200` `{id, email}` |
| `POST` | `/urls` | Bearer | `201` `{id, short_code, target_url, click_count, created_at}` |
| `GET` | `/urls` | Bearer | `200` array (mine only, newest first; click_count may include live Redis) |
| `GET` | `/r/{short_code}` | no | `302` + `Location` (+ `X-Cache: HIT\|MISS`) |
| `GET` | `/health` | no | `{"status":"ok"}` |

| Failure | Status |
| --- | --- |
| Bad/missing token | 401 |
| Unknown short code | 404 |
| Email taken | 409 |
| Validation | 422 |
| Bad login | 401 |

No update/delete of short links. Resolve is under `/r/...` so it does not collide with `/token`, `/docs`, `/auth`, …

---

## 7. Auth design

1. Register stores **Argon2 hash only** (`pwdlib`).
2. Login uses OAuth2 password form; email goes in the **`username`** field (OAuth2 requirement).
3. Access JWT: HS256, claim `sub` = string user id, ~30 minutes, `Authorization: Bearer`.
4. Protected routes depend on `get_current_user`.
5. SPA keeps the token in **`localStorage`** (convenient for the lab; XSS-sensitive — not a production recommendation).

---

## 8. Request paths (core)

### Create short link (authenticated)

```text
POST /urls { url }
  → validate HttpUrl
  → generate short_code (retry on UNIQUE)
  → INSERT short_links (owner_id = current user)
  → 201 ShortLinkPublic
```

### Resolve (public) — when `CACHE_ENABLED=true` and Redis up

```text
GET /r/{code}
  → GET cache:url:{code}
       HIT  → use cached target; set X-Cache: HIT
       MISS → SELECT Postgres → 404 or SET cache:url:{code} EX 300 → X-Cache: MISS
  → INCR clicks:{code}; SADD clicks:dirty {code}
  → 302 Location: target
```

If Redis is down or `CACHE_ENABLED=false`: skip cache/INCR; load from Postgres; **SQL** `click_count = click_count + 1` (fail open / Locust baseline).

### List (authenticated)

```text
GET /urls
  → SELECT mine ORDER BY created_at DESC
  → click_count_display = postgres.click_count + Redis GET clicks:{code} (or 0)
```

---

## 9. Redis keys and flush

| Key | Role | TTL |
| --- | --- | --- |
| `cache:url:{short_code}` | Cached target URL string | **300s** |
| `clicks:{short_code}` | Unflushed click delta | none (until flush) |
| `clicks:dirty` | Set of codes with pending deltas | n/a |

**Flush** (lifespan, every **5s** + on shutdown):

1. `SMEMBERS clicks:dirty`
2. Per code: atomic `GETDEL clicks:{code}` → `UPDATE short_links SET click_count = click_count + :delta`
3. `SREM` from dirty on success
4. If Postgres fails after harvest: `INCRBY clicks:{code} :delta` (restore), leave dirty

Sync Redis/DB work from the async lifespan loop runs via `asyncio.to_thread`.

---

## 10. Configuration

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | SQLAlchemy Postgres URL (`db` host inside Compose) |
| `TEST_DATABASE_URL` | Pytest DB on localhost |
| `REDIS_URL` | redis-py URL (`redis` host inside Compose) |
| `SECRET_KEY` | JWT signing key |
| `CACHE_ENABLED` | `true`/`false` — toggles Redis cache + Redis click path |
| `VITE_API_BASE_URL` | SPA → API base |
| `VITE_PUBLIC_BASE_URL` | Display `{base}/r/{code}` |

Compose services: **api :8000**, **db :5432**, **redis :6379**. SPA is **not** in Compose (`npm run dev` on :5173).

---

## 11. Frontend architecture

Routes:

- `/register`, `/login` — public
- `/` — protected (create form + links table); no token → `/login`

API client (`frontend/src/api.ts`): JSON register, form login, Bearer on `/urls` and `/users/me`. CORS on the API allows `http://localhost:5173`.

---

## 12. Testing and load

**Pytest** (`tests/`): savepoint-rollback fixtures; `CACHE_ENABLED=false` so tests do not depend on Redis. Covers register/token, create/list, ownership, 302 + SQL clicks, 404.

**Locust** (`loadtests/locustfile.py`):

- `on_start`: register + token + seed URL
- Tasks: create (weight 1) / resolve (weight 10), `allow_redirects=False`
- A/B: same run with `CACHE_ENABLED=true` then `false` (restart API)

Example lab result (20 users, 45s): Resolve median ~17 ms (cache on) vs ~22 ms (cache off) — small gap locally because Postgres is already fast; caching matters more under heavier DB pressure.

---

## 13. Design decisions worth remembering

| Decision | Why |
| --- | --- |
| Postgres SoT + Redis cache/counters | Teaches cache-aside and dual-store consistency; Redis persistence alone is the wrong lesson here |
| `/r/{code}` not bare `/{code}` | Avoids colliding with `/token`, `/docs`, `/auth` |
| 302 not 301 | Temporary redirect keeps traffic (and click counting) on the short URL |
| Sync SQLAlchemy + `def` | Matches FastAPI SQL tutorial; avoids async/greenlet complexity early |
| Access token only | Enough for SPA auth without a refresh-token subplot |
| Fail open if Redis down | Shortener stays available; counts/cache degrade gracefully |
| List merges DB + Redis | SPA shows live-ish clicks before flush |
| Single Uvicorn worker in Compose | One variable at a time for Locust A/B |

---

## 14. Learning sequence (how the architecture was taught)

1. Compose + health  
2. JWT auth  
3. Owned links + 302 + Postgres clicks  
4. SPA + CORS  
5. Redis URL cache-aside  
6. Redis `INCR` + lifespan flush  
7. Locust evidence (cache on/off)

Build toward [SPEC.md](./SPEC.md); learn via [LEARNING.md](./LEARNING.md).

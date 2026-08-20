# Spec — URL Shortener Learning Lab

**Status:** buildable end-state (wayfinder destination locked)  
**Map:** [map.md](./map.md) · **Curriculum:** [LEARNING.md](../../LEARNING.md) · **Runbook:** [RUNNING.md](../../RUNNING.md) · **Glossary:** [CONTEXT.md](../../CONTEXT.md)

A builder should implement this document without further design questions. Teach-by-building still follows LEARNING.md phases; this spec is the **finished** lab.

---

## 1. Goal

Multi-user URL shortener: JWT auth, owned short links, public 302 Resolve, click counts, Redis cache-aside + click flush, React/Vite SPA, Docker Compose, Locust A/B (cache on/off).

---

## 2. Stack


| Layer  | Choice                                                     |
| ------ | ---------------------------------------------------------- |
| API    | FastAPI, sync SQLAlchemy 2, `def` endpoints                |
| DB     | PostgreSQL 16 (`postgres:16-alpine`)                       |
| Cache  | Redis 7 (`redis:7-alpine`), redis-py sync client           |
| Auth   | `pwdlib[argon2]`, PyJWT HS256, access token only (~30 min) |
| SPA    | Vite + React + React Router in `frontend/`                 |
| Load   | Locust in `loadtests/`                                     |
| Schema | `create_all` on lifespan (no Alembic)                      |


---

## 3. Repo layout

```text
/
├── app/
│   ├── main.py              # FastAPI app + lifespan (create_all, flush loop, Redis/DB)
│   ├── database.py          # engine, SessionLocal, get_db
│   ├── models.py            # User, ShortLink
│   ├── schemas.py           # Pydantic v2
│   ├── auth.py              # hash, JWT, oauth2, get_current_user
│   ├── redis_client.py      # connection helper; respect CACHE_ENABLED
│   ├── clicks.py            # INCR/dirty + drain flush helpers
│   └── routers/
│       ├── auth.py          # register, me (token may live here or main)
│       └── urls.py          # POST/GET /urls, GET /r/{short_code}
├── frontend/                # Vite React SPA
├── loadtests/
│   └── locustfile.py
├── tests/                   # pytest from end of phase 3 onward
├── docker-compose.yml
├── Dockerfile
├── .env.example
├── requirements.txt
├── LEARNING.md
├── RUNNING.md
└── CONTEXT.md
```

Exact internal module split may vary slightly; public behavior must match this spec.

---

## 4. Data model

### `users`


| Column            | Type               | Notes                           |
| ----------------- | ------------------ | ------------------------------- |
| `id`              | int PK             | JWT `sub` = `str(id)`           |
| `email`           | str UNIQUE indexed |                                 |
| `hashed_password` | str                | Argon2 via pwdlib; never return |
| `created_at`      | datetime           |                                 |


### `short_links`


| Column        | Type                  | Notes                              |
| ------------- | --------------------- | ---------------------------------- |
| `id`          | int PK                |                                    |
| `short_code`  | str UNIQUE indexed    | length 7, `[A-Za-z0-9]`            |
| `target_url`  | String(2048)          | from Pydantic `HttpUrl`            |
| `click_count` | int default 0         | durable total (flushed from Redis) |
| `owner_id`    | FK → users.id indexed |                                    |
| `created_at`  | datetime              |                                    |


No UNIQUE on `target_url`. Short code: `secrets` random; on unique violation retry ≤ 5 then 500.

---

## 5. HTTP API

Errors: FastAPI default `{"detail": ...}`.

### Auth


| Method | Path             | Auth   | Body                                             | Success                                    |
| ------ | ---------------- | ------ | ------------------------------------------------ | ------------------------------------------ |
| POST   | `/auth/register` | no     | `{email, password}`                              | 201 `{id, email}`                          |
| POST   | `/token`         | no     | form `username`+`password` (email in `username`) | 200 `{access_token, token_type: "bearer"}` |
| GET    | `/users/me`      | Bearer | —                                                | 200 `{id, email}`                          |


### Short links


| Method | Path              | Auth   | Body    | Success                                                                                                                 |
| ------ | ----------------- | ------ | ------- | ----------------------------------------------------------------------------------------------------------------------- |
| POST   | `/urls`           | Bearer | `{url}` | 201 `{id, short_code, target_url, click_count, created_at}`                                                             |
| GET    | `/urls`           | Bearer | —       | 200 array (mine only, newest first); `click_count` = Postgres + Redis live (or Postgres-only if Redis down / cache off) |
| GET    | `/r/{short_code}` | no     | —       | 302 `Location: target_url`                                                                                              |


No update/delete.


| Failure            | Status |
| ------------------ | ------ |
| Bad/missing token  | 401    |
| Not allowed        | 403    |
| Unknown short code | 404    |
| Email taken        | 409    |
| Validation         | 422    |
| Bad login          | 401    |


CORS: allow origin `http://localhost:5173` (credentials not required for Bearer-in-header).

---

## 6. Redis behavior

Env: `**CACHE_ENABLED**` (`true`/`false`). When `false`, skip all Redis read/write on the request path (Postgres-only Resolve and clicks via SQL `UPDATE` **or** skip increment if phase-6 final design assumes Redis — **final end-state:** when cache disabled, increment `click_count` in Postgres on Resolve so Locust still has counts; when cache enabled, use Redis INCR + flush and do **not** hot-path SQL increment).

### When `CACHE_ENABLED=true`

**Resolve:**

1. `GET cache:url:{code}` → on miss load Postgres → `SET` TTL **300s** → 404 if missing
2. `INCR clicks:{code}`; `SADD clicks:dirty {code}`
3. Return 302

**Flush (lifespan):** every **5s** + on shutdown: for each dirty code, `GETDEL` (or `SET … 0 GET`) → `UPDATE click_count = click_count + delta` → `SREM` dirty; on DB failure after harvest, `INCRBY` delta back.

**Redis down:** fail open — Postgres lookup; skip cache/INCR; log warning; list uses Postgres only.

### Keys

- `cache:url:{short_code}` — URL string, TTL 300s  
- `clicks:{short_code}` — counter, no TTL  
- `clicks:dirty` — set of codes

---

## 7. Lifespan

On startup: connect DB/Redis as needed; `create_all`; start flush task if cache enabled.  
On shutdown: final drain; close connections.

Use `asyncio.to_thread` (or equivalent) if calling sync redis/DB from async lifespan loop.

---

## 8. SPA (`frontend/`)

Routes: `/register`, `/login`, `/` (protected: create + table). Unauthed `/` → `/login`.

- Token: `localStorage`; `Authorization: Bearer`
- Env: `VITE_API_BASE_URL`, `VITE_PUBLIC_BASE_URL` (display `{PUBLIC}/r/{short_code}`)
- Not served by Compose; `npm run dev` on `:5173`

---

## 9. Docker Compose

Services: `db`, `redis`, `api` as in ticket 08 answer. Single Uvicorn worker. `.env` includes at least:

- `DATABASE_URL`
- `REDIS_URL`
- `SECRET_KEY`
- `CACHE_ENABLED`
- Postgres user/db/password vars used by Compose

---

## 10. Locust (`loadtests/locustfile.py`)

- `on_start`: register + token  
- Tasks: create (low weight), resolve with `allow_redirects=False` (high weight)  
- Run A/B with `CACHE_ENABLED` true vs false  
- Record median, p95, failure % for Resolve each mode

---

## 11. Tests

Pytest from end of phase 3: register/login, create, resolve 302, ownership list. Keep green through later phases. Fixture strategy implementer-chosen (TestClient + test DB).

---

## 12. Out of scope

Vanity codes, Alembic, K8s/multi-region, link TTL/expiry, OAuth, rate limiting, refresh tokens, update/delete URLs, SPA in Compose.

---

## Checklist (builder)

- Compose up: api + postgres + redis healthy  
- Auth register / token / me  
- POST/GET `/urls`, GET `/r/{code}` → 302  
- Phase-3 path: Postgres click increment when building curriculum; **end-state** Redis clicks + flush when `CACHE_ENABLED=true`  
- SPA happy path  
- Locust A/B recorded  
- LEARNING.md / RUNNING.md commands match reality


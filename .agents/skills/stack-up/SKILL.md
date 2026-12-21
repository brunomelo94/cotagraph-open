---
name: stack-up
description: Start the full Cotagraph local stack (Docker services + frontend dev server) and verify every piece answers. Use when asked to start, boot, or run the app locally, or when a task needs the running stack.
---

# Start the local stack

The frontend is NOT in docker-compose — it runs on the host. Both halves are needed.

## 1. Docker daemon

```bash
docker info --format "{{.ServerVersion}}"
```

If that fails, the Docker daemon is not running. Start it and wait for it to answer:

- **Linux:**
  ```bash
  sudo systemctl start docker
  ```
- **Windows (PowerShell):**
  ```powershell
  Start-Process "C:\Program Files\Docker\Docker\Docker Desktop.exe"
  ```
  (Docker Desktop takes 30–90 seconds from cold; poll `docker info` until it answers.)

## 2. Services

Ensure `.env` exists (`cp .env.example .env` on a fresh clone). Then start the Compose services:

```bash
docker compose up -d
```

Waits on healthchecks for postgres and neo4j before starting the backend.

## 3. Frontend (host, background)

```bash
cd frontend && npm run dev
```

Run it in the background — it does not exit. Vite serves on port 3000.

## 4. Verify all four, not just Docker

| Check | Expected |
| --- | --- |
| `curl -s http://localhost:8000/api/v1/stats/summary` | JSON with `total_deputies` |
| `curl -s -o /dev/null -w "%{http_code}" http://localhost:3000` | `200` |
| `docker compose ps` | postgres, neo4j healthy |
| http://localhost:7474 | Neo4j Browser (only if inspecting the graph) |

A green `docker compose up` alone proves nothing about the frontend — check both ports.

## Notes

- Migrations: `make migrate` (`docker compose exec -T backend alembic upgrade head`)
- The `ingestion` service is profile-gated and exits after running; it is not part of the stack being "up".
- Host ports come from `docker-compose.yml` and can be overridden in `.env`: `BACKEND_PORT` (default `8000`), `PG_PORT` (`5432`, e.g. set `PG_PORT=15432` if another Postgres instance holds `5432`), `NEO4J_HTTP_PORT` (`7474`), `NEO4J_BOLT_PORT` (`7687`). If overriding ports in a gitignored `docker-compose.override.yml`, use `ports: !override` so Compose replaces rather than appends the port mapping.
- Data and backup host paths default to `DATA_DIR=./data` and `BACKUP_DIR=./backups` and can be set in `.env` (e.g. `BACKUP_DIR=~/cotagraph-backups`).

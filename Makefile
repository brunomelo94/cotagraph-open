.PHONY: up down logs identity ceap-v2 ceaps amendments-v2 rfb read-model-v2 graph-v2 data-v2 backup db-fingerprint restore restore-serve retire-legacy-plan retire-legacy retire-legacy-graph migrate psql neo4j-shell health test test-isolated hooks test-frontend visual-baselines visual-compare

up:
	docker compose up -d
	@echo "Services starting... check with: make logs"

down:
	docker compose down

logs:
	docker compose logs -f

LEGISLATURES ?=
YEARS ?= 2020 2021 2022 2023 2024 2025 2026
BACKUP_DIR ?= $(or $(shell sed -n 's/^BACKUP_DIR=//p' .env 2>/dev/null | tr -d '\r' | tail -n 1),./backups)
NEO4J_PASSWORD ?= $(or $(shell sed -n 's/^NEO4J_PASSWORD=//p' .env 2>/dev/null | tr -d '\r' | tail -n 1),localdev_only)
BACKEND_PORT ?= $(or $(shell sed -n 's/^BACKEND_PORT=//p' .env 2>/dev/null | tr -d '\r' | tail -n 1),8000)

# Data foundation v2 (1a'' Phase 1) -- writes only the v2 tables (migration 009).
identity:
	docker compose run --rm ingestion python -m pipelines.camara_identity_loader $(if $(LEGISLATURES),--legislatures $(LEGISLATURES))
	docker compose run --rm ingestion python -m pipelines.senado_identity_loader $(if $(LEGISLATURES),--legislatures $(LEGISLATURES))

ceap-v2:
	docker compose run --rm ingestion python -m pipelines.ceap_v2_loader --years $(YEARS)

ceaps:
	docker compose run --rm ingestion python -m pipelines.ceaps_loader --years $(YEARS)

AMENDMENT_YEARS ?= 2020 2021 2022 2023 2024 2025 2026
AMENDMENT_ARGS ?=

# CGU amendments, all types of DATA_PROFILE (1a'' Phase 2) -- needs `make identity` first (author matching)
amendments-v2:
	docker compose run --rm ingestion python -m pipelines.cgu_amendments_loader --years $(AMENDMENT_YEARS) $(if $(DATA_PROFILE),--profile $(DATA_PROFILE)) $(AMENDMENT_ARGS)

RFB_SNAPSHOT ?=
RFB_ARGS ?=

# Receita Federal CNPJ registry + QSA for the suppliers (journalism plan B1, ADR-028). Needs the suppliers loaded
# (`make ceap-v2 ceaps amendments-v2`). Streams the monthly release (7.5 GB, one ZIP at a time through
# ingestion/.cache/rfb/<YYYY-MM>/; the ZIPs stay there until the load succeeds so a retry downloads nothing twice,
# i.e. up to 7.5 GB on disk) and keeps only the supplier universe. Not part of data-v2. RFB_SNAPSHOT=2026-10 picks a
# month (default: the newest on the share); RFB_ARGS="--dir PATH --snapshot 2026-10" reads ZIPs already downloaded to PATH.
rfb:
	docker compose run --rm ingestion python -m pipelines.rfb_cnpj_loader $(if $(RFB_SNAPSHOT),--snapshot $(RFB_SNAPSHOT)) $(if $(DATA_PROFILE),--profile $(DATA_PROFILE)) $(RFB_ARGS)

# v2 read model (P3-1): prune fact orphans, refresh supplier_totals / person_current_mandate,
# reconcile and gate. Every v2 loader above already runs it at the end; this runs it alone.
read-model-v2:
	docker compose run --rm ingestion python -m pipelines.v2_read_model

GRAPH_ARGS ?=

# Neo4j memory while the one-transaction graph rebuild runs (docs/infrastructure/local_dev.md "Neo4j
# memory"). The compose defaults are the small SERVING sizes (heap 3g / transaction memory 2600m); the
# rebuild of the full 2020-2026 graph needs more, so `graph-v2` raises them only for its own run.
# Override per machine: make graph-v2 GRAPH_HEAP_MAX=6g GRAPH_TX_MEMORY_MAX=4800m
GRAPH_HEAP_MAX ?= 5g
GRAPH_TX_MEMORY_MAX ?= 4000m
GRAPH_RUN = docker compose run --rm ingestion python -m pipelines.v2_graph_loader $(if $(DATA_PROFILE),--profile $(DATA_PROFILE)) $(GRAPH_ARGS)

# v2 Neo4j graph projection (P3-2, ADR-020/022): preflight budget check, atomic v2 namespace
# rebuild, Postgres reconciliation, and dataset_partition publish. Pass GRAPH_ARGS="--report"
# to print the full / pix / free_tier projection report without writing Neo4j (no resize then).
# A rebuild runs Neo4j at the GRAPH_* sizes, then restores the serving sizes on exit, success or
# failure (EXIT trap, also on Ctrl-C/TERM). `docker compose run ingestion` recreates neo4j from
# whatever env it sees whenever the container's config differs, so the rebuild sizes are exported in
# a subshell for BOTH the explicit recreate and the run (no second recreate in between), and the
# restore runs afterwards in the outer shell with the original environment (compose defaults,
# `.env`, or the caller's NEO4J_HEAP_MAX / NEO4J_TX_MEMORY_MAX).
graph-v2:
ifneq ($(findstring --report,$(GRAPH_ARGS)),)
	$(GRAPH_RUN)
else
	@restore() { rc=$$?; trap - EXIT; \
	  echo "graph-v2: restoring the serving Neo4j memory sizes"; \
	  docker compose up -d --no-deps --wait neo4j || { [ $$rc -ne 0 ] || rc=$$?; }; \
	  exit $$rc; }; \
	trap restore EXIT; trap 'exit 130' INT; trap 'exit 143' TERM; \
	echo "graph-v2: Neo4j rebuild memory: heap $(GRAPH_HEAP_MAX), transaction memory $(GRAPH_TX_MEMORY_MAX)"; \
	( export NEO4J_HEAP_MAX="$(GRAPH_HEAP_MAX)" NEO4J_TX_MEMORY_MAX="$(GRAPH_TX_MEMORY_MAX)"; \
	  docker compose up -d --no-deps --wait neo4j && $(GRAPH_RUN) ); \
	exit $$?
endif

# identity must precede the quota loaders (they fail loudly on unknown deputies/senators)
# and the amendments loader (SIOP author matching); graph-v2 projects the v2 facts to Neo4j.
data-v2: identity ceap-v2 ceaps amendments-v2 graph-v2

# Backup and restore (P3-5 rehearsal; runbook in docs/infrastructure/local_dev.md "Backup and restore").
# Run with no loader running. `backup` writes a PostgreSQL custom-format dump plus its fingerprint
# (schema version, row counts, fact money and the recorded graph projection version = the latest
# successful `v2_graph` run). `restore` loads a dump into a NEW database (never over a live one);
# `restore-serve` rebuilds the v2 graph from that database and recreates the backend on it
# (`make up` points the backend back at POSTGRES_DB). `db-fingerprint DB=<name>` prints the
# fingerprint of any database: a restore is good when it equals the backup's .fingerprint.tsv.
DB ?= cotagraph
RESTORE_DB ?= cotagraph_restore
DUMP ?=
FINGERPRINT = docker compose exec -T postgres psql -U cotagraph -X -q -v ON_ERROR_STOP=1

backup:
	@mkdir -p "$(BACKUP_DIR)"
	@stamp=$$(date +%Y%m%d-%H%M%S) && \
	docker compose exec -T postgres pg_dump -U cotagraph -Fc -f /tmp/backup.dump "$(DB)" && \
	docker compose cp postgres:/tmp/backup.dump "$(BACKUP_DIR)/$(DB)-$$stamp.dump" && \
	docker compose exec -T postgres rm /tmp/backup.dump && \
	$(FINGERPRINT) -d "$(DB)" < backend/scripts/db_fingerprint.sql > "$(BACKUP_DIR)/$(DB)-$$stamp.fingerprint.tsv" && \
	echo "backup: $(BACKUP_DIR)/$(DB)-$$stamp.dump + $(DB)-$$stamp.fingerprint.tsv"

db-fingerprint:
	@$(FINGERPRINT) -d "$(DB)" < backend/scripts/db_fingerprint.sql

restore:
	@test -n "$(DUMP)" || { echo "usage: make restore DUMP=<file.dump> [RESTORE_DB=$(RESTORE_DB)]"; exit 2; }
	docker compose cp "$(DUMP)" postgres:/tmp/restore.dump
	docker compose exec -T postgres createdb -U cotagraph "$(RESTORE_DB)"
	docker compose exec -T postgres pg_restore -U cotagraph -d "$(RESTORE_DB)" --no-owner --exit-on-error /tmp/restore.dump
	docker compose exec -T postgres rm /tmp/restore.dump

restore-serve:
	POSTGRES_DB="$(RESTORE_DB)" docker compose run --rm --no-deps ingestion python -m pipelines.v2_graph_loader $(if $(DATA_PROFILE),--profile $(DATA_PROFILE))
	POSTGRES_DB="$(RESTORE_DB)" docker compose up -d --no-deps backend

# Legacy retirement (P3-7, ADR-022 CC-4; runbook in docs/infrastructure/local_dev.md "Legacy retirement
# runbook (P3-7)"). DESTRUCTIVE, never part of `make data-v2`, and only after one verified v2 refresh and
# a fresh `make backup`. `retire-legacy` runs migration 014 (drops company_totals, amendments,
# ceap_expenses, deputies, beneficiaries, sync_logs) with the newest $(DB)-*.dump in BACKUP_DIR (or
# LEGACY_DUMP=<file>) mounted read-only: the migration's guard refuses unless that dump is a fresh
# custom-format dump whose fingerprint equals this database, and refuses on a database that looks like
# the owner's live app unless LEGACY_DROP_ALLOW_LIVE=1. Then it removes the legacy Neo4j graph
# (`retire-legacy-graph`). `retire-legacy-plan` prints what both steps would drop and changes nothing.
# After it, rollback = `make restore DUMP=<that dump>` into a new database (+ `make restore-serve`).
LEGACY_DUMP ?= $(shell ls -t "$(BACKUP_DIR)"/$(DB)-*.dump 2>/dev/null | head -n 1)
LEGACY_DROP_ENV = -e LEGACY_DROP_ALLOW_LIVE -e LEGACY_DROP_SKIP_BACKUP_CHECK -e LEGACY_DROP_BACKUP_MAX_AGE_HOURS

retire-legacy-plan:
	-docker compose run --rm --no-deps $(if $(LEGACY_DUMP),-v "$(abspath $(dir $(LEGACY_DUMP))):/backups:ro" -e LEGACY_DROP_BACKUP="/backups/$(notdir $(LEGACY_DUMP))") $(LEGACY_DROP_ENV) backend python -m app.legacy_retirement
	docker compose run --rm --no-deps $(LEGACY_DROP_ENV) ingestion python -m pipelines.retire_legacy_graph

retire-legacy:
	@test -n "$(LEGACY_DUMP)" || { echo "retire-legacy: no $(DB)-*.dump in $(BACKUP_DIR): run make backup first (or pass LEGACY_DUMP=<file>)" >&2; exit 2; }
	@echo "retire-legacy: backup $(LEGACY_DUMP)"
	docker compose run --rm --no-deps -v "$(abspath $(dir $(LEGACY_DUMP))):/backups:ro" -e LEGACY_DROP_BACKUP="/backups/$(notdir $(LEGACY_DUMP))" $(LEGACY_DROP_ENV) backend alembic upgrade 014
	$(MAKE) retire-legacy-graph

retire-legacy-graph:
	docker compose run --rm --no-deps $(LEGACY_DROP_ENV) ingestion python -m pipelines.retire_legacy_graph --apply

migrate:
	docker compose exec -T backend alembic upgrade head

psql:
	docker compose exec postgres psql -U cotagraph -d cotagraph

neo4j-shell:
	docker compose exec neo4j cypher-shell -u neo4j -p "$(NEO4J_PASSWORD)"

health:
	@curl -s http://localhost:$(BACKEND_PORT)/health && echo ""

test:
	docker compose exec -T backend pytest -v

# Throwaway-stack test run (validation pipelines, anyone without a running stack). Starts its own
# Compose project (unique name per run, no published host ports, no .env needed, small Neo4j
# memory), migrates, runs the backend and ingestion suites, and always removes the project, its
# volumes and its images afterwards, even on failure. Never touches another Compose project.
TEST_NEO4J_ENV = NEO4J_HEAP_INITIAL=1g NEO4J_HEAP_MAX=1g NEO4J_PAGECACHE=512m NEO4J_TX_MEMORY_MAX=716m
test-isolated:
	@mkdir -p ingestion/.cache; \
	project="cotagraph-test-$$(date +%s)-$$$$"; \
	export $(TEST_NEO4J_ENV) POSTGRES_DB=cotagraph POSTGRES_USER=cotagraph POSTGRES_PASSWORD=localdev_only \
	  NEO4J_AUTH=neo4j/localdev_only NEO4J_PASSWORD=localdev_only DATA_PROFILE=full; \
	dc="docker compose --env-file /dev/null -p $$project -f docker-compose.yml -f docker-compose.test.yml"; \
	cleanup() { echo "test-isolated: removing $$project"; $$dc down -v --remove-orphans --rmi local; }; \
	trap cleanup EXIT; trap 'exit 130' INT; trap 'exit 143' TERM; \
	echo "test-isolated: throwaway Compose project $$project"; \
	$$dc up -d --build --wait postgres neo4j && \
	$$dc run --rm --no-deps backend alembic upgrade head && \
	$$dc run --rm --no-deps backend python -m pytest -q tests/ && \
	$$dc run --rm --no-deps ingestion python -m pytest -q tests/

hooks:
	git config core.hooksPath .githooks
	@echo "Doc-drift commit gate enabled (docs/process/documentation.md)"

test-frontend:
	cd frontend && npx tsc --noEmit && npm run test:gates

visual-baselines:
	cd frontend && docker run --rm --add-host=host.docker.internal:host-gateway -e BASE_URL=http://host.docker.internal:$${E2E_PORT:-3000} -e E2E_PORT=$${E2E_PORT:-3000} -v "$(CURDIR)/frontend:/work" -w /work mcr.microsoft.com/playwright:v1.62.1-noble npx playwright test --project=visual-light --project=visual-dark --update-snapshots

visual-compare:
	cd frontend && docker run --rm --add-host=host.docker.internal:host-gateway -e BASE_URL=http://host.docker.internal:$${E2E_PORT:-3000} -e E2E_PORT=$${E2E_PORT:-3000} -v "$(CURDIR)/frontend:/work" -w /work mcr.microsoft.com/playwright:v1.62.1-noble npx playwright test --project=visual-light --project=visual-dark

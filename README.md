# MERIT: Medical Knowledge and Relationship Intelligence Graph

MERIT is a local-first, API-driven knowledge graph for organizing medical concepts and their documented relationships. It stores concepts such as conditions, symptoms, medications, procedures, diagnostic tests, genes, anatomy, guidelines, organisms, and pathways. Typed directed edges connect those concepts and may retain evidence-source metadata.

MERIT 1.3.0 is a knowledge-management and research-support tool. It does **not** diagnose, triage, prescribe, assess patient-specific risk, or validate the clinical correctness of supplied information. Do not enter patient-identifiable information, medical records, credentials, or other sensitive personal data. Users are responsible for reviewing sources, licensing, accuracy, and currency before relying on graph content.

## Features

- Persistent SQLite storage with foreign-key enforcement and indexed concept lookup.
- Validated concept and relationship records with UUID identifiers, timestamps, source attribution, and JSON properties.
- Directed relationship types for treatment association, symptom association, causation, diagnosis, contraindication, interaction, anatomy, testing, recommendations, and general links.
- Search, filtering, and bounded pagination for concepts.
- Breadth-first graph exploration with a maximum depth of five and a maximum of 200 returned concepts.
- Graph-wide topology insights: connected components, isolated concepts, degree rankings, relationship-type distribution, and evidence-intake coverage.
- Bounded shortest-path discovery with both-direction, outgoing-only, and incoming-only traversal.
- Consistent JSON graph export with a schema version.
- Structured, multi-source evidence records attached to individual relationships, with DOI and publication metadata.
- Append-only research intake review history with explicit unreviewed, accepted-for-research, rejected, and needs-more-information states.
- Aggregate statistics for concepts, relationships, evidence records, review events, and evidence review statuses.
- Readiness health checks that verify SQLite connectivity and report the database schema version.
- Standard-library HTTP API. No third-party runtime packages are required.
- Optional bearer-token protection, request body limits, bounded query fields, safe JSON errors, and security response headers.
- Fail-closed network binding: non-loopback interfaces require a bearer key of at least 32 characters.
- OpenAPI 3.1 contract in `openapi.yaml`.
- Docker image and Compose configuration for private, local deployment.

## Requirements

- Python 3.11 or newer.
- Docker Engine and Docker Compose plugin only when using the container deployment.

The application uses only the Python standard library. `requirements.txt` is intentionally empty of runtime packages.

## Run locally

From the repository root:

```bash
python main.py
```

The API binds to `127.0.0.1:8000` by default and creates `data/merit.db` automatically. Check that it is running:

```bash
python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/health').read().decode())"
```

Stop the server with `Ctrl+C`.

## Configuration

Copy `.env.example` to `.env` and set values in your shell or deployment environment. The application does not automatically load `.env`; it reads process environment variables.

| Variable | Default | Purpose |
|---|---|---|
| `MERIT_HOST` | `127.0.0.1` | Bind address. Keep loopback for local use. |
| `MERIT_PORT` | `8000` | HTTP port. |
| `MERIT_DB_PATH` | `data/merit.db` | SQLite database path. |
| `MERIT_API_KEY` | unset | Optional for loopback-only development. Required when binding to a non-loopback address and must contain at least 32 characters. Required on all API routes except `/health`. |
| `MERIT_MAX_BODY_BYTES` | `1048576` | Maximum request body size, from 1 byte to 10 MiB. |

Example authenticated request:

```bash
curl -H "Authorization: Bearer $MERIT_API_KEY" http://127.0.0.1:8000/api/v1/entities
```

The key is supplied through the `Authorization: Bearer <key>` header. Never put it in source control, URLs, or logs. Use a secret manager for deployed environments. The server refuses to bind to a non-loopback address unless a key is configured.

## API

All request and response bodies use JSON. Create/update inputs must be JSON objects. Errors have the form `{"error":"...","status":422}`. Validation failures return 422, missing objects return 404, duplicate relationships return 409, oversized bodies return 413, and protected routes without a valid key return 401.

| Method | Path | Description |
|---|---|---|
| `GET` | `/health` | Readiness check, including SQLite connectivity and schema version. Does not require a bearer key. |
| `GET` | `/api/v1/stats` | Aggregate concepts, relationships, evidence records, and review-status counts. |
| `GET` | `/api/v1/entities?kind=condition&q=...&limit=50&offset=0` | Search and list concepts. `limit` is 1-200. |
| `POST` | `/api/v1/entities` | Create a concept. |
| `GET` | `/api/v1/entities/{id}` | Read a concept. |
| `PATCH` | `/api/v1/entities/{id}` | Update supplied concept fields. |
| `DELETE` | `/api/v1/entities/{id}` | Delete a concept and its attached relationships. |
| `GET` | `/api/v1/relationships?entity_id={id}&type=treats&limit=100&offset=0` | List relationships with optional endpoint/type filters and bounded pagination (`limit` 1-200). |
| `POST` | `/api/v1/relationships` | Create a directed relationship. |
| `DELETE` | `/api/v1/relationships/{id}` | Delete a relationship and its attached evidence/review records. |
| `POST` | `/api/v1/relationships/{id}/evidence` | Attach structured evidence provenance to a relationship. |
| `GET` | `/api/v1/relationships/{id}/evidence?limit=100&offset=0` | List evidence records for a relationship. |
| `GET` | `/api/v1/evidence/{id}` | Read one evidence record. |
| `POST` | `/api/v1/evidence/{id}/reviews` | Append a research intake review decision. |
| `GET` | `/api/v1/evidence/{id}/reviews` | Read the evidence record's review history. |
| `GET` | `/api/v1/graph?entity_id={id}&depth=2` | Explore the connected graph, depth 1-5, maximum 200 concepts and 1,000 relationships per response. |
| `GET` | `/api/v1/insights` | Summarize graph topology and evidence-intake coverage. |
| `GET` | `/api/v1/paths?source_id={id}&target_id={id}&max_depth=5&direction=both` | Find a shortest relationship path, bounded to depth 1-8. |
| `GET` | `/api/v1/export` | Export concepts, relationships, evidence records, and review history as JSON. |

### Create a concept

```bash
curl -X POST http://127.0.0.1:8000/api/v1/entities \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $MERIT_API_KEY" \
  -d '{"name":"Example condition","kind":"condition","description":"Illustrative record only","source":"Example bibliography","source_url":"https://example.org/reference","properties":{"local_id":"DEMO-001"}}'
```

Allowed concept kinds: `condition`, `symptom`, `medication`, `procedure`, `test`, `gene`, `anatomy`, `guideline`, `organism`, `pathway`, and `other`.

### Create a relationship

Use the UUIDs returned by concept creation:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/relationships \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $MERIT_API_KEY" \
  -d '{"source_id":"SOURCE-UUID","target_id":"TARGET-UUID","relation_type":"related_to","description":"Illustrative relationship","evidence_source":"Example bibliography"}'
```

Allowed relationship types: `treats`, `symptom_of`, `associated_with`, `causes`, `diagnosed_by`, `contraindicated_with`, `interacts_with`, `part_of`, `tests_for`, `recommends`, and `related_to`. A source and target must exist; self-links and duplicate edges of the same type are rejected.

### Evidence provenance and research review

Attach one or more structured evidence records to a relationship. Each record can include a title, source type, source name, citation text, DOI, URL, publication year, and a user-supplied evidence grade with rationale. Supported source types include clinical guidelines, systematic reviews, meta-analyses, randomized and non-randomized trials, observational studies, case reports, textbooks, and other source material.

New evidence records begin with review status `unreviewed`. A reviewer can append one of three research intake decisions: `accepted_for_research`, `rejected`, or `needs_more_information`. Every decision stores the previous status, new status, reviewer label, notes, and timestamp in an append-only review history. Review history is returned separately and included in the complete graph export. Evidence metadata is read-only through this API; a relationship deletion cascades to its evidence records and review history.

**Important interpretation limits:** `accepted_for_research` means accepted into the project's research catalogue workflow only. It does not mean clinically validated, endorsed, safe, effective, or suitable for patient care. Evidence grades are user-supplied labels; MERIT does not calculate, verify, or adjudicate them. The reviewer value is a supplied attribution string, not a verified user identity. DOI and URL formats are checked, but external sources are not fetched or authenticated. Legacy `evidence_source` and `evidence_url` fields on relationships remain intact for compatibility and are not automatically converted into structured evidence records.

## Graph insights and path discovery

GET /api/v1/insights returns deterministic structural metrics, including connected-component sizes, isolated concepts, the ten highest-degree concepts, and relationship-type counts. Its evidence section reports relationships with structured evidence or legacy provenance, review-status counts, publication-year counts, and a bounded review queue. These fields are catalogue summaries, not clinical quality scores.

GET /api/v1/paths requires source_id and target_id. Set max_depth from 1 to 8 (default 5) and direction to both, outgoing, or incoming. The both direction treats relationships as connected neighbors for path exploration but retains each stored edge orientation and adds traversal_direction as forward or reverse. Outgoing follows stored source-to-target edges; incoming walks each edge in reverse from its target to its source. No path within the depth bound returns path_found false and empty result arrays. Missing concept IDs return 404; invalid bounds and direction values return 422.

These endpoints do not infer causality, treatment effectiveness, clinical validity, or patient-specific recommendations.

## Architecture

```text
main.py
  └── src/merit/api.py       HTTP routes, authentication, request validation, response handling
        └── src/merit/store.py   Domain validation, SQLite schema, persistence, graph traversal, export
              └── SQLite database (data/merit.db)
```

Each database operation opens and closes its own SQLite connection. Operations are serialized within the process to avoid shared-connection races. HTTP client sockets have a 30-second request timeout. Rejected oversized or malformed requests close the connection to prevent unread request bytes from being reused. SQLite uses write-ahead logging for file-backed databases; shared in-memory databases are supported for tests. Schema version 2 is checked at startup; existing schema-version-1 databases are migrated transactionally without dropping concept or relationship data, and databases from a future schema version are rejected rather than silently downgraded. Export reads concepts, relationships, evidence records, and review history from one consistent database snapshot. Foreign keys are enabled for every connection. Relationships use a directed source-to-target model and are traversed as connected edges by the graph endpoint. There is no external database or runtime service requirement.

## Docker deployment

For a private local deployment:

```bash
cp .env.example .env
# Set MERIT_API_KEY to a random value of at least 32 characters in .env
# Compose reads .env for variable interpolation.
docker compose up --build -d
```

The Compose file publishes the API on `127.0.0.1:8000` and persists the SQLite file in the `merit_data` volume. Set a strong `MERIT_API_KEY` before starting Compose because the container binds internally to `0.0.0.0`; startup is rejected without a key. Check status with `docker compose ps` and logs with `docker compose logs`. Stop with `docker compose down`; the named database volume is retained. `docker compose down -v` removes that volume and its data, so do not use it unless data deletion is intended.

The container listens on its internal network interface. Compose binds the host port to loopback only. For remote access, place the service behind a correctly configured TLS reverse proxy, retain bearer authentication, restrict network access, back up the database, and review operational requirements before exposing it. No public cloud deployment or hosted URL is configured by this repository.

## Development and tests

Run the complete standard-library test suite:

```bash
python -m compileall -q src scripts main.py tests
python -m unittest discover -s tests -v
```

The tests cover entity CRUD and validation, relationship integrity and uniqueness, graph traversal and limits, evidence creation and DOI de-duplication, research review history, schema migration, evidence export, backup integrity, API authentication, remote-bind protection, HTTP CRUD, malformed JSON, content-type enforcement, request-size limits, bounded query fields, and JSON errors for unsupported methods. CI also runs Ruff for static linting and builds the Docker image.

## API contract

The OpenAPI 3.1 definition is maintained in [`openapi.yaml`](openapi.yaml). It describes the health, statistics, concept, relationship, evidence, research-review, graph, and export endpoints, including bearer authentication and response models.

## Troubleshooting

- **Port already in use:** set `MERIT_PORT` to an available port, or change the host port mapping in Compose.
- **Database cannot be opened:** verify that the parent directory exists and the process has write access. In Docker, keep the mounted data directory writable by the non-root container user.
- **401 Authentication required:** send the configured key as `Authorization: Bearer <key>`. `/health` is intentionally unauthenticated.
- **Server refuses to start on `0.0.0.0`:** set `MERIT_API_KEY` to a non-empty secret of at least 32 characters, or bind to `127.0.0.1` for local-only access.
- **Database schema is newer:** upgrade the application before opening the database. MERIT refuses to change a database schema version it does not support.
- **422 validation error:** check required fields, supported enumerations, UUID formatting, URL schemes, and request limits.
- **409 relationship conflict:** an edge with the same source, target, and relationship type already exists.
- **Data backup:** use the included SQLite online-backup utility. For a local database run `python scripts/backup_database.py --destination backups/merit-backup.db`. For Docker Compose run `docker compose exec merit python scripts/backup_database.py --source /app/data/merit.db --destination /app/data/merit-backup.db`, then copy the backup out with `docker compose cp merit:/app/data/merit-backup.db ./merit-backup.db`. The utility verifies the backup with SQLite's integrity check and refuses to overwrite an existing destination. Protect backup files as application data.

## Scope and limitations

This initial implementation is a dependable local-first API foundation, not a validated clinical knowledge base. It does not ship medical content, connect to UMLS/SNOMED CT/RxNorm or other licensed vocabularies, ingest documents, resolve clinical synonyms, implement multi-user roles, or provide a web interface. Such features require data-source licensing, evidence governance, security design, and domain validation before clinical use.

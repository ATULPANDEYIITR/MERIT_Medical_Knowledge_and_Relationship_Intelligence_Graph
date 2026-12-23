# MERIT: Medical Knowledge and Relationship Intelligence Graph

MERIT is a local-first, API-driven knowledge graph for organizing medical concepts and their documented relationships. It stores concepts such as conditions, symptoms, medications, procedures, diagnostic tests, genes, anatomy, guidelines, organisms, and pathways. Typed directed edges connect those concepts and may retain evidence-source metadata.

MERIT is a knowledge-management and research-support tool. It does **not** diagnose, triage, prescribe, assess patient-specific risk, or validate the clinical correctness of supplied information. Do not enter patient-identifiable information, medical records, credentials, or other sensitive personal data. Users are responsible for reviewing sources, licensing, accuracy, and currency before relying on graph content.

## Features

- Persistent SQLite storage with foreign-key enforcement and indexed concept lookup.
- Validated concept and relationship records with UUID identifiers, timestamps, source attribution, and JSON properties.
- Directed relationship types for treatment association, symptom association, causation, diagnosis, contraindication, interaction, anatomy, testing, recommendations, and general links.
- Search, filtering, and bounded pagination for concepts.
- Breadth-first graph exploration with a maximum depth of five and a maximum of 200 returned concepts.
- JSON graph export with a schema version.
- Standard-library HTTP API. No third-party runtime packages are required.
- Optional bearer-token protection, request body limits, safe JSON errors, and security response headers.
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
| `MERIT_API_KEY` | unset | Optional bearer key. When set, it must contain at least 32 characters. Required on all API routes except `/health`. |
| `MERIT_MAX_BODY_BYTES` | `1048576` | Maximum request body size, from 1 byte to 10 MiB. |

Example authenticated request:

```bash
curl -H "Authorization: Bearer $MERIT_API_KEY" http://127.0.0.1:8000/api/v1/entities
```

The key is supplied through the `Authorization: Bearer <key>` header. Never put it in source control, URLs, or logs. Use a secret manager for deployed environments.

## API

All request and response bodies use JSON. Create/update inputs must be JSON objects. Errors have the form `{"error":"...","status":422}`. Validation failures return 422, missing objects return 404, duplicate relationships return 409, oversized bodies return 413, and protected routes without a valid key return 401.

| Method | Path | Description |
|---|---|---|
| `GET` | `/health` | Health check. Does not require a bearer key. |
| `GET` | `/api/v1/entities?kind=condition&q=...&limit=50&offset=0` | Search and list concepts. `limit` is 1-200. |
| `POST` | `/api/v1/entities` | Create a concept. |
| `GET` | `/api/v1/entities/{id}` | Read a concept. |
| `PATCH` | `/api/v1/entities/{id}` | Update supplied concept fields. |
| `DELETE` | `/api/v1/entities/{id}` | Delete a concept and its attached relationships. |
| `GET` | `/api/v1/relationships?entity_id={id}&type=treats` | List relationships, optionally filtered by endpoint or type. |
| `POST` | `/api/v1/relationships` | Create a directed relationship. |
| `DELETE` | `/api/v1/relationships/{id}` | Delete a relationship. |
| `GET` | `/api/v1/graph?entity_id={id}&depth=2` | Explore the connected graph, with depth 1-5. |
| `GET` | `/api/v1/export` | Export all concepts and relationships as JSON. |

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

## Architecture

```text
main.py
  └── src/merit/api.py       HTTP routes, authentication, request validation, response handling
        └── src/merit/store.py   Domain validation, SQLite schema, persistence, graph traversal, export
              └── SQLite database (data/merit.db)
```

Each database operation opens and closes its own SQLite connection. Foreign keys are enabled for every connection. Relationships use a directed source-to-target model and are traversed as connected edges by the graph endpoint. There is no external database or runtime service requirement.

## Docker deployment

For a private local deployment:

```bash
cp .env.example .env
# Set MERIT_API_KEY to a random value of at least 32 characters in .env
# Compose reads .env for variable interpolation.
docker compose up --build -d
```

The Compose file publishes the API on `127.0.0.1:8000` and persists the SQLite file in the `merit_data` volume. Check status with `docker compose ps` and logs with `docker compose logs`. Stop with `docker compose down`; the named database volume is retained. `docker compose down -v` removes that volume and its data, so do not use it unless data deletion is intended.

The container listens on its internal network interface. Compose binds the host port to loopback only. For remote access, place the service behind a correctly configured TLS reverse proxy, retain bearer authentication, restrict network access, back up the database, and review operational requirements before exposing it. No public cloud deployment or hosted URL is configured by this repository.

## Development and tests

Run the complete standard-library test suite:

```bash
python -m compileall -q src main.py tests
python -m unittest discover -s tests -v
```

The tests cover entity CRUD and validation, relationship integrity and uniqueness, graph traversal, export pagination, API authentication, HTTP CRUD, malformed JSON, request-size limits, and missing routes. CI also runs Ruff for static linting and builds the Docker image.

## Troubleshooting

- **Port already in use:** set `MERIT_PORT` to an available port, or change the host port mapping in Compose.
- **Database cannot be opened:** verify that the parent directory exists and the process has write access. In Docker, keep the mounted data directory writable by the non-root container user.
- **401 Authentication required:** send the configured key as `Authorization: Bearer <key>`. `/health` is intentionally unauthenticated.
- **422 validation error:** check required fields, supported enumerations, UUID formatting, URL schemes, and request limits.
- **409 relationship conflict:** an edge with the same source, target, and relationship type already exists.
- **Data backup:** stop writes and copy the SQLite database file, or use SQLite's online backup facilities. Protect exported JSON and database backups as application data.

## Scope and limitations

This initial implementation is a dependable local-first API foundation, not a validated clinical knowledge base. It does not ship medical content, connect to UMLS/SNOMED CT/RxNorm or other licensed vocabularies, ingest documents, resolve clinical synonyms, implement multi-user roles, or provide a web interface. Such features require data-source licensing, evidence governance, security design, and domain validation before clinical use.

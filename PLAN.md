# MERIT implementation plan

## Definition of done

- [x] Define the product boundary as a medical knowledge graph, not a patient-record or clinical decision system.
- [x] Persist medical concepts and typed directed relationships in SQLite.
- [x] Validate enumerations, required fields, UUIDs, URLs, JSON metadata, and relationship endpoints.
- [x] Provide concept CRUD, relationship CRUD, search, filtering, and pagination APIs.
- [x] Bound relationship pages, graph depth, graph entity count, graph relationship count, and request bodies.
- [x] Add consistent graph reads and full JSON export.
- [x] Add aggregate statistics and database readiness checks.
- [x] Add shared in-memory database support, explicit store lifecycle, transactional updates, WAL, and schema-version safety.
- [x] Add bearer authentication and fail-closed remote interface binding.
- [x] Add HTTP content-type checks, query-string limits, socket timeout, and connection closure for rejected requests.
- [x] Add unit tests for storage, graph limits, backup behavior, and HTTP API behavior.
- [x] Add SQLite online-backup command with integrity verification and no-overwrite behavior.
- [x] Add OpenAPI 3.1 contract and security documentation.
- [x] Add reproducible local run instructions and Docker Compose deployment configuration.
- [x] Add CI for linting, compilation, Python 3.11/3.12/3.13 tests, and Docker image build.
- [x] Verify final code commit with GitHub Actions run 51230018228. All jobs passed; 28 tests passed on each Python version.
- [ ] Create the backup Git tag and release. The available GitHub connection does not expose tag or release creation.
- [ ] Deploy to a hosted environment. No hosting target or credentials are configured.

## Prioritized milestones

1. **M1 - Reliable graph core:** SQLite schema, validation, CRUD, edge integrity, traversal, and export. Completed.
2. **M2 - API and security:** HTTP endpoints, request bounds, bearer authentication, remote-bind safety, and safe errors. Completed.
3. **M3 - Quality gates:** unit/integration tests, CI matrix, linting, compilation, and Docker build. Completed.
4. **M4 - Operations and documentation:** configuration, database backup, architecture, API contract, limitations, and troubleshooting. Completed.
5. **M5 - Release and hosting:** Git tag/release and hosted deployment remain blocked by unavailable GitHub tag/release actions and missing hosting configuration/credentials.

## Engineering decisions

- Use Python's standard library and SQLite to avoid runtime package supply-chain risk and keep setup deterministic.
- Preserve directed relationship orientation while exploring incident edges as graph neighbors.
- Limit graph response size to 200 entities and 1,000 relationships.
- Keep relationship listing bounded to 200 items per page.
- Retain evidence source and URL fields without asserting clinical correctness.
- Default to loopback binding; require an API key with at least 32 characters for non-loopback access.
- Do not bundle clinical datasets or patient information. Real medical content requires licensing, provenance, and clinical review.

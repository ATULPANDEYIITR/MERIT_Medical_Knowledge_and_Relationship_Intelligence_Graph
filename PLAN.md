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
- [x] Add bearer authentication and fail-closed non-loopback binding.
- [x] Add HTTP content-type checks, query-string limits, socket timeout, and connection closure for rejected requests.
- [x] Add structured evidence records linked to graph relationships.
- [x] Add DOI validation, source-type and publication metadata validation, and per-relationship DOI de-duplication.
- [x] Add append-only research intake review history with transactional status updates.
- [x] Add a version-1-to-version-2 database migration that preserves existing concepts and relationships.
- [x] Add evidence and review API endpoints, statistics, and complete export support.
- [x] Add unit and HTTP integration tests for evidence lifecycle, migration, audit history, and validation.
- [x] Add SQLite online-backup command with integrity verification and no-overwrite behavior.
- [x] Add OpenAPI 3.1 contract and security documentation.
- [x] Add reproducible local run instructions and Docker Compose deployment configuration.
- [x] Add CI for linting, compilation, Python 3.11/3.12/3.13 tests, and Docker image build.
- [ ] Verify the 1.2.0 evidence workflow release through GitHub Actions.
- [ ] Create the backup Git tag and release. The available GitHub connection does not expose tag/release creation.
- [ ] Deploy to a hosted environment. No hosting target or credentials are configured.

## Prioritized milestones

1. **M1 - Reliable graph core:** SQLite schema, validation, CRUD, edge integrity, traversal, and export. Completed.
2. **M2 - API and security:** HTTP endpoints, request bounds, bearer authentication, remote-bind safety, and safe errors. Completed.
3. **M3 - Quality gates:** unit/integration tests, CI matrix, linting, compilation, and Docker build. Completed for 1.1.0; 1.2.0 verification pending.
4. **M4 - Operations and documentation:** configuration, database backup, architecture, API contract, limitations, and troubleshooting. Completed.
5. **M5 - Evidence provenance and research intake:** structured relationship evidence, DOI metadata, and auditable research intake decisions. Implemented; verification pending.
6. **M6 - Release and hosting:** Git tag/release and hosted deployment remain blocked by unavailable GitHub tag/release actions and missing hosting configuration/credentials.

## Engineering decisions

- Use Python's standard library and SQLite to avoid runtime package supply-chain risk and keep setup deterministic.
- Preserve directed relationship orientation while exploring incident edges as graph neighbors.
- Limit graph response size to 200 entities and 1,000 relationships.
- Keep relationship and evidence listing bounded to 200 items per page.
- Retain legacy relationship-level evidence_source and evidence_url fields without silently converting them to structured evidence.
- Keep evidence grades user-supplied and default them to not_assessed.
- Treat accepted_for_research as a research catalogue intake status only, never as clinical endorsement.
- Record reviewer labels and decision history, but do not claim identity verification.
- Default to loopback binding; require an API key with at least 32 characters for non-loopback access.
- Do not bundle clinical datasets or patient information. Real medical content requires licensing, provenance, and clinical review.

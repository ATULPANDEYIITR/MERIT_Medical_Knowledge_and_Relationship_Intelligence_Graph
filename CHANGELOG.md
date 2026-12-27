# Changelog

All notable changes to MERIT are recorded here.

## [1.3.0] - 2026-12-27

### Added

- Read-only graph insights for connected components, component sizes, isolated concepts, degree rankings, and relationship-type distribution.
- Evidence-intake coverage metrics, review-status and source-type summaries, publication-year counts, and a bounded review queue.
- Deterministic shortest-path discovery with both-direction, outgoing-only, and incoming-only traversal.
- Depth and dataset-size safeguards for graph analytics, plus unit and HTTP API regression tests.
- OpenAPI definitions and operator documentation for the new intelligence endpoints.

### Interpretation and safety

- Graph topology and evidence intake summaries are not clinical quality or safety scores.
- Relationship path traversal does not establish causality or clinical relevance.
- No schema migration or new runtime dependency is required.


## [1.2.0] - 2026-12-23

### Added

- Schema version 2 with an automatic transactional migration from version 1.
- Structured evidence records attached to medical graph relationships.
- DOI normalization and validation, source types, citation metadata, publication years, and user-supplied evidence grades.
- Append-only research intake review history with reviewer attribution, notes, status transitions, and timestamps.
- API endpoints to create/list relationship evidence, read evidence records, and append/list review decisions.
- Evidence and review counts in graph statistics and complete version-2 exports.
- Migration, evidence validation, DOI uniqueness, audit-history, export, cascade, and HTTP API regression tests.

### Changed

- Project version updated to 1.2.0.
- README and OpenAPI contract now document structured evidence provenance and the research review lifecycle.
- Existing relationship-level evidence_source and evidence_url fields remain available for backward compatibility.

### Interpretation and safety

- Research intake decisions do not represent clinical validation or endorsement.
- Evidence grades are user-supplied labels and are not automatically calculated or verified.
- Reviewer labels are not authenticated identity claims.
- No patient data, medical knowledge datasets, or licensed terminology content is bundled.

## [1.1.0] - 2026-12-23

### Added

- Shared in-memory SQLite support with an explicit store lifecycle.
- Schema-version checks that reject newer database versions instead of overwriting the version marker.
- Consistent single-transaction JSON exports and graph reads.
- Database readiness details and aggregate graph statistics endpoints.
- Network binding protection that requires a strong bearer key on non-loopback interfaces.
- JSON 405 handling, content-type enforcement, and a bounded query-string field count.
- OpenAPI 3.1 contract and security reporting guidance.
- Regression tests for the new database, API, and deployment boundaries.
- A SQLite online-backup command with integrity verification and no-overwrite behavior.
- Paginated relationship listing and a 1,000-edge graph response ceiling.
- A 30-second client request timeout and connection closure for rejected or malformed requests.

### Changed

- Entity updates now read, validate, and write within one database transaction.
- URL validation rejects invalid ports, missing hosts, and embedded credentials.
- SQLite connection use is serialized within the process, with WAL for file-backed databases.
- Project version updated to 1.1.0.

## [1.0.0] - 2026-12-23

### Added

- SQLite-backed medical concept and directed relationship graph.
- Input validation, provenance fields, graph traversal, and JSON export.
- HTTP API for concept and relationship management.
- Optional bearer authentication, request-size limits, and HTTP security headers.
- Unit and HTTP integration tests.
- Docker deployment files, CI workflow, configuration example, and full documentation.

### Notes

- This is a local-first knowledge-management foundation, not a clinical decision support system.
- No medical datasets, licensed terminology integrations, patient records, or hosted service are included.

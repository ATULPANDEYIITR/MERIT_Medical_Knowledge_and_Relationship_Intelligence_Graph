# MERIT implementation plan

## Definition of done

- [x] Define the product boundary as a medical knowledge graph, not a patient-record or clinical decision system.
- [x] Persist medical concepts and typed directed relationships in SQLite.
- [x] Validate enumerations, required fields, UUIDs, URLs, JSON metadata, and relationship endpoints.
- [x] Provide concept CRUD, relationship CRUD, search, pagination, graph traversal, and JSON export APIs.
- [x] Bound graph depth, response size, request-body size, and pagination limits.
- [x] Add optional bearer-key authentication and safe HTTP response headers.
- [x] Add automated unit and HTTP integration tests.
- [x] Add reproducible local run instructions and container deployment configuration.
- [x] Add CI for static linting, tests, and Docker build.
- [x] Document architecture, configuration, API usage, security boundaries, and troubleshooting.
- [ ] Verify a fresh clone build and tests on GitHub Actions after push.
- [ ] Create the requested Git tag and release after final verification (tag creation is not exposed by the available GitHub connection).
- [ ] Deploy to a hosted environment (no deployment target or hosting credentials are configured).

## Prioritized milestones

1. **M1 - Reliable graph core:** SQLite schema, validation, CRUD, edge integrity, traversal, and export.
2. **M2 - API and security:** HTTP endpoints, request bounds, optional bearer auth, safe errors, and local-only defaults.
3. **M3 - Quality gates:** unit/integration coverage, linting, CI, and container build.
4. **M4 - Operations and documentation:** configuration, persistence, backup guidance, architecture, limitations, and troubleshooting.
5. **M5 - Release and hosting:** Git tag/release and deployment only when the required repository action and hosting environment are available.

## Engineering decisions

- Use Python's standard library and SQLite to avoid runtime package supply-chain risk and make local setup deterministic.
- Keep the graph directed; traversal treats connected edges as graph neighbors while preserving each edge's source and target direction.
- Use controlled concept and relationship enumerations to prevent arbitrary category strings.
- Retain evidence source and URL fields without asserting that submitted evidence is clinically correct.
- Default to loopback binding. Bearer authentication is optional for local development and required by configuration for protected deployments.
- Do not bundle clinical datasets or sample claims. Real medical content requires evidence provenance, licensing, and clinical review.

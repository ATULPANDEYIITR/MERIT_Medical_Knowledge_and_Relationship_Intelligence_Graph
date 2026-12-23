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
- [x] Verify a clean GitHub Actions checkout, lint, compile, test, and Docker image build. Run 51227780952 passed on all four jobs.
- [ ] Create the `backup-before-agent` Git tag and a release. The available GitHub connection does not expose tag or release creation.
- [ ] Deploy to a hosted environment. No hosting target or credentials are configured.

## Prioritized milestones

1. **M1 - Reliable graph core:** SQLite schema, validation, CRUD, edge integrity, traversal, and export. Completed.
2. **M2 - API and security:** HTTP endpoints, request bounds, optional bearer auth, safe errors, and local-only defaults. Completed.
3. **M3 - Quality gates:** unit/integration coverage, CI, linting, and container build. Completed.
4. **M4 - Operations and documentation:** configuration, persistence, backup guidance, architecture, limitations, and troubleshooting. Completed.
5. **M5 - Release and hosting:** Git tag/release and deployment remain blocked by unavailable GitHub tag/release actions and missing hosting target/credentials.

## Engineering decisions

- Use Python's standard library and SQLite to avoid runtime package supply-chain risk and make local setup deterministic.
- Keep the graph directed; traversal treats connected edges as graph neighbors while preserving each edge's source and target direction.
- Use controlled concept and relationship enumerations to prevent arbitrary category strings.
- Retain evidence source and URL fields without asserting that submitted evidence is clinically correct.
- Default to loopback binding. Bearer authentication is optional for local development and required by configuration for protected deployments.
- Do not bundle clinical datasets or sample claims. Real medical content requires evidence provenance, licensing, and clinical review.

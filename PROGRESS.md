# MERIT engineering progress

## Current status

MERIT 1.3.0 adds read-only graph topology insights, evidence-intake coverage summaries, and bounded shortest-path discovery without changing the database schema. The implementation, API routes, OpenAPI contract, and regression tests are prepared for CI verification.

## Baseline

- Default branch: main.
- Original commit: 517d511b719460b8d5abedc587a827486a0efe32.
- Baseline was a print-only main.py, empty runtime requirements, an empty package initializer, and a placeholder test.
- No GitHub Actions workflows, open issues, or pull requests existed at baseline.
- Original state preserved on backup-before-agent, which continues to point to the original commit.

## Completed in prior versions

- [x] Built SQLite persistence for medical concepts and typed directed relationships.
- [x] Added strict concept/relationship validation, provenance fields, JSON properties, UUIDs, uniqueness, foreign-key constraints, and timestamps.
- [x] Added concept CRUD, search, filtering, and bounded pagination.
- [x] Added relationship CRUD and bounded pagination (1-200 items).
- [x] Added consistent, bounded breadth-first graph traversal (depth 1-5, up to 200 entities and 1,000 relationships).
- [x] Added consistent full JSON export and aggregate graph statistics.
- [x] Added shared in-memory SQLite support, explicit store shutdown, WAL for file databases, and schema-version safety checks.
- [x] Made entity updates transactional and hardened source URL validation.
- [x] Added readiness health checks that verify the database.
- [x] Added API bearer authentication, fail-closed non-loopback binding, request-size/content-type validation, bounded query fields, 30-second socket timeouts, and connection closure for rejected bodies.
- [x] Added JSON errors for unsupported methods and safe error responses.
- [x] Added SQLite online-backup utility with integrity verification and no-overwrite publication.
- [x] Added OpenAPI 3.1 API contract and SECURITY.md.
- [x] Added Dockerfile, Docker Compose, and a minimized Docker build context.
- [x] Verified the prior 1.1.0 code and documentation state with 28 tests passing on Python 3.11, 3.12, and 3.13 plus a successful Docker build.

## Implemented in 1.2.0, verification pending

- [x] Added schema version 2 with a transactionally applied migration from schema version 1.
- [x] Added structured evidence records linked to relationships.
- [x] Added evidence source type, citation, DOI, URL, publication year, user-supplied evidence grade, and rationale validation.
- [x] Added DOI de-duplication scoped to a relationship.
- [x] Added research intake review status and append-only review decision records.
- [x] Added API endpoints for attaching/listing evidence and reading evidence/review history.
- [x] Added evidence counts/status counts to statistics and evidence/review data to consistent exports.
- [x] Added tests for migration, source validation, duplicate DOI, review transitions, export, cascade behavior, and API workflows.
- [x] Updated package version, README, CHANGELOG, and OpenAPI contract to 1.2.0.

## Implemented in 1.3.0, verification pending

- [x] Added connected-component, isolated-concept, degree-ranking, and relationship-type graph summaries.
- [x] Added provenance coverage, review queue, review-status, source-type, and publication-year summaries.
- [x] Added deterministic shortest-path discovery with both-direction, outgoing-only, and incoming-only traversal.
- [x] Added depth, dataset-size, snapshot-shape, and identifier safeguards.
- [x] Added unit and HTTP API tests, OpenAPI definitions, and documentation.
- [x] Preserved schema version 2 and the standard-library-only runtime.

## Verification evidence

- 1.3.0 CI verification is pending on the feature branch.
- Prior verified CI: run 51230340525 on commit 0baedd43dd7bc1865c656533477847fff2421746; all Python 3.11/3.12/3.13 lint, compile, and 28-test jobs passed, and Docker image build passed.
- 1.2.0 CI verification will be recorded after the new commit is pushed and its workflow completes.
- No secret, patient record, clinical dataset, or licensed terminology data is added.
- Evidence grades and review decisions are user supplied; they are not independently verified or clinically adjudicated.

## Remaining blockers and boundaries

- [ ] Create the requested Git tag and GitHub release. The connected GitHub interface does not expose tag/release creation; the original backup branch remains intact.
- [ ] Deploy to a hosted environment. No hosting target, project mapping, or deployment credentials are configured. The private loopback-bound Compose configuration remains available.
- [ ] Before clinical use, source licensed/approved medical terminology, add clinical evidence governance and expert review, and complete privacy, security, and regulatory assessments. MERIT is not a clinical decision support system.

## Engineering decisions

- Use Python's standard library and SQLite to avoid third-party runtime package supply-chain risk.
- Preserve relationship direction and use bounded traversal to prevent unexpectedly large graph responses.
- Preserve old relationship-level evidence_source and evidence_url fields during migration.
- Structured evidence records are immutable through the API; review decisions are appended with previous/new status and an attributed reviewer label.
- Reviewer labels are not identity-verified; research acceptance is not clinical endorsement.
- Treat external URLs as stored provenance only; MERIT does not fetch or authenticate them.
- Default to loopback binding; require a strong bearer key for non-loopback listening.
- Never bundle medical claims or datasets without source rights and domain review.

# MERIT engineering progress

## Current status

MERIT 1.1.0 is committed to main. The latest application, API hardening, tests, OpenAPI contract, database backup utility, and Docker build have passed GitHub Actions on Python 3.11, 3.12, and 3.13.

## Baseline

- Default branch: main.
- Original commit: 517d511b719460b8d5abedc587a827486a0efe32.
- Baseline was a print-only main.py, empty runtime requirements, an empty package initializer, and a placeholder test.
- No GitHub Actions workflows, open issues, or pull requests existed at baseline.
- Original state preserved on backup-before-agent, which continues to point to the original commit.

## Completed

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
- [x] Added 28 unit and HTTP integration tests, including graph limits, relationship pagination, backup verification, and HTTP connection behavior.
- [x] Added GitHub Actions matrix for Python 3.11, 3.12, and 3.13, plus Docker image build.
- [x] Added README, PLAN, CHANGELOG, .env.example, .gitignore, and progress records.

## Latest verification

- Final code commit: 13e798b (https://github.com/ATULPANDEYIITR/MERIT_Medical_Knowledge_and_Relationship_Intelligence_Graph/commit/13e798b9defc7c5858f29e20f6d23f98e3fa4468).
- CI run: 51230018228 (https://github.com/ATULPANDEYIITR/MERIT_Medical_Knowledge_and_Relationship_Intelligence_Graph/actions/runs/51230018228), conclusion success.
- Python 3.11: Ruff lint, compilation, and 28 tests passed.
- Python 3.12: Ruff lint, compilation, and 28 tests passed.
- Python 3.13: Ruff lint, compilation, and 28 tests passed.
- Docker image build: passed.
- GitHub-hosted runners checked out the committed branch state before running all checks.
- The execution shell could not resolve github.com, preventing a local git clone. Repository reads and commits used the authenticated GitHub connection; CI independently verified a clean checkout.
- No secret, patient record, external medical dataset, licensed terminology source, or third-party runtime dependency was added.

## Remaining blockers and boundaries

- [ ] Create the requested Git tag and GitHub release. The connected GitHub interface does not expose tag/release creation, although the original backup branch is present.
- [ ] Deploy to a hosted environment. No hosting target, project mapping, or deployment credentials are configured. The private loopback-bound Compose configuration is ready, and its image build passes.
- [ ] Before clinical use, source licensed/approved medical terminology, add evidence governance and review workflows, and complete clinical, privacy, security, and regulatory assessment. MERIT is not a clinical decision support system.

## Engineering decisions

- Use Python's standard library and SQLite to avoid third-party runtime package supply-chain risk.
- Preserve relationship direction and use bounded traversal to prevent unexpectedly large graph responses.
- Treat external URLs as stored provenance only; MERIT does not fetch them.
- Default to loopback binding; require a strong bearer key for non-loopback listening.
- Never bundle medical claims or datasets without source rights and domain review.

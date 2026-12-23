# MERIT engineering progress

## Current status

Core API, graph storage, tests, CI, container build, and documentation are committed to `main`. CI run 1 completed successfully on 2026-12-23.

## Baseline

- Default branch: `main`.
- Original commit: `517d511b719460b8d5abedc587a827486a0efe32`.
- Repository contained a print-only `main.py`, empty runtime requirements, an empty `src` package initializer, and a placeholder test (`assert True`).
- No GitHub Actions workflows, open issues, or pull requests existed at baseline.
- Original state preserved in branch `backup-before-agent`, which still points to the original commit.

## Completed

- [x] Built SQLite persistence for concepts and directed relationships.
- [x] Added strict input validation, source metadata, JSON properties, uniqueness, foreign-key constraints, and timestamps.
- [x] Added concept CRUD/search/pagination, relationship CRUD, bounded graph traversal, and complete paginated JSON export.
- [x] Added dependency-free HTTP API with optional bearer authentication, body-size limits, safe errors, and security headers.
- [x] Added Dockerfile and loopback-only Compose deployment configuration.
- [x] Added 15 unit and HTTP integration tests using temporary databases.
- [x] Added README, PLAN, CHANGELOG, environment example, and CI workflow configuration.
- [x] Added lint, compile, test, and Docker build CI jobs for Python 3.11, 3.12, and 3.13.
- [x] Local verification: `python -W error::ResourceWarning -m unittest discover -s tests -v` passes all 15 tests.
- [x] Local verification: `python -m compileall -q src main.py tests` passes.
- [x] GitHub Actions run 1 passed on all four jobs: Python 3.11, Python 3.12, Python 3.13, and Docker image build.
- [x] GitHub Actions performed a clean checkout of the pushed commit before linting, testing, and building the image.
- [x] Verified current `main` head and confirmed the backup branch still references the original commit.

## Verification evidence

- CI run: [51227780952](https://github.com/ATULPANDEYIITR/MERIT_Medical_Knowledge_and_Relationship_Intelligence_Graph/actions/runs/51227780952), conclusion `success`.
- 15 local tests pass with resource warnings treated as errors.
- Lint and compile steps pass in the Python 3.11, 3.12, and 3.13 matrix.
- Docker image build passes on the GitHub-hosted runner.
- The application has no third-party runtime dependencies.
- The runtime environment for this session could not resolve `github.com`, so no local `git clone` was possible. Repository reads, commits, and fast-forward ref updates were performed through the authenticated GitHub connection.
- No production medical dataset, patient data, terminology integration, cloud service, or external credential was supplied or added.

## Pending / blocked

- [ ] Create the requested `backup-before-agent` tag and a release. The connected GitHub interface exposes branch creation and commit/ref updates but does not expose tag creation or release creation.
- [ ] Deploy to a hosted environment. No hosting provider, deployment target, or deployment credentials are configured. A private loopback-bound Docker Compose deployment is documented and its image build passed in CI.
- [ ] Before any clinical use, add licensed/approved medical terminology and evidence sources, source update governance, expert review, and the required security/privacy/regulatory assessment. MERIT is not a clinical decision-support system.

## Engineering decisions

- Use Python's standard library and SQLite to avoid runtime package supply-chain risk and make local setup deterministic.
- Keep relationships directed; graph traversal treats incident edges as connected neighbors while preserving each edge's source and target.
- Use controlled concept and relationship enumerations to prevent arbitrary category strings.
- Retain evidence source and URL fields without asserting that submitted evidence is clinically correct.
- Default to loopback binding. Bearer authentication is optional for local development and is configurable for protected deployments.
- Do not bundle clinical datasets or sample claims. Real medical content requires evidence provenance, licensing, and clinical review.

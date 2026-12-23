# Security policy

## Supported versions

Security fixes are applied to the latest version on the default branch. This project is an early-stage local-first knowledge graph and is not a clinical decision support system.

## Reporting a vulnerability

Please do not report exploitable vulnerabilities in public issues. Use GitHub's private vulnerability reporting feature under the repository's **Security** tab when it is enabled. If private reporting is unavailable, contact the repository maintainer privately through the GitHub account before sharing technical details publicly.

Include the affected commit or version, a concise impact description, reproducible steps, and any proposed mitigation. Do not include patient information, credentials, or other sensitive personal data in a report.

## Deployment safeguards

- Keep the service bound to loopback for local development.
- Non-loopback binds require a bearer token of at least 32 characters.
- Use TLS termination and a managed secret store for remote deployments.
- Do not expose patient records or identifiable health information to this application.
- Treat graph content, source metadata, exports, and database backups as potentially sensitive research data.
- Keep the Python runtime and container base image updated.
- Review terminology licensing, source quality, and clinical governance before ingesting medical knowledge.

## Scope

MERIT does not provide diagnostic, triage, treatment, prescribing, or patient-risk decisions. A security review does not constitute clinical, privacy, or regulatory approval.

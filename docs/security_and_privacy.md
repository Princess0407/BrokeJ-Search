# Security and privacy

Status: Cairn P0 architecture freeze
Last reviewed: 2026-11-22

## Threat model (local deployment)

Cairn is a local-first tool. The primary risks are:

- **Accidental exposure**: committed secrets, leaked logs, misconfigured file permissions.
- **Opportunistic local access**: another user or process on the same machine reads private data.
- **External data exposure**: candidate data transmitted to a remote inference provider without consent.
- **Prompt injection**: malicious content in job descriptions or application questions that influences LLM behaviour.
- **Malicious files**: a crafted PDF or other document that exploits the parser.

Cairn does not currently address remote network attackers — the API binds to localhost only. Hosted deployment (P10) requires a separate security review.

## Local data directory

- All application data is stored under `data/` by default.
- `data/` is gitignored. It must never be committed.
- Resume source copies: `0o600` permissions (owner read/write only).
- Database file: should be `0o600`.
- If `BROKEJ_SOURCE_STORAGE` is changed to a custom location, apply equivalent permissions.

## Privacy classification

### Private (never logged; hidden by default)

- Contact details: email, phone, address, LinkedIn URL, GitHub URL.
- Resume extracted text.
- Application answers.
- LLM provider credentials and API keys.
- Work authorisation status and demographic information (reveals immigration/visa status or protected characteristics). See [ADR-008](decisions/ADR-008.md).
- Any field with `verification_status = "resume_extracted"` that contains contact data.

`profile show` omits contact fields by default. Use `--private` only in a trusted local terminal.

### Sensitive (handle carefully; not for shared logs)

- Skill verification status and evidence classification.
- Assessment scores linked to a named candidate.
- Compensation and eligibility preferences.

### Public source data (may be logged freely)

Job board data that does not identify the candidate:

- Job titles, company names, job descriptions (public information from the job boards).
- Discovery run counts, source names, and status.

**Candidate-job associations are not public source data.** Which jobs a candidate has viewed, evaluated, or applied to is private, even though the jobs themselves are public. Assessment scores, eligibility results, and recommendations must not appear in unredacted logs.

### Non-sensitive operational (candidate-identified context)

- Assessment score distributions without candidate identification (e.g., aggregate benchmarks).
- Discovery scheduler heartbeat and run durations.

## Answer vault (P7, planned)

The initial answer vault uses a binary classification: **sensitive** vs. **non-sensitive**.

- **Non-sensitive**: preferred locations, notice period.
- **Sensitive**: work authorisation status (reveals nationality/visa status), compensation expectations, demographic information, health disclosures.

Sensitive answers require a **review-before-reuse gate**: the candidate must confirm the answer is still correct before it is included in a new application packet.

The following are explicitly prohibited as reusable vault fields:
- Government-issued ID numbers.
- Passwords or one-time passwords.
- Financial account details.

A more detailed classification taxonomy may be added in later phases.

## Secret handling

- Provider API keys must not be in `.env` files committed to the repository.
- `.env` is gitignored; it is for local development only.
- For production or persistent use: store in the platform keyring (Linux: `libsecret`/keyring, macOS: Keychain, Windows: Credential Manager).
- In headless environments: environment variables are acceptable. A `0o600`-restricted local secrets file (e.g., `.env`) is also acceptable as a documented fallback; a world-readable file is not. Document this limitation prominently. See [ADR-003](decisions/ADR-003.md) for the full credential-handling rules.
- Secrets must not appear in log output, error messages, or stack traces.

## Log redaction

The structured logger must redact before writing:
- Email addresses.
- Phone numbers.
- API keys and tokens (any string matching common secret patterns).
- File path contents that contain personal data.

## Remote inference consent

No candidate data may be transmitted to a remote inference provider without:
1. Explicit per-provider opt-in by the user.
2. The user acknowledging the provider's data-handling policy.
3. PII redaction applied to the prompt where the task does not require personal details.

See [docs/provider_policy.md](provider_policy.md).

## Prompt injection

Job descriptions, application questions, and other external content are untrusted. When this content is included in an LLM prompt:
- It must be clearly delimited from instructions.
- Outputs must be reviewed by the candidate before use.
- Cairn must not autonomously act on LLM outputs that were constructed from external content.

This risk cannot be fully mitigated. Human review of LLM-assisted outputs is a required process control.

## Malicious file handling

- Uploaded files (resumes, documents) are validated before processing:
  - Signature and size checks.
  - Encryption detection (encrypted PDFs are rejected cleanly, not silently failed).
  - Page count bounds.
- Extracted text is treated as untrusted data throughout the pipeline.
- File storage paths are content-addressed (SHA-256), not derived from user-supplied filenames.
- Path traversal: `original_name` is display metadata only; it is never used as a filesystem path.

## LaTeX injection

All candidate-supplied content (names, descriptions, statement bullets) is escaped through `escape_latex()` before insertion into a LaTeX template. The escaping covers all LaTeX special characters. No LLM may generate raw LaTeX commands or environments.

## SQL injection

All database queries use SQLAlchemy parameterised queries. No raw SQL string interpolation with untrusted values.

## Backups

- Backups must maintain the same file permissions as the source (`0o600`).
- The SQLite online backup API is used; it does not lock the database for the duration.
- Resume source files (`BROKEJ_SOURCE_STORAGE`) must be backed up separately from the database.
- Remote backup transport is a deployment-level concern outside P0–P9 scope.

## Export and deletion

- Users can export their data at any time using `brokej db backup`.
- Profile data is append-only by design (immutable versions).
- **A supported data-deletion workflow does not yet exist.** Deletion currently requires direct database access. A `delete-account` or selective-deletion command is planned but not implemented. Do not claim a deletion workflow is available until it is.

## API security

The FastAPI adapter binds to `127.0.0.1` by default. It has no authentication.

**Do not bind publicly until authentication and transport security are added.** This is an explicit P0 limitation, not an oversight. External API authentication and HTTPS are deployment work outside the initial scope.

**Localhost browser-origin risk**: the local API does not add CORS headers and has no authentication. The practical consequences differ by request type and client:

- **Simple browser requests** (GET, HEAD, POST with `application/x-www-form-urlencoded` / `multipart/form-data` / `text/plain`): the browser sends these without a preflight check. They execute on the server. The browser blocks cross-origin JavaScript from reading the response, so response data is not exfiltrated to the requesting page — but the request itself reaches the server and any state changes it triggers take effect.
- **Preflighted browser requests** (DELETE, PUT, PATCH, POST with `application/json`, custom headers): the browser sends an `OPTIONS` preflight first. Because the local API returns no permissive CORS headers, the browser aborts before sending the actual request — the server never receives it. This reduces the browser-based CSRF risk for these methods.
- **Non-browser clients** (any local process, `curl`, scripting language HTTP libraries): CORS is a browser-only enforcement mechanism. Non-browser callers are not subject to CORS restrictions at all. Any process on the same machine, or any host that can reach the API socket, can call any endpoint with any HTTP method and read all responses.

**CORS is not authentication and is not complete CSRF protection.** It prevents cross-origin browsers from reading responses and blocks most preflighted methods from executing, but it does not prevent simple-method execution from browser pages or any access from non-browser clients. The local API must not be treated as secure against local processes or non-browser tools based on CORS alone. Mitigations for a future phase include: request authentication tokens, CORS origin restrictions, or Unix socket binding. See [ADR-008](decisions/ADR-008.md).

## Hosted deployment (deferred)

Hosted deployment is deferred to P10. It requires a separate, independent security review covering:
- Authentication and authorisation.
- Transport encryption (TLS).
- Multi-tenancy data isolation.
- Remote backup with encryption.
- Rate limiting and abuse prevention.
- Audit logging for privileged operations.
- Vulnerability disclosure policy.

This document does not cover hosted deployment.

# Implementation plan

Status: P0 architecture freeze
Last reviewed: 2026-11-22

## Overview

| Phase | Name | Status |
|-------|------|--------|
| P0 | Architecture freeze and documentation | **In progress** |
| P1 | Cairn identity, package/runtime migration | Planned |
| P2 | Port existing candidate profile and discovery core | Planned |
| P3 | Deterministic evaluation and provenance | Planned |
| P4 | Optional embeddings and privacy-gated LLM router | Planned |
| P5 | Evidence-linked resume system | Planned |
| P6 | Local Textual TUI | Planned |
| P7 | Application packets and answer vault | Planned |
| P8 | Durable daemon and notifications | Planned |
| P9 | Additional permitted sources | Planned |
| P10 | Hosted deployment | Deferred (security-gated) |

---

## P0 — Architecture freeze and documentation

**Goal**: Settle the nine foundational ADRs. Produce a consistent, honest documentation set. No implementation code changes.

### Exit criteria

- [ ] `cairn/p0-architecture` branch contains only intended P0 documentation changes with no unrelated modifications. P0 documentation changes are intentionally left unstaged and uncommitted for owner review; a clean working tree is not required.
- [ ] ADR-001 through ADR-009 written and consistent with each other.
- [ ] `README.md` accurately reflects current implementation and does not advertise unimplemented features as working.
- [ ] `docs/product_scope.md` correctly separates implemented, planned, and explicitly excluded capabilities.
- [ ] `docs/architecture.md` describes the ports-and-adapters target.
- [ ] `docs/data_model.md` covers all five migrations, four state machines, and target additions.
- [ ] `docs/source_capabilities.md` distinguishes fixture-tested from live-tested.
- [ ] `docs/provider_policy.md` defines three inference modes with consent rules.
- [ ] `docs/security_and_privacy.md` covers local threat model and data classification.
- [ ] No LinkedIn DOM extraction in any roadmap document.
- [ ] No permanent free-tier inference guarantees.
- [ ] No-LLM mode is fully documented as a useful, complete mode.
- [ ] Remote inference requires explicit consent in every document that mentions it.
- [ ] Template ownership and PDF compilation limitation explicitly documented.
- [ ] Apache-2.0 licence accurately represented.
- [ ] `docs/decisions/` contains ADR-001 through ADR-009.
- [ ] No ADR-010 through ADR-013 written yet.
- [ ] All documents internally consistent in terminology.
- [ ] `git diff --check` passes on documentation files.

### Documents produced

See [docs/decisions/](decisions/) for ADR-001 through ADR-009.

---

## P1 — Cairn identity, package/runtime migration

**Goal**: Rename the package, CLI, environment prefix, and database schema references from `brokej_search`/`brokej`/`BROKEJ_` to `cairn`. Preserve all existing candidate data.

### Prerequisites

P0 exit criteria fully met and documentation approved by repository owner.

### Scope

- Rename Python package from `brokej_search` to `cairn`.
- Rename CLI entry point from `brokej` to `cairn`.
- Rename `BROKEJ_` environment prefix to `CAIRN_`.
- **Inventory database values first**: before writing any migration, inspect the actual database to determine which rows (if any) store the old names as string values (e.g., `connector_type`, `extractor_name`, `engine_version`, log fields). Only write a migration if stored values must change. Do not create a needless migration or rewrite historical migrations 0001–0005.
- Update `pyproject.toml`, `alembic.ini`, `.env.example`.
- Update all documentation to reflect new names.
- Preserve backward-compatibility path for existing databases.

### Not in P1

- Module boundary enforcement (P2).
- New features.

---

## P2 — Port existing candidate profile and discovery core

**Goal**: Align the existing `career_profile`, `discovery`, and `github` modules with the target module boundaries from ADR-001. Enforce dependency rules. No net-new user features.

### Scope

- Rename `career_profile/` to `profile/`.
- Rename `github/` to `integrations/github/`.
- Enforce domain module dependency rules (no FastAPI/Textual/provider SDK imports in domain modules).
- Extract shared application use cases so CLI, API, and future TUI call the same code.
- Add import linting to CI to enforce boundaries.
- Add `storage/` module for content-addressed file operations.

---

## P3 — Deterministic evaluation and provenance

**Goal**: Port the evaluation module to the target boundaries and implement proper relational provenance (many-to-many `derivation_inputs` table).

### Scope

- Rename `evaluation/` to align with target.
- Implement `job_description_snapshots` and `requirement_source_snapshots` tables (additive migration; backwards-compatible with existing `requirement_source_hash` values).
- Implement `job_source_appearance_snapshots` for append-only raw payload history.
- Implement `derivation_records` and `derivation_inputs` tables (additive migration).
- Replace JSON-serialised input-list provenance with proper relational edges.
- Add `provenance/` module with canonical serialisation rules and versioned algorithm identifiers.
- Do not backfill historical assessments whose original description text is no longer recoverable; retain their `requirement_source_hash` values unchanged.

---

## P4 — Optional embeddings and privacy-gated LLM router

**Goal**: Add optional vector retrieval and a privacy-enforcing LLM router. No capability degrades if neither is configured.

### Scope

- Implement `embeddings/` module with rebuildable vector index.
- Implement `llm/` module with explicit consent gate.
- Support at minimum: local OpenAI-compatible endpoint; one verified hosted provider.
- Validate that discovery and evaluation continue to function when embeddings and LLM are both unconfigured.
- Implement keyring-based credential storage.

---

## P5 — Evidence-linked resume system

**Goal**: Stabilise the resume module as a first-class system with multi-template support, structured diffing, and compilation validation.

### Scope

- Align `tailoring/` with target `resume/` module boundary.
- Support multiple templates in the template registry.
- Implement structured change detection and diff output.
- Validate compilation against a real LaTeX environment in CI (optional/skipped if no compiler available).
- Document template authoring guide.

---

## P6 — Local Textual TUI

**Goal**: Implement a terminal user interface using Textual. The TUI calls the same application use cases as the CLI and API.

### Scope

- Browse jobs, view assessments, approve/reject opportunities.
- View profile and evidence.
- Review tailored resume and application materials.
- No business logic in the TUI itself.

---

## P7 — Application packets and answer vault

**Goal**: Implement the application lifecycle: packet preparation, answer vault, manual submission handoff.

### Scope

- `applications` table and lifecycle state machine.
- Answer vault with binary sensitive/non-sensitive classification and review-before-reuse gate.
- Manual submission handoff: produce a submission packet and instructions.
- Prohibit: government IDs, passwords, OTPs as reusable vault fields.
- Prohibit: automated submission.

---

## P8 — Durable daemon and notifications

**Goal**: Make the discovery scheduler production-quality with crash recovery, structured notifications, and health reporting.

### Scope

- Durable daemon process with supervised restart.
- Notification dispatch (email, system notification, webhook) without owning state transitions.
- Health and status reporting.

---

## P9 — Additional permitted sources

**Goal**: Add connectors for Adzuna, Remotive, or other sources that have documented, permitted APIs.

### Prerequisites per source

- Current API documentation reviewed.
- Terms of service confirmed to permit automated access.
- Fixtures written and passing.
- Live smoke test completed.

---

## P10 — Hosted deployment (deferred, security-gated)

**Goal**: Enable Cairn to run as a hosted multi-user service.

This phase is a separate project with its own security review. Prerequisites:

- Authentication and authorisation implementation.
- Transport security (TLS).
- Multi-tenancy data isolation.
- Remote backup with encryption.
- Rate limiting and abuse prevention.
- Vulnerability disclosure policy.

No implementation work for P10 begins without an independent security review sign-off.

---

## ADR schedule

| ADR | Phase |
|-----|-------|
| ADR-001 through ADR-009 | P0 (drafted — pending owner approval) |
| ADR-010 (Daemon architecture) | P8 |
| ADR-011 (TUI design) | P6 |
| ADR-012 (Hosted deployment security) | P10 |
| ADR-013 (Additional source integration) | P9 |

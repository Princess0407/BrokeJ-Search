# Product scope

Status: Cairn P0 architecture freeze
Last reviewed: 2026-11-22

## Product definition

Cairn is a local-first job-search assistant that discovers permitted opportunities, evaluates them against a candidate's versioned career evidence and preferences, prepares transparent application materials, and keeps consequential decisions under explicit human control.

## Foundational promises

1. The local product works without a hosted server.
2. Core discovery and deterministic evaluation work without an LLM.
3. Local inference is optional and user-configured.
4. Remote inference is disabled until the user explicitly consents to the provider, data policy, and intended use.
5. Every recommendation and generated factual claim is traceable to its supporting evidence.
6. Job approval, material approval, and final application submission are distinct actions.
7. Users own their local data and can inspect, correct, export, and back up it. A deletion workflow is planned; it is not yet implemented.

## Operating modes

### No-LLM mode (default)

This mode is the product. It is not a broken fallback.

**Currently working** (M1–M5 implementation):
- Resume ingestion and versioned career profile
- Evidence queries and skill normalization
- Permitted job discovery (Greenhouse, Lever, Ashby)
- Deterministic requirement decomposition and evaluation
- Eligibility and hard-constraint checking
- Evidence-backed recommendations
- Resume tailoring plan (entity selection and ranking)
- Database backup and export

**Planned No-LLM capabilities** (not yet implemented; phases P7+):
- Manual review workflow (TUI — P6)
- Application packet preparation (structural content — P7)
- Application tracking and answer vault (P7)

### Local-LLM mode

User configures a local OpenAI-compatible inference endpoint (Ollama, vLLM, LM Studio, or similar). No candidate data is sent to a remote inference provider. Configuration is explicit; Cairn does not auto-detect local inference.

### Remote-LLM mode

Disabled by default. Requires explicit per-provider opt-in. Each provider must have an associated privacy disclosure. No pooled shared keys. No hardcoded free-tier quotas or permanent credit promises.

## Current capabilities (implemented and verified)

| Capability | Notes |
|---|---|
| PDF resume ingestion | Deterministic, conventional heading/bullet format |
| Immutable profile versions | Semantic no-op detection, full diff support |
| Evidence edges | Skills linked to work statements and source fragments |
| Independently versioned preferences | Explicit unknown values |
| Greenhouse connector | Public board API; fixture-tested |
| Lever connector | Public postings API, global and EU; fixture-tested |
| Ashby connector | Public job board API; fixture-tested |
| Source registry and run history | Checkpoints, retries, rate limiting, failure isolation |
| Conservative deduplication | Potential-duplicate state for uncertain matches |
| Job lifecycle events | Separate from future application lifecycle |
| Deterministic requirement decomposition | Source-referenced, content-hashed |
| Multidimensional evaluation | Qualification, eligibility, growth, preference, confidence |
| Evidence-backed recommendations | Deterministic critic, manual-review flags |
| 30-case benchmark | Consistency regression; not a ground-truth accuracy claim |
| Public GitHub evidence | Opt-in, bounded, public-only |
| Claim reconciliation | Candidate correction notes alongside extraction |
| Resume tailoring plan | Evidence-linked entity selection; never invents content |
| LaTeX marker-based rendering | Template-owner must supply `%%BROKEJ:section%%` markers |
| PDF compilation | Requires local LaTeX; not tested in CI |
| SQLite database with Alembic migrations | Migrations 0001–0005; PostgreSQL-portable schema |
| SQLite online backup | Integrity and foreign-key verification |
| FastAPI local adapter | Local-only; no authentication |
| APScheduler recurring worker | Daily discovery interval |

## Planned capabilities (not yet implemented)

| Capability | Phase |
|---|---|
| Package and CLI renamed to `cairn` | P1 |
| Local Textual TUI | P6 |
| Application packets and answer vault | P7 |
| Optional embeddings (retrieval aid) | P4 |
| Privacy-gated LLM router | P4 |
| Durable daemon and notifications | P8 |
| Additional permitted sources | P9 |

## Non-goals (explicitly excluded)

| Exclusion | Reason |
|---|---|
| Automated application submission | High-stakes, requires per-submission explicit confirmation; deferred |
| CAPTCHA or authentication bypass | Prohibited in all phases |
| LinkedIn DOM capture or scraping | Prohibited; no permitted discovery API available |
| Anti-bot circumvention | Prohibited in all phases |
| Hosted multi-user deployment | P10, requires separate security-gated project |
| Government IDs, passwords, OTPs in answer vault | Prohibited |
| Pooled shared inference provider keys | Prohibited |
| Permanent free-tier inference guarantees | Provider policies change; no guarantees made |

## Package and CLI names (P0 transitional state)

The product is Cairn. The package, CLI, and environment prefix have not been renamed yet:

- Existing package: `brokej_search`
- Existing CLI: `brokej`
- Existing environment prefix: `BROKEJ_`

Do not use `pip install cairn` or `cairn` commands until P1 is complete and verified.

## Historical context

BrokeJ-Search was the original project name. Milestones 1–5 were implemented under that name. The engineering re-engineering blueprint (Cairn Reengineering Blueprint) supersedes architectural assumptions in the original v1.0 Technical Design Document where they conflict.

# Architecture

Status: **pending owner approval** — P0 architecture freeze
Last reviewed: 2026-11-22

## Design pattern

Cairn is a **ports-and-adapters modular monolith**. It ships as one Python process and one deployable unit.

In ports-and-adapters (hexagonal) terminology:

- **Driving adapters** (primary): `cli`, `tui`, `api`, `daemon` — they initiate interactions with the application, calling through ports into the application core.
- **Ports**: abstract interfaces/contracts defined by the application core. Driving adapters call in through *primary ports* (e.g., `ProfileService`, `DiscoveryService`). The application calls out through *secondary ports* (e.g., `JobConnector`, `LLMProvider`) implemented by driven adapters.
- **Application use cases**: the shared business logic layer — `profile`, `discovery`, `evaluation`, `resume`, `applications`. All driving adapters call the same use cases; none reimplement business rules.
- **Driven adapters** (secondary/infrastructure): `database`, `storage`, `connectors`, `llm`, `integrations`, `embeddings` — called by the application core through ports.

Domain modules do not import driving adapter packages (FastAPI, Textual, APScheduler, provider SDKs).

See [ADR-001](decisions/ADR-001.md) for the full rationale.

## Module map

```
┌──────────────────────────────────────────────────────────────────┐
│              Driving adapters (inbound)                           │
│   cli.py    daemon/    tui/        api/                           │
└────────────────────────────┬─────────────────────────────────────┘
                             │  call shared use cases via primary ports
┌────────────────────────────┴─────────────────────────────────────┐
│                 Application use cases (core)                      │
│   profile/     discovery/   evaluation/   resume/   applications/ │
└───────────────┬────────────────────────────────────┬─────────────┘
                │  calls via secondary ports          │
┌───────────────┴──────────────────┐    ┌────────────┴─────────────┐
│   Driven adapters — Persistence  │    │  Driven adapters — Outbound│
│   database/    storage/          │    │  connectors/  llm/        │
│   provenance/  embeddings/       │    │  integrations/            │
│                                  │    │  notifications/           │
└──────────────────────────────────┘    └──────────────────────────┘
```

## Module responsibilities

### Core infrastructure

| Module | Responsibility |
|--------|----------------|
| `core` | Settings (`BROKEJ_` prefix), structured logging with redaction, shared exceptions, HTTP client primitives |
| `database` | SQLAlchemy base, engine/session factory, migration environment, backup commands |
| `storage` | Content-addressed private file storage with restrictive permissions |
| `provenance` | Content checksums, derivation records, hash canonicalisation |

### Domain modules

| Module | Responsibility |
|--------|----------------|
| `profile` | Candidate, immutable profile versions, entities, statements, skills, evidence edges, preferences, ingestion, validation |
| `discovery` | Connector port contract, source registry, discovery runs, deduplication, job lifecycle; defines *what* scheduled operations do, not *when* they run |
| `evaluation` | Requirement decomposition, qualification/eligibility/growth/preference assessments, recommendations, benchmark |
| `resume` | Template registry, tailoring plan, LaTeX adapter, PDF compilation |
| `applications` | Application packets, answer vault, submission handoff |

### Driven adapter modules (infrastructure/external)

| Module | Responsibility |
|--------|----------------|
| `embeddings` | Optional vector index (rebuildable cache); not required for core functionality |
| `llm` | Privacy-gated LLM router, provider adapters, consent enforcement |

### Interface modules

| Module | Responsibility |
|--------|----------------|
| `api` | Thin FastAPI adapter; calls application use cases, adds no business logic |
| `tui` | Textual terminal interface (P6) |
| `daemon` | APScheduler adapter and long-running process management; owns the schedule-trigger mechanism, calls `discovery` use cases |
| `notifications` | Notification dispatch; does not own application state transitions |

### Integration modules

| Module | Responsibility |
|--------|----------------|
| `integrations` | GitHub public evidence (opt-in, bounded); future external evidence sources |

## Current package layout (P0 baseline)

The P0 codebase uses `brokej_search` package naming. Module renaming and boundary enforcement are P1–P2 work.

```
src/brokej_search/
├── api.py
├── cli.py
├── runtime.py
├── career_profile/          → target: profile/
│   ├── extraction.py
│   ├── normalization.py
│   ├── parser.py
│   ├── schemas.py
│   └── service.py
├── core/
│   ├── config.py
│   ├── exceptions.py
│   ├── http.py
│   └── logging.py
├── database/
│   ├── base.py
│   └── models.py
├── discovery/
│   ├── connectors/          → target: discovery/connectors/
│   │   ├── ashby.py
│   │   ├── base.py
│   │   ├── greenhouse.py
│   │   ├── lever.py
│   │   └── utils.py
│   ├── deduplication.py
│   ├── scheduler.py
│   ├── schemas.py
│   └── service.py
├── evaluation/
│   ├── requirements.py
│   ├── schemas.py
│   └── service.py
├── github/                  → target: integrations/github/
│   ├── analysis.py
│   ├── client.py
│   └── service.py
└── tailoring/               → target: resume/
    ├── compiler.py
    ├── engine.py
    ├── latex_adapter.py
    ├── schemas.py
    └── service.py
```

## Dependency rules (invariants)

1. Domain modules (`profile`, `discovery`, `evaluation`, `resume`, `applications`) MUST NOT import `fastapi`, `textual`, `apscheduler`, or any provider SDK.
2. `discovery` MUST NOT import `evaluation`, `embeddings`, or `llm`. Discovery must function when no inference is configured.
3. `evaluation` MUST run to completion without `embeddings` or `llm` configured.
4. `api`, `tui`, `cli`, and `daemon` MUST call shared application use cases — never reimplement business rules.
5. `daemon` owns the APScheduler adapter. `discovery` owns what scheduled operations do; it does not import APScheduler directly.
6. `notifications` MUST NOT own application state transitions.
7. `resume` rendering MUST NOT allow an LLM to generate raw LaTeX commands.
8. `llm` MUST enforce explicit privacy consent before dispatching to any remote provider.

## Template contract

Resume templates use `%%BROKEJ:section_name%%` markers. Supported sections: `header`, `summary`, `skills`, `experience`, `projects`, `open_source`, `achievements`, `education`.

All candidate content is escaped through `escape_latex()` before insertion. No LLM output may be inserted as raw LaTeX. See [ADR-006](decisions/ADR-006.md).

## Operating modes

**No-LLM mode (default)**: Discovery, deterministic evaluation, evidence-backed recommendations, and resume tailoring plan generation work without any inference module. Future capabilities (application packet preparation, manual review workflow, application tracking — planned for P6/P7) are also designed to work without an LLM; they are not yet implemented.

**Local-LLM mode**: User-configured local OpenAI-compatible endpoint. No candidate data sent to remote providers.

**Remote-LLM mode**: Disabled by default. Requires explicit per-provider consent. See [ADR-003](decisions/ADR-003.md) and [docs/provider_policy.md](provider_policy.md).

## Persistence

SQLite (`data/brokej.db`) is the local default. Alembic manages migrations. Migrations 0001–0005 are frozen. See [ADR-002](decisions/ADR-002.md).

## State machines

Four independent state machines. See [docs/data_model.md](data_model.md) for the full definitions.

| State machine | Table(s) |
|---------------|----------|
| Listing lifecycle | `jobs.status`, `job_lifecycle_events` |
| Evaluation lifecycle | `qualification_assessments` |
| Application lifecycle | (P7: `applications`) |
| Generated-material lifecycle | `tailored_resumes.approval_status`, `tailored_resumes.compilation_status` |

Listing lifecycle and application lifecycle are independent. A job can remain active after a candidate rejects an opportunity.

## Security boundary

All data is local. The API is local-only by default (`127.0.0.1`). Do not bind publicly without adding authentication and transport security. See [docs/security_and_privacy.md](security_and_privacy.md).

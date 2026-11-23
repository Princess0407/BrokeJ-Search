# Cairn

Cairn (formerly BrokeJ-Search) is a local-first job-search assistant that discovers permitted opportunities, evaluates them against a candidate's versioned career evidence and preferences, prepares transparent application materials, and keeps consequential decisions under explicit human control.

It runs entirely on your machine. It does not submit applications. It does not send your data to any external service unless you explicitly configure a remote inference provider.

## Current status

Milestones 1–5 are implemented. P1 identity migration is complete: the package is `cairn`, the CLI command is `cairn`, and the environment prefix is `CAIRN_`.

| Capability | Status |
|---|---|
| PDF resume ingestion and versioned career profile | Implemented |
| Evidence edges (skills linked to work statements) | Implemented |
| Greenhouse, Lever, Ashby job discovery | Implemented (fixture-tested; live smoke tests not run) |
| Deterministic requirement extraction and evaluation | Implemented |
| Public GitHub evidence (opt-in, bounded) | Implemented |
| Resume tailoring plan (entity selection) | Implemented |
| LaTeX resume rendering with marker-based templates | Implemented |
| PDF compilation | Implemented (requires a local LaTeX compiler; not tested in CI) |
| LLM-assisted generation | Not implemented |
| Application packets and answer vault | Not implemented (P7) |
| Textual TUI | Not implemented (P6) |
| Automated submission | Explicitly excluded from initial roadmap |

## Requirements

- Python 3.12 or newer
- [`uv`](https://docs.astral.sh/uv/)
- A LaTeX distribution (`latexmk`, `pdflatex`, or `xelatex`) if you want PDF compilation

## Setup

```bash
uv sync --all-groups
cp .env.example .env
uv run alembic upgrade head
uv run cairn --help
```

Data is stored under `data/`. Databases, resume copies, templates, and exports are excluded from Git.

Discovery connectors make outbound network requests to configured public job boards (Greenhouse, Lever, Ashby). No candidate data is included in those requests. Your personal resume, profile, and application data remain on your machine unless you explicitly configure a remote inference provider.

## Template requirement

Resume rendering requires your personal LaTeX template at `data/templates/original_template.tex`. This file is intentionally excluded from the repository — it is personal property, not project code. A fresh clone cannot produce a PDF without it.

The template must contain `%%BROKEJ:section_name%%` markers at the positions where your content should appear. Supported sections: `header`, `summary`, `skills`, `experience`, `projects`, `open_source`, `achievements`, `education`. See [docs/architecture.md](docs/architecture.md) for the template contract.

## Configuration

Settings use the `CAIRN_` prefix. The legacy `BROKEJ_` prefix is accepted as a deprecated alias; `CAIRN_` takes precedence when both are set. `BROKEJ_` support will be removed in a future release.

| Variable | Default | Purpose |
|---|---|---|
| `CAIRN_DATABASE_URL` | `sqlite:///./data/brokej.db` | SQLAlchemy database URL |
| `CAIRN_SOURCE_STORAGE` | `./data/sources` | Private content-addressed source copies |
| `CAIRN_LOG_LEVEL` | `INFO` | Structured log level |
| `CAIRN_HTTP_TIMEOUT_SECONDS` | `20` | Connector timeout |
| `CAIRN_DISCOVERY_USER_AGENT` | local application identifier | Provider user agent |
| `CAIRN_DISCOVERY_INTERVAL_MINUTES` | `1440` | Recurring discovery interval |
| `CAIRN_SCHEDULER_TIMEZONE` | `UTC` | Scheduler timezone |

Connector identifiers and non-secret settings are stored in the database. The implemented public connectors require no provider credentials.

## Career profile

```bash
uv run cairn profile ingest --candidate primary --resume Resume-5.pdf
uv run cairn profile show --candidate primary
uv run cairn profile validate --candidate primary
uv run cairn profile evidence --candidate primary --skill Python
uv run cairn profile diff --candidate primary --from 1 --to 2
```

`profile show` omits contact fields by default. Use `--private` only in a trusted local terminal. Re-importing an identical semantic profile records a no-op and does not create a duplicate version.

## Discovery

Register board identifiers explicitly; Cairn does not crawl for company boards:

```bash
uv run cairn discovery source-add \
  --name example-greenhouse --type greenhouse --board example --company "Example Inc"
uv run cairn discovery source-add \
  --name example-lever --type lever --board example --company "Example Inc" --region global
uv run cairn discovery source-add \
  --name example-ashby --type ashby --board example --company "Example Inc"

uv run cairn discovery source-list
uv run cairn discovery run
uv run cairn discovery worker
```

## Evaluation

```bash
uv run cairn assess --candidate primary --job JOB_UUID
```

## API (local only)

```bash
uv run cairn serve --host 127.0.0.1 --port 8000
```

The API is local-only. Do not bind publicly until authentication and transport security are added. OpenAPI documentation is available at `/docs` when running.

## Database operations

```bash
uv run alembic current
uv run alembic upgrade head
uv run cairn db backup --output /tmp/cairn-backup.db
uv run cairn db verify-backup --input /tmp/cairn-backup.db
```

Back up `CAIRN_SOURCE_STORAGE` separately with equivalent private-file permissions.

## Development

```bash
uv run pytest
uv run pytest --cov=cairn
uv run ruff check .
uv run ruff format --check .
uv run mypy src
```

## Known limitations

- **Template not included**: A personal LaTeX template is required for PDF output; it is excluded from the repository.
- **PDF compilation untested in CI**: The LaTeX renderer is tested; live compilation requires a local LaTeX distribution and has not been run in an automated environment.
- **Fixture-tested connectors**: Greenhouse, Lever, and Ashby connectors pass fixture-based tests. Live provider smoke tests have not been run.
- **No LLM integration**: Requirement extraction, evaluation, and resume tailoring are deterministic heuristics. LLM-assisted generation is a planned feature (P4) requiring explicit user consent.
- **No automated submission**: Application submission is manually performed by the candidate from the prepared packet.
- **SQLite single-writer**: One concurrent writer. Adequate for local single-user operation.
- **Parsing is deterministic and conservative**: OCR and non-conventional resume layouts are deferred.

## Licence

Apache-2.0. See [LICENSE](LICENSE).

## Documentation

- [Architecture](docs/architecture.md)
- [Data model](docs/data_model.md)
- [Product scope](docs/product_scope.md)
- [Source capabilities](docs/source_capabilities.md)
- [Provider policy](docs/provider_policy.md)
- [Security and privacy](docs/security_and_privacy.md)
- [Implementation plan](docs/implementation_plan.md)
- [Architectural decisions](docs/decisions/)

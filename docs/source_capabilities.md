# Discovery source capabilities

Last reviewed: 2026-11-22

## Status language

| Status | Meaning |
|--------|---------|
| **Implemented (fixture-tested)** | Connector exists and passes deterministic mocked-response tests. No live provider smoke test has been run. |
| **Implemented (live-smoke-tested)** | Connector passes fixture tests AND has been verified against the live provider. |
| **Planned** | Connector design has been started or approved; not yet implemented. |
| **Deferred** | May be implemented in a future phase after further review. |
| **Prohibited / manual only** | Will not be automated. Only user-provided links or official integrations are accepted. |

**Fixture-tested does not mean live-tested.** Provider APIs can change between the time fixtures were saved and when the connector runs in production. Revalidate against live APIs before relying on a connector in production.

## Capability matrix

| Source | Public interface | Auth | Pagination | Phase decision |
|--------|-----------------|------|-----------|---------------|
| Greenhouse Job Board | Documented public GET API | None | No cursor; item hash | **Implemented (fixture-tested)** |
| Lever Postings | Documented public Postings API | None | skip/limit | **Implemented (fixture-tested)** |
| Ashby public job board | Documented public GET API | None | Full board; item hash | **Implemented (fixture-tested)** |
| Company career pages | Varies by employer | Varies | Varies | **Deferred** (except companies using above ATS connectors) |
| Wellfound | No permitted discovery API | Account | N/A | **Prohibited** — terms restrict harvesting/scraping |
| YC Work at a Startup | No public discovery API identified | Some | N/A | **Deferred** — accept user-provided URLs only |
| Indeed | Partner provisioned API (posting/management, not discovery) | OAuth/partner | Product-specific | **Prohibited** — do not scrape search results |
| LinkedIn | Partner Talent APIs (posting/management) | OAuth/approved | Product-specific | **Prohibited** — no general discovery API; no scraping |
| Adzuna | Public search API (requires registration) | API key | Cursor-based | **Deferred** — pending API terms review |
| Remotive | Public RSS feed | None | Feed | **Deferred** — pending terms and schema review |
| X/Twitter | Official API (authenticated, rate-limited) | Required | Cursor | **Deferred** — leads only, not verified vacancies |
| RSS/community boards | Per-feed | Usually none | Feed timestamps | **Deferred** — extension point, per-feed review required |
| Manual import | User-supplied URL or file | User supplies | N/A | **Deferred** — planned after initial connectors |

**LinkedIn DOM capture is permanently removed from the roadmap.** Passive DOM extraction from browser sessions is scraping by another name and is prohibited.

## Implemented connector details

### Greenhouse

- **API**: `boards-api.greenhouse.io/v1/boards/{token}/jobs`
- **Auth**: None required for published jobs
- **Pagination**: No cursor; full board list. HTTP ETags/response hash prevent reprocessing unchanged boards.
- **Configuration**: `board_token` (required), company name and website, optional rate and page settings
- **Fetch strategy**: GET with `content=true`. Per-job detail fetch only when list payload is missing a documented field.
- **Source ID**: Greenhouse posting ID
- **Testing**: Fixture-tested. Live smoke test: not run.
- **Policy URL**: [Greenhouse Job Board API docs](https://docs.greenhouse.io/job-board.html)
- **Policy last reviewed**: 2026-11-11

### Lever

- **API**: `api.lever.co/v0/postings/{site}` (global); `api.eu.lever.co/v0/postings/{site}` (EU)
- **Auth**: None for published listings
- **Pagination**: `skip`/`limit`. No updated-since cursor; hash unchanged postings to avoid reprocessing.
- **Configuration**: `board_identifier` (site name), region (`global` or `eu`), company name
- **Testing**: Fixture-tested. Live smoke test: not run.
- **Policy URL**: [Lever Postings API](https://github.com/lever/postings-api)
- **Policy last reviewed**: 2026-11-11

### Ashby

- **API**: `api.ashbyhq.com/posting-api/job-board/{name}`
- **Auth**: None for public board
- **Pagination**: Full board response; no public cursor. Hash response/items.
- **Configuration**: `board_identifier` (board name), company name
- **Source ID**: Derived from job URL (the public response does not expose a stable separate job ID)
- **Testing**: Fixture-tested. Live smoke test: not run.
- **Policy URL**: [Ashby public Job Postings API](https://developers.ashbyhq.com/docs/public-job-posting-api)
- **Policy last reviewed**: 2026-11-11

## Planned sources (P9+)

| Source | Prerequisite before implementation |
|--------|-----------------------------------|
| Adzuna | Review current API terms; test with real API key; write fixtures |
| Remotive | Review current feed terms and schema; write fixtures |
| Manual import | Implement URL/file import with provenance tracking |

## Source policy principles

1. A connector is only implemented for a source that has a documented, public, permitted API or feed.
2. Connectors do not submit applications, extract questionnaire forms, or access authenticated user sessions.
3. Each connector must have fixture-based tests before being considered implemented.
4. Provider interfaces and terms change. Revalidate against current documentation before enabling a connector in a new environment.
5. Scraping, DOM extraction, and login automation are prohibited regardless of how they are labelled.

## Primary references

- [Greenhouse Job Board API](https://docs.greenhouse.io/job-board.html)
- [Lever Postings API](https://github.com/lever/postings-api)
- [Ashby public Job Postings API](https://developers.ashbyhq.com/docs/public-job-posting-api)
- [Wellfound Talent General Terms](https://wellfound.com/terms) — harvesting/scraping restricted
- [Indeed Partner Documentation](https://docs.indeed.com/) — partner/provisioned APIs; not a general search feed
- [LinkedIn Job Posting API](https://learn.microsoft.com/en-us/linkedin/talent/job-postings/api/create-jobs) — approved employer API; not a general discovery feed

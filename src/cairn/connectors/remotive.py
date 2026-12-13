from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

from cairn.connectors.base import JobConnector
from cairn.connectors.utils import html_to_text, opportunity_type, parse_datetime
from cairn.core.exceptions import ConnectorSchemaError
from cairn.discovery.schemas import ConnectorPage, JobObservation

_EMPLOYMENT_MAP = {
    "full_time": "full_time",
    "part_time": "part_time",
    "contract": "contract",
    "freelance": "contract",
    "internship": "internship",
}


class RemotiveConnector(JobConnector):
    """https://remotive.com/api/remote-jobs — a cross-company remote-job feed,
    not a single employer's board. `board_identifier` doubles as an optional
    free-text search term (empty string fetches the unfiltered feed);
    `config["category"]` and `config["company_name_filter"]` map to the
    API's own `category`/`company_name` query parameters.

    Terms compliance (reviewed 2026-12-06, see docs/source_capabilities.md):
    Remotive's API requires no key. Its published terms ask for (a) no more
    than ~2 requests/minute and a recommended cap of ~4/day, (b) a link back
    to the Remotive listing URL with attribution, (c) no republishing to
    third-party job boards (Jooble, Neuvoo, Google Jobs, LinkedIn Jobs, etc).
    Cairn's discovery scheduler defaults to one run per day (well under the
    daily cap) and never republishes anything — it is a private, single-
    candidate matching tool, not a job board; `listing_url` is always the
    Remotive detail page, preserving the attribution link.
    """

    connector_type = "remotive"

    async def fetch(self, checkpoint: dict[str, Any] | None = None) -> AsyncIterator[ConnectorPage]:
        url = "https://remotive.com/api/remote-jobs"
        params: dict[str, Any] = {}
        if self.board_identifier:
            params["search"] = self.board_identifier
        if self.config.get("category"):
            params["category"] = self.config["category"]
        if self.config.get("company_name_filter"):
            params["company_name"] = self.config["company_name_filter"]

        payload, headers = await self.request_json(url, params)
        if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
            raise ConnectorSchemaError("Remotive response must contain a jobs list")

        jobs = []
        for item in payload["jobs"]:
            if not isinstance(item, dict):
                raise ConnectorSchemaError("Remotive job must be an object")
            jobs.append(self.normalize(item))

        yield ConnectorPage(
            jobs=jobs,
            checkpoint={"complete": True, "count": len(jobs)},
            response_hash=self.response_hash(payload),
            etag=headers.get("ETag"),
            last_modified=headers.get("Last-Modified"),
        )

    def normalize(self, item: dict[str, Any]) -> JobObservation:
        if item.get("id") is None or not item.get("title") or not item.get("url"):
            raise ConnectorSchemaError("Remotive job is missing id, title, or url")
        job_url = str(item["url"])
        raw_type = str(item.get("job_type") or "unknown").strip().casefold()
        employment = _EMPLOYMENT_MAP.get(raw_type, "unknown")
        location_text = str(item.get("candidate_required_location") or "").strip()
        description_html = item.get("description")
        salary = str(item.get("salary") or "").strip()

        return JobObservation(
            source_job_id=str(item["id"]),
            title=str(item["title"]).strip(),
            company_name=str(item.get("company_name") or "Unknown").strip(),
            description_text=html_to_text(description_html) if description_html else "",
            description_html=str(description_html) if description_html else None,
            listing_url=job_url,
            application_url=job_url,
            locations=[location_text] if location_text else [],
            # Remote-only by construction: this feed only lists remote jobs.
            work_arrangement="remote",
            employment_type=employment,
            opportunity_type=opportunity_type(str(item["title"]), employment),
            compensation={"text": salary} if salary else None,
            posting_date=parse_datetime(item.get("publication_date")),
            raw=item,
            field_origins={
                "title": "source_stated",
                "description_text": "source_stated",
                "locations": "source_stated",
                "employment_type": "source_stated",
                "work_arrangement": "parser_extracted",
                "compensation": "source_stated",
                "opportunity_type": "parser_extracted",
            },
        )

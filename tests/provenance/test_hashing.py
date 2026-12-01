"""Tests for provenance hashing determinism and version contracts."""

from __future__ import annotations

import hashlib
import json

from cairn.evaluation.schemas import RequirementSource
from cairn.provenance.hashing import (
    NORMALIZATION_VERSION,
    SERIALIZATION_VERSION,
    canonical_source_json,
    description_content_hash,
)


def test_description_content_hash_determinism() -> None:
    text = "We are looking for a Python developer."
    h1 = description_content_hash(text)
    h2 = description_content_hash(text)
    assert h1 == h2
    assert len(h1) == 64  # SHA-256 hex


def test_description_content_hash_input_sensitivity() -> None:
    h1 = description_content_hash("Python developer")
    h2 = description_content_hash("python developer")
    assert h1 != h2


def test_description_content_hash_is_text_byte_hash() -> None:
    text = "hello"
    expected = hashlib.sha256(text.encode()).hexdigest()
    assert description_content_hash(text) == expected


def test_canonical_source_json_determinism() -> None:
    source = RequirementSource(
        description="We need Python.",
        required_skills=["Python", "SQL"],
        preferred_skills=["Docker"],
        experience_requirements="2+ years",
        locations=["Remote"],
        work_arrangement="remote",
    )
    j1 = canonical_source_json(source)
    j2 = canonical_source_json(source)
    assert j1 == j2


def test_canonical_source_json_sort_keys() -> None:
    source = RequirementSource(
        description="desc",
        work_arrangement="unknown",
    )
    j = canonical_source_json(source)
    parsed = json.loads(j)
    keys = list(parsed.keys())
    assert keys == sorted(keys)


def test_canonical_source_json_matches_service_hash() -> None:
    """canonical_source_json must produce the same hash as EvaluationService._source_hash."""
    from cairn.evaluation.service import EvaluationService

    source = RequirementSource(
        description="Build scalable APIs.",
        required_skills=["Python", "FastAPI"],
        preferred_skills=["Kubernetes"],
        experience_requirements="3+ years",
        education_requirements="CS degree",
        locations=["New York"],
        work_arrangement="hybrid",
    )
    expected_hash = EvaluationService._source_hash(source)
    actual_hash = hashlib.sha256(canonical_source_json(source).encode()).hexdigest()
    assert actual_hash == expected_hash


def test_hash_version_constants_are_non_empty_strings() -> None:
    assert isinstance(NORMALIZATION_VERSION, str) and NORMALIZATION_VERSION
    assert isinstance(SERIALIZATION_VERSION, str) and SERIALIZATION_VERSION


def test_distinct_hash_kinds_differ() -> None:
    """description content hash and requirement_source hash differ for the same text."""
    text = "We need Python developers."
    source = RequirementSource(description=text)
    desc_hash = description_content_hash(text)
    source_hash = hashlib.sha256(canonical_source_json(source).encode()).hexdigest()
    assert desc_hash != source_hash


def test_canonical_source_json_uses_default_separators() -> None:
    """canonical_source_json must use default (spaced) separators to match _source_hash."""
    source = RequirementSource(description="a", required_skills=["x", "y"])
    j = canonical_source_json(source)
    assert ", " in j and ": " in j

from __future__ import annotations

import hashlib
import json
from typing import Any

NORMALIZATION_VERSION = "html_to_text-v1"
SERIALIZATION_VERSION = "RequirementSource-v1"


def description_content_hash(normalized_text: str) -> str:
    """SHA-256 of text bytes — hashes the byte sequence without extra serialisation."""
    return hashlib.sha256(normalized_text.encode()).hexdigest()


def canonical_source_json(source: Any) -> str:
    """Canonical JSON for a RequirementSource — sort_keys=True, default separators.

    Must match the algorithm used by EvaluationService._source_hash().
    """
    return json.dumps(source.model_dump(mode="json"), sort_keys=True)

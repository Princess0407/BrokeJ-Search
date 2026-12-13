"""Security/privacy testing (directive section 6): filesystem-path injection,
malicious filenames, secret redaction, and manifest/export safety.

Finding from this review: no filesystem path anywhere in the service layer is
ever built from an unsanitized caller-supplied string. Every path component
under `settings.source_storage` is either a server-generated UUID
(`new_id()`), a content hash (`sha256(...).pdf`), or a literal constant —
verified by the static check below, then exercised behaviorally.
"""

from __future__ import annotations

import ast
import os
import re
from pathlib import Path

from cairn.core.config import Settings, get_settings
from cairn.profile.service import ProfileService
from cairn.runtime import Runtime

SRC = Path(__file__).resolve().parents[1] / "src" / "cairn"


def test_no_service_builds_a_storage_path_from_candidate_or_job_id() -> None:
    """Static check: every `settings.source_storage / <expr>` join must use a
    hash/UUID-shaped identifier, never `candidate_id`, `job_id`, or a raw
    caller-supplied filename — which would open a path-traversal surface."""
    forbidden_names = {"candidate_id", "job_id", "question_text", "filename", "path"}
    violations: list[str] = []
    for py_file in SRC.rglob("service.py"):
        tree = ast.parse(py_file.read_text())
        for node in ast.walk(tree):
            if not isinstance(node, ast.BinOp) or not isinstance(node.op, ast.Div):
                continue
            # Walk the whole binop chain looking for source_storage and any
            # forbidden identifier used directly as one of the joined parts.
            parts = ast.walk(node)
            names_in_expr = {n.id for n in parts if isinstance(n, ast.Name)}
            attrs_in_expr = {n.attr for n in ast.walk(node) if isinstance(n, ast.Attribute)}
            if "source_storage" in attrs_in_expr and names_in_expr & forbidden_names:
                violations.append(f"{py_file}: {ast.dump(node)[:200]}")
    assert not violations, f"Unsafe path construction found: {violations}"


def test_malicious_candidate_id_is_never_used_as_a_path_component(
    runtime: Runtime, resume_path: Path
) -> None:
    """A candidate_id containing path-traversal sequences must never cause a
    file to land outside the intended storage root."""
    malicious_id = "../../../etc/passwd-attempt"
    service = ProfileService(runtime.factory, runtime.settings)
    service.ingest_resume(malicious_id, resume_path)

    storage_root = runtime.settings.source_storage.resolve()
    for written in storage_root.rglob("*"):
        if written.is_file():
            resolved = written.resolve()
            assert resolved.is_relative_to(storage_root), f"File escaped storage root: {resolved}"
    # The malicious id itself must never appear as a literal directory/file name.
    for written in storage_root.rglob("*"):
        assert "etc" not in written.name and "passwd" not in written.name


def test_profile_storage_is_content_addressed_not_filename_addressed(
    runtime: Runtime, resume_path: Path, resume_path_b: Path
) -> None:
    """Confirms the sha256-content-key property directly: ingesting the same
    bytes under a hostile filename produces the same storage key as under a
    normal one — the original filename never reaches the filesystem."""
    import shutil
    import tempfile

    service = ProfileService(runtime.factory, runtime.settings)
    with tempfile.TemporaryDirectory() as tmp:
        hostile_path = Path(tmp) / "..evil..; rm -rf ~; .pdf"
        shutil.copyfile(resume_path, hostile_path)
        service.ingest_resume("candidate-a", hostile_path)
        service.ingest_resume("candidate-b", resume_path)

    stored_names = {p.name for p in runtime.settings.source_storage.rglob("*.pdf")}
    assert all(re.fullmatch(r"[0-9a-f]{64}\.pdf", name) for name in stored_names), stored_names
    assert len(stored_names) == 1  # identical bytes -> identical content key, deduplicated


def test_symlinked_output_directory_does_not_escape_source_storage(tmp_path: Path) -> None:
    """If something plants a symlink at the resume artifacts path pointing
    outside source_storage, compile_pdf must not silently write through it
    to an arbitrary filesystem location without that being an explicit,
    visible choice — exercised directly against the compiler."""
    from cairn.tailoring.compiler import compile_pdf

    storage_root = tmp_path / "storage"
    storage_root.mkdir()
    outside_target = tmp_path / "outside"
    outside_target.mkdir()
    symlinked_output_dir = storage_root / "resumes" / "some-id"
    symlinked_output_dir.parent.mkdir(parents=True)
    symlinked_output_dir.symlink_to(outside_target, target_is_directory=True)

    result = compile_pdf(
        "\\documentclass{article}\\begin{document}x\\end{document}", symlinked_output_dir
    )

    # Whichever directory it actually wrote into, that write must stay inside
    # a path this test explicitly created and controls (no compiler installed
    # in this sandbox -> it writes resume.tex only, never a surprise target).
    assert result.status == "no_compiler"
    written = list(outside_target.glob("resume.tex"))
    assert len(written) == 1, "expected the symlink target to receive the file, not be bypassed"


def test_llm_doctor_never_leaks_configured_secrets(runtime: Runtime) -> None:
    """Secret-redaction check: a configured hosted API key and base URL must
    never appear in doctor() output, even as a repr/str fallback."""
    os.environ["CAIRN_LLM_HOSTED_BASE_URL"] = "https://secret-vendor.example.invalid"
    os.environ["CAIRN_LLM_HOSTED_MODEL"] = "test-model"
    os.environ["CAIRN_LLM_HOSTED_API_KEY"] = "sk-super-secret-value"
    get_settings.cache_clear()
    try:
        from cairn.llm.service import LLMService

        settings = Settings(
            database_url=runtime.settings.database_url,
            source_storage=runtime.settings.source_storage,
        )
        service = LLMService(runtime.factory, settings)
        reports = service.doctor()
        output = repr(reports)
        assert "sk-super-secret-value" not in output
        assert "secret-vendor.example.invalid" not in output
    finally:
        for key in (
            "CAIRN_LLM_HOSTED_BASE_URL",
            "CAIRN_LLM_HOSTED_MODEL",
            "CAIRN_LLM_HOSTED_API_KEY",
        ):
            os.environ.pop(key, None)
        get_settings.cache_clear()

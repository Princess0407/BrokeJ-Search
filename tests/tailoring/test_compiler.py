"""Tests for PDF compilation (no-compiler path is the common case in CI)."""

from __future__ import annotations

from pathlib import Path

from brokej_search.tailoring.compiler import compile_pdf


def test_no_compiler_returns_no_compiler_status(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("shutil.which", lambda _: None)
    result = compile_pdf("\\documentclass{article}\\begin{document}Hi\\end{document}", tmp_path)
    assert result.status == "no_compiler"
    assert result.pdf_path is None
    # source is preserved even without compiler
    assert (tmp_path / "resume.tex").exists()


def test_no_compiler_preserves_tex_source(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("shutil.which", lambda _: None)
    source = "\\documentclass{article}\\begin{document}Test\\end{document}"
    compile_pdf(source, tmp_path)
    assert (tmp_path / "resume.tex").read_text() == source


def test_compiler_failure_returns_failed_status(tmp_path: Path, monkeypatch) -> None:
    """Simulate a compiler that exits non-zero."""
    import subprocess

    monkeypatch.setattr(
        "shutil.which", lambda cmd: "/usr/bin/pdflatex" if cmd == "pdflatex" else None
    )

    class FakeResult:
        returncode = 1
        stdout = "! LaTeX Error: File not found."
        stderr = ""

    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: FakeResult())
    result = compile_pdf("bad source", tmp_path)
    assert result.status == "failed"
    assert result.pdf_path is None
    assert (tmp_path / "resume.tex").exists()


def test_compiler_failure_log_not_empty(tmp_path: Path, monkeypatch) -> None:
    import subprocess

    monkeypatch.setattr(
        "shutil.which", lambda cmd: "/usr/bin/pdflatex" if cmd == "pdflatex" else None
    )

    class FakeResult:
        returncode = 1
        stdout = "Error: missing file"
        stderr = "stderr text"

    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: FakeResult())
    result = compile_pdf("bad source", tmp_path)
    assert result.log  # never silently empty on failure

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from .schemas import CompilationResult

_COMPILERS = ["latexmk", "pdflatex", "xelatex"]
_LATEXMK_ARGS = ["-pdf", "-interaction=nonstopmode", "-halt-on-error"]
_OTHER_ARGS = ["-interaction=nonstopmode", "-halt-on-error"]


def compile_pdf(tex_source: str, output_dir: Path) -> CompilationResult:
    """Compile .tex source to PDF. Returns no_compiler if no LaTeX compiler is available.

    On failure: preserves the .tex source, never returns a broken PDF silently.
    """
    compiler = next((c for c in _COMPILERS if shutil.which(c)), None)
    if compiler is None:
        # Write tex source for later use even without a compiler
        tex_path = output_dir / "resume.tex"
        tex_path.write_text(tex_source, encoding="utf-8")
        return CompilationResult(
            status="no_compiler",
            log="No LaTeX compiler found (tried latexmk, pdflatex, xelatex). "
            f"Install one and recompile {tex_path}.",
        )

    with tempfile.TemporaryDirectory() as tmpdir:
        tex_path = Path(tmpdir) / "resume.tex"
        tex_path.write_text(tex_source, encoding="utf-8")

        args = (
            [compiler, *_LATEXMK_ARGS, str(tex_path)]
            if compiler == "latexmk"
            else [compiler, *_OTHER_ARGS, str(tex_path)]
        )
        try:
            result = subprocess.run(
                args,
                capture_output=True,
                text=True,
                cwd=tmpdir,
                timeout=120,
            )
        except subprocess.TimeoutExpired:
            # Save tex for diagnosis
            saved = output_dir / "resume.tex"
            saved.write_text(tex_source, encoding="utf-8")
            return CompilationResult(
                status="failed",
                log=f"Compilation timed out after 120s. Source saved to {saved}.",
            )

        log = result.stdout + result.stderr
        pdf_tmp = Path(tmpdir) / "resume.pdf"
        if result.returncode == 0 and pdf_tmp.exists():
            output_dir.mkdir(parents=True, exist_ok=True)
            pdf_dest = output_dir / "resume.pdf"
            pdf_dest.write_bytes(pdf_tmp.read_bytes())
            # Also save the source
            (output_dir / "resume.tex").write_text(tex_source, encoding="utf-8")
            return CompilationResult(status="succeeded", log=log, pdf_path=str(pdf_dest))
        else:
            # Always preserve source on failure
            output_dir.mkdir(parents=True, exist_ok=True)
            saved = output_dir / "resume.tex"
            saved.write_text(tex_source, encoding="utf-8")
            return CompilationResult(
                status="failed",
                log=log or "Compilation failed with no output.",
            )

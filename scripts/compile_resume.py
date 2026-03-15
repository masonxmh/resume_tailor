"""
scripts/compile_resume.py

Compile a LaTeX .tex file to PDF.
Tries xelatex first, then pdflatex, then lualatex.
Runs the engine twice to resolve cross-references.
Cleans up auxiliary files on success.
"""

import shutil
import subprocess
from pathlib import Path

ENGINES = ["pdflatex", "xelatex", "lualatex"]
AUX_EXTENSIONS = [".out", ".toc", ".fls", ".fdb_latexmk"]


def available_engines() -> list[str]:
    """Return all LaTeX engines found on PATH, in preferred order."""
    return [e for e in ENGINES if shutil.which(e)]


def _try_engine(engine: str, tex_path: Path, output_dir: Path, runs: int) -> bool:
    """Run one engine. Returns True if the PDF was produced."""
    cmd = [
        engine,
        "-interaction=nonstopmode",
        f"-output-directory={output_dir}",
        str(tex_path),
    ]
    for attempt in range(1, runs + 1):
        print(f"   Pass {attempt}/{runs}...")
        subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            cwd=str(output_dir),
            timeout=300,
        )
    return (output_dir / tex_path.with_suffix(".pdf").name).exists()


def compile_resume(tex_path: Path, runs: int = 2) -> Path | None:
    """
    Compile a .tex file to PDF.
    Tries each available engine in order (xelatex → pdflatex → lualatex)
    and moves on to the next if one fails.

    Args:
        tex_path: Path to the .tex file.
        runs:     Number of compilation passes per engine (default 2).

    Returns:
        Path to the generated PDF on success, None if all engines fail.
    """
    engines = available_engines()
    if not engines:
        print(
            "[ERROR]  No LaTeX engine found. "
            "Install TeX Live or MiKTeX and ensure xelatex/pdflatex is on PATH."
        )
        return None

    tex_path = Path(tex_path).resolve()
    output_dir = tex_path.parent
    pdf_path = output_dir / tex_path.with_suffix(".pdf").name

    for engine in engines:
        print(f"   Trying engine: {engine}")
        success = _try_engine(engine, tex_path, output_dir, runs)
        if success:
            # Clean up auxiliary files
            for ext in AUX_EXTENSIONS:
                aux = output_dir / tex_path.with_suffix(ext).name
                if aux.exists():
                    aux.unlink()
            print(f"   [OK] Compiled with {engine}")
            return pdf_path

        # Show errors from this engine before trying the next
        log_path = output_dir / tex_path.with_suffix(".log").name
        if log_path.exists():
            log = log_path.read_text(encoding="utf-8", errors="ignore")
            error_lines = [line for line in log.splitlines() if line.startswith("!")]
            if error_lines:
                print(f"   {engine} errors: {'; '.join(error_lines[:3])}")
        print(f"   {engine} failed, trying next engine...")

    print("[ERROR]  All engines failed. Edit the .tex file and recompile manually.")
    print(f"   Manual: cd \"{output_dir}\" && xelatex -interaction=nonstopmode \"{tex_path.name}\"")
    return None


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Usage: python scripts/compile_resume.py <path/to/file.tex>")
        print("Example: python scripts/compile_resume.py output/Prodege_Data_Scientist_20260308/Prodege_Data_Scientist_20260308.tex")
        sys.exit(1)

    tex = Path(sys.argv[1]).resolve()
    if not tex.exists():
        print(f"[ERROR]  File not found: {tex}")
        print("    Run from the project root and provide the full relative path.")
        print("    Example: python scripts/compile_resume.py output/Company_Role_Date/Company_Role_Date.tex")
        sys.exit(1)

    result = compile_resume(tex)
    sys.exit(0 if result else 1)

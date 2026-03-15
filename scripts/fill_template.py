"""
scripts/fill_template.py

Fill the LaTeX resume template with tailored content.
Reads resume_template.tex (pre-initialized with static HEADER + EDUCATION
by scripts/init_template.py), replaces the remaining dynamic {{PLACEHOLDER}}
markers, and writes the final .tex file to the output directory.
"""

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).parent.parent
BASE_TEMPLATE_PATH = ROOT / "assets" / "base_template.tex"
TEMPLATE_PATH = ROOT / "assets" / "resume_template.tex"

_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}


def _parse_date(s: str) -> datetime:
    """Parse 'Mon YYYY' or 'Present' into a datetime for sorting (most recent = highest)."""
    if not s or s.strip().lower() == "present":
        return datetime(9999, 12, 1)
    parts = s.strip().split()
    if len(parts) == 2:
        month = _MONTHS.get(parts[0].lower()[:3], 1)
        try:
            return datetime(int(parts[1]), month, 1)
        except ValueError:
            pass
    return datetime(1900, 1, 1)


def _sort_by_date(entries: list, date_key: str) -> list:
    """Sort entries newest-first using the given date field."""
    return sorted(entries, key=lambda e: _parse_date(e.get(date_key, "")), reverse=True)


def escape_latex(text: str) -> str:
    """Escape LaTeX special characters in plain text. Backslash must be first."""
    result = []
    for ch in str(text):
        if ch == "\\":
            result.append(r"\textbackslash{}")
        elif ch == "&":
            result.append(r"\&")
        elif ch == "%":
            result.append(r"\%")
        elif ch == "$":
            result.append(r"\$")
        elif ch == "#":
            result.append(r"\#")
        elif ch == "_":
            result.append(r"\_")
        elif ch == "{":
            result.append(r"\{")
        elif ch == "}":
            result.append(r"\}")
        elif ch == "~":
            result.append(r"\textasciitilde{}")
        elif ch == "^":
            result.append(r"\textasciicircum{}")
        else:
            result.append(ch)
    return "".join(result)



def _process_plain(text: str) -> str:
    """Escape plain text and convert ^superscripts to LaTeX inline math.

    Handles both ASCII ^ (U+005E) and Unicode modifier ˆ (U+02C6) that
    LLMs sometimes emit instead of the ASCII caret.
    """
    sup_contents: list[str] = []

    def _save_sup(m: re.Match) -> str:
        sup_contents.append(m.group(1))
        return f"\x00SUP{len(sup_contents) - 1}\x00"

    text = re.sub(r"[\^ˆ](\w+)", _save_sup, text)
    text = escape_latex(text)
    for i, inner in enumerate(sup_contents):
        text = text.replace(f"\x00SUP{i}\x00", f"$^{{{inner}}}$")
    return text


def _math_escape(text: str) -> str:
    """Minimal escaping for content inside LaTeX math mode ($...$).

    Leaves ^, _, =, digits, letters untouched (valid math syntax).
    Only escapes characters that are illegal even in math mode.
    """
    result = []
    for ch in text:
        if ch == "%":
            result.append(r"\%")
        elif ch == "&":
            result.append(r"\&")
        elif ch == "#":
            result.append(r"\#")
        elif ch == "{":
            result.append(r"\{")
        elif ch == "}":
            result.append(r"\}")
        else:
            result.append(ch)
    return "".join(result)


def _process_bullet(text: str) -> str:
    """Convert a raw bullet string to valid LaTeX.

    Marker conventions (from the LLM prompt):
      **text**   → \\textbf{text}        (named technical terms)
      ^^text^^   → $\\mathbf{text}$      (metrics and math expressions)

    Both markers are extracted before plain-text processing so that
    escape_latex never corrupts their contents.
    """
    math_contents: list[str] = []
    bold_contents: list[str] = []

    def _save_math(m: re.Match) -> str:
        math_contents.append(m.group(1))
        return f"\x00MATH{len(math_contents) - 1}\x00"

    def _save_bold(m: re.Match) -> str:
        bold_contents.append(m.group(1))
        return f"\x00BOLD{len(bold_contents) - 1}\x00"

    # Extract ^^math^^ first (before ^superscript processing in _process_plain)
    text = re.sub(r"\^\^(.+?)\^\^", _save_math, text)
    text = re.sub(r"\*\*(.+?)\*\*", _save_bold, text)
    text = _process_plain(text)

    for i, inner in enumerate(math_contents):
        text = text.replace(f"\x00MATH{i}\x00", rf"$\mathbf{{{_math_escape(inner)}}}$")

    for i, inner in enumerate(bold_contents):
        text = text.replace(f"\x00BOLD{i}\x00", rf"\textbf{{{_process_plain(inner)}}}")

    return text


def build_skills_section(skills: dict) -> str:
    """Each category on its own line ending with \\, matching resume.tex style."""
    lines = []
    items = [(cat, vals) for cat, vals in skills.items() if vals]
    for i, (category, values) in enumerate(items):
        items_str = ", ".join(escape_latex(s) for s in values)
        ending = r"\\[-2.5pt]" if i < len(items) - 1 else ""
        lines.append(rf"\textbf{{{escape_latex(category)}}}: {items_str}{ending}")
    return "\n".join(lines)


def build_experience_section(work_experience: list) -> str:
    """Uses \resumeSubheading{Title}{Start -- End}{Company}{Location}."""
    blocks = []
    for entry in work_experience:
        title = escape_latex(entry.get("title", ""))
        company = escape_latex(entry.get("company", ""))
        location = escape_latex(entry.get("location", ""))
        start = escape_latex(entry.get("start_date", ""))
        end = escape_latex(entry.get("end_date", ""))
        bullets = entry.get("bullets", [])

        bullet_items = "\n".join(rf"\resumeItem{{{_process_bullet(b)}}}" for b in bullets)
        block = (
            rf"\resumeSubheading" + "\n"
            rf"{{{title}}}{{{start} -- {end}}}" + "\n"
            rf"{{{company}}}{{{location}}}" + "\n"
            r"\resumeItemListStart" + "\n"
            f"{bullet_items}\n"
            r"\resumeItemListEnd"
        )
        blocks.append(block)
    return "\n\n".join(blocks)


def build_projects_section(projects: list) -> str:
    r"""Uses \resumeProjectHeading{\textbf{Name} \textbar\ \emph{Tech}}{Date}."""
    blocks = []
    for proj in projects:
        name = escape_latex(proj.get("project_name", ""))
        tech = escape_latex(proj.get("tech_stack", ""))
        start = proj.get("start_date", "")
        end = proj.get("end_date", "")
        date = escape_latex(f"{start} -- {end}" if start else end)
        bullets = proj.get("bullets", [])

        if tech:
            heading_arg = rf"\textbf{{{name}}} \textbar\ \emph{{{tech}}}"
        else:
            heading_arg = rf"\textbf{{{name}}}"

        bullet_items = "\n".join(rf"\resumeItem{{{_process_bullet(b)}}}" for b in bullets)
        block = (
            rf"\resumeProjectHeading{{{heading_arg}}}{{{date}}}" + "\n"
            r"\resumeItemListStart" + "\n"
            f"{bullet_items}\n"
            r"\resumeItemListEnd"
        )
        blocks.append(block)
    return "\n\n".join(blocks)



def fill_template(profile: dict, tailored: dict, output_dir: Path) -> Path:
    """
    Fill the LaTeX template with tailored content.
    Returns the path to the generated .tex file.
    """
    if not TEMPLATE_PATH.exists():
        raise FileNotFoundError(
            f"Initialized template not found: {TEMPLATE_PATH}\n"
            "Run resume_tailor.py once (or: python -m scripts.init_template) to generate it."
        )

    template = TEMPLATE_PATH.read_text(encoding="utf-8")

    # HEADER, EDUCATION_SECTION, and SUMMARY are pre-baked by init_template.py.
    required = ["{{SKILLS_SECTION}}", "{{EXPERIENCE_SECTION}}", "{{PROJECTS_SECTION}}"]
    missing = [p for p in required if p not in template]
    if missing:
        raise ValueError(f"Template is missing placeholders: {', '.join(missing)}")

    skills = build_skills_section(tailored.get("skills", {}))
    experience = build_experience_section(
        _sort_by_date(tailored.get("work_experience", []), "end_date")
    )
    projects = build_projects_section(
        _sort_by_date(tailored.get("projects", []), "end_date")
    )

    content = template
    content = content.replace("{{SKILLS_SECTION}}", skills)
    content = content.replace("{{EXPERIENCE_SECTION}}", experience)
    content = content.replace("{{PROJECTS_SECTION}}", projects)

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    tex_path = output_dir / "resume.tex"
    tex_path.write_text(content, encoding="utf-8")
    return tex_path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Fill LaTeX resume template from a saved LLM JSON file.",
        epilog="Example: python -m scripts.fill_template -f output/Company_Role_20240101/LLM_Company_Role_20240101.json",
    )
    parser.add_argument("-f", "--file", required=True, help="Path to LLM_<name>.json file")
    parser.add_argument("--output-dir", help="Output directory (default: same directory as the JSON file)")
    parser.add_argument("--output-name", help="Output filename stem (default: JSON filename with LLM_ prefix stripped)")
    args = parser.parse_args()

    json_path = Path(args.file)
    if not json_path.exists():
        print(f"[ERROR]  File not found: {json_path}")
        sys.exit(1)

    with open(json_path, encoding="utf-8") as f:
        tailored = json.load(f)

    stem = json_path.stem  # e.g. "LLM_Company_Role_20240101"
    output_name = args.output_name or (stem[4:] if stem.startswith("LLM_") else stem)
    output_dir = Path(args.output_dir) if args.output_dir else json_path.parent

    try:
        tex_path = fill_template({}, tailored, output_dir, output_name)
        print(f"[OK]  Generated: {tex_path}")
    except Exception as e:
        print(f"[ERROR]  {e}")
        sys.exit(1)

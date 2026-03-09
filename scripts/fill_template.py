"""
scripts/fill_template.py

Fill the LaTeX resume template with tailored content.
Reads resume_template.tex (pre-initialized with static HEADER + EDUCATION
by scripts/init_template.py), replaces the remaining dynamic {{PLACEHOLDER}}
markers, and writes the final .tex file to the output directory.
"""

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


def build_header(profile: dict) -> str:
    name = escape_latex(profile.get("full_name", ""))
    address = escape_latex(profile.get("address", ""))
    phone = escape_latex(profile.get("phone", ""))
    email = profile.get("email", "")
    linkedin = profile.get("linkedin", "")
    github = profile.get("github", "")

    parts = []
    if address:
        parts.append(address)
    if phone:
        parts.append(phone)
    if email:
        parts.append(rf"\href{{mailto:{email}}}{{{escape_latex(email)}}}")
    if linkedin:
        display = linkedin.replace("https://", "").replace("http://", "")
        parts.append(rf"\href{{{linkedin}}}{{{escape_latex(display)}}}")
    if github:
        display = github.replace("https://", "").replace("http://", "")
        parts.append(rf"\href{{{github}}}{{{escape_latex(display)}}}")

    contact_line = " $|$ ".join(parts)
    return (
        rf"{{\Large \textbf{{{name}}}}} \\" + "\n"
        rf"{{\footnotesize {contact_line}}}"
    )


def build_skills_section(skills: dict) -> str:
    """Each category on its own line ending with \\, matching resume.tex style."""
    lines = []
    items = [(cat, vals) for cat, vals in skills.items() if vals]
    for i, (category, values) in enumerate(items):
        items_str = ", ".join(escape_latex(s) for s in values)
        ending = r"\\" if i < len(items) - 1 else ""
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

        bullet_items = "\n".join(rf"\item {escape_latex(b)}" for b in bullets)
        block = (
            rf"\resumeSubheading" + "\n"
            rf"{{{title}}}{{{start} -- {end}}}" + "\n"
            rf"{{{company}}}{{{location}}}" + "\n"
            r"\begin{itemize}" + "\n"
            f"{bullet_items}\n"
            r"\end{itemize}"
        )
        blocks.append(block)
    return "\n\n".join(blocks)


def build_projects_section(projects: list) -> str:
    r"""Uses \resumeProjectHeading{\textbf{Name} $|$ \emph{Tech}}{Date}."""
    blocks = []
    for proj in projects:
        name = escape_latex(proj.get("project_name", ""))
        tech = escape_latex(proj.get("tech_stack", ""))
        date = escape_latex(proj.get("date", ""))
        bullets = proj.get("bullets", [])

        if tech:
            heading_arg = rf"\textbf{{{name}}} $|$ \emph{{{tech}}}"
        else:
            heading_arg = rf"\textbf{{{name}}}"

        bullet_items = "\n".join(rf"\item {escape_latex(b)}" for b in bullets)
        block = (
            rf"\resumeProjectHeading{{{heading_arg}}}{{{date}}}" + "\n"
            r"\begin{itemize}" + "\n"
            f"{bullet_items}\n"
            r"\end{itemize}"
        )
        blocks.append(block)
    return "\n\n".join(blocks)


def build_education_section(education: list) -> str:
    r"""Uses \resumeSchoolHeading{\textbf{Degree, Field}, Institution}{Start -- End}\\
    Kept compact so each entry renders as a single line in the PDF."""
    lines = []
    for edu in education:
        degree = escape_latex(edu.get("degree", ""))
        field = escape_latex(edu.get("field", ""))
        institution = escape_latex(edu.get("institution", ""))
        start = escape_latex(edu.get("start_date", ""))
        end = escape_latex(edu.get("end_date", ""))

        dates = f"{start} -- {end}" if start and end else end or start
        left = rf"\textbf{{{degree}, {field}}}, {institution}"

        lines.append(rf"\resumeSchoolHeading{{{left}}}{{{dates}}}\\")
    return "\n".join(lines)


def fill_template(profile: dict, tailored: dict, output_dir: Path, output_name: str) -> Path:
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

    # HEADER and EDUCATION_SECTION are pre-baked by init_template.py; only dynamic blocks needed.
    required = [
        "{{SUMMARY}}", "{{SKILLS_SECTION}}",
        "{{EXPERIENCE_SECTION}}", "{{PROJECTS_SECTION}}",
    ]
    missing = [p for p in required if p not in template]
    if missing:
        raise ValueError(f"Template is missing placeholders: {', '.join(missing)}")

    summary = escape_latex(tailored.get("summary", ""))
    skills = build_skills_section(tailored.get("skills", {}))
    experience = build_experience_section(
        _sort_by_date(tailored.get("work_experience", []), "end_date")
    )
    projects = build_projects_section(
        _sort_by_date(tailored.get("projects", []), "date")
    )

    content = template
    content = content.replace("{{SUMMARY}}", summary)
    content = content.replace("{{SKILLS_SECTION}}", skills)
    content = content.replace("{{EXPERIENCE_SECTION}}", experience)
    content = content.replace("{{PROJECTS_SECTION}}", projects)

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    tex_path = output_dir / f"{output_name}.tex"
    tex_path.write_text(content, encoding="utf-8")
    return tex_path

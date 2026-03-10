"""
scripts/init_template.py

Generates assets/resume_template.tex from assets/base_template.tex by
pre-filling the static HEADER and EDUCATION blocks from personal_profile.json.

Pure Python — no LLM API calls. Reads data/personal_profile.json directly.

The resulting resume_template.tex retains only dynamic placeholders:
  {{SUMMARY}}, {{SKILLS_SECTION}}, {{EXPERIENCE_SECTION}}, {{PROJECTS_SECTION}}

Called automatically by resume_tailor.py when resume_template.tex is absent.
Run directly to regenerate after personal info or education changes:
  python -m scripts.init_template
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
BASE_TEMPLATE = ROOT / "assets" / "base_template.tex"
OUTPUT_TEMPLATE = ROOT / "assets" / "resume_template.tex"
PROFILE_PATH = ROOT / "data" / "personal_profile.json"


# ---------------------------------------------------------------------------
# LaTeX helpers (pure Python, no external dependencies)
# ---------------------------------------------------------------------------

def _escape(text: str) -> str:
    """Escape LaTeX special characters in plain text."""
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


def _build_header(profile: dict) -> str:
    """Render the name + contact line for the resume header."""
    name = _escape(profile.get("full_name", ""))
    address = _escape(profile.get("address", ""))
    phone = _escape(profile.get("phone", ""))
    email = profile.get("email", "")
    linkedin = profile.get("linkedin", "")
    github = profile.get("github", "")
    website = profile.get("website", "")

    parts = []
    if address:
        parts.append(address)
    if phone:
        parts.append(phone)
    if email:
        parts.append(rf"\href{{mailto:{email}}}{{{_escape(email)}}}")
    if linkedin:
        display = linkedin.replace("https://", "").replace("http://", "")
        parts.append(rf"\href{{{linkedin}}}{{{_escape(display)}}}")
    if github:
        display = github.replace("https://", "").replace("http://", "")
        parts.append(rf"\href{{{github}}}{{{_escape(display)}}}")
    if website:
        display = website.replace("https://", "").replace("http://", "")
        parts.append(rf"\href{{{website}}}{{{_escape(display)}}}")

    contact_line = " $|$ ".join(parts)
    return (
        rf"{{\Large \textbf{{{name}}}}} \\" + "\n"
        rf"{{\small {contact_line}}}"
    )


_DEGREE_ABBREV = {
    "master of science": "M.S.",
    "master of arts": "M.A.",
    "bachelor of science": "B.S.",
    "bachelor of arts": "B.A.",
    "doctor of philosophy": "Ph.D.",
    "master of business administration": "M.B.A.",
}


def _build_summary(profile: dict) -> str:
    """Render the professional summary from personal_profile.json."""
    return _escape(profile.get("summary", ""))


def _build_education(education: list) -> str:
    r"""Render education entries using \resumeSchoolHeading.

    Format:
      \resumeSchoolHeading
      {\textbf{Institution} $|$ \emph{Degree, Field} $|$ Location}{Start --- End}\\
    """
    lines = []
    for edu in education:
        institution = _escape(edu.get("institution", ""))
        degree_raw = edu.get("degree", "")
        degree = _DEGREE_ABBREV.get(degree_raw.lower(), _escape(degree_raw))
        field = _escape(edu.get("field", ""))
        location = _escape(edu.get("location", ""))
        start = _escape(edu.get("start_date", ""))
        end = _escape(edu.get("end_date", ""))
        gpa = edu.get("gpa", "")
        coursework = edu.get("coursework", [])

        dates = f"{start} --- {end}" if start and end else end or start
        left = rf"\textbf{{{institution}}} $|$ \emph{{{degree}, {field}}}"
        if location:
            left += rf" $|$ {location}"

        lines.append(rf"\resumeSchoolHeading")
        lines.append(rf"{{{left}}}{{{dates}}}\\")

        if gpa:
            lines.append(rf"\textit{{GPA: {_escape(gpa)}}}\\")
        if coursework:
            courses_str = ", ".join(_escape(c) for c in coursework)
            lines.append(rf"\textit{{Relevant Coursework: {courses_str}}}\\")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def generate_template() -> Path:
    """
    Read personal_profile.json, fill HEADER + SUMMARY + EDUCATION into base_template.tex,
    and write assets/resume_template.tex.

    The output file still contains:
      {{SKILLS_SECTION}}, {{EXPERIENCE_SECTION}}, {{PROJECTS_SECTION}}
    which are filled per-job-application by fill_template.py.

    Returns the path to the written file.
    """
    if not BASE_TEMPLATE.exists():
        raise FileNotFoundError(f"Base template not found: {BASE_TEMPLATE}")
    if not PROFILE_PATH.exists():
        raise FileNotFoundError(
            f"Profile not found: {PROFILE_PATH}. Run resume_extractor.py first."
        )

    with open(PROFILE_PATH, "r", encoding="utf-8") as f:
        profile = json.load(f)

    template = BASE_TEMPLATE.read_text(encoding="utf-8")
    template = template.replace("{{HEADER}}", _build_header(profile))
    template = template.replace("{{SUMMARY}}", _build_summary(profile))
    template = template.replace("{{EDUCATION_SECTION}}", _build_education(profile.get("education", [])))

    OUTPUT_TEMPLATE.write_text(template, encoding="utf-8")
    return OUTPUT_TEMPLATE


if __name__ == "__main__":
    try:
        path = generate_template()
        print(f"✅  Generated: {path}")
    except Exception as e:
        print(f"❌  {e}")
        sys.exit(1)

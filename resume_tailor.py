"""
resume_tailor.py

Part 2: Analyze a job description and generate a tailored LaTeX resume.

Usage:
    python resume_tailor.py              # paste JD interactively
    python resume_tailor.py -f jd.txt   # read JD from file
    python resume_tailor.py --no-compile # skip PDF compilation
"""

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

import anthropic

from settings import get_api_key, get_model, load_prompt
from scripts.fill_template import fill_template
from scripts.compile_resume import compile_resume
from scripts.init_template import generate_template, OUTPUT_TEMPLATE
from scripts.bank_filter import filter_bank
from scripts.validation import run_validation

ROOT = Path(__file__).parent
DATA_DIR = ROOT / "data"
OUTPUT_DIR = ROOT / "output"


# ---------------------------------------------------------------------------
# Data loading
# ---------------------------------------------------------------------------

def load_data() -> tuple[dict, dict]:
    profile_path = DATA_DIR / "profile.json"
    bank_path = DATA_DIR / "experience_bank.json"

    if not profile_path.exists() or not bank_path.exists():
        print("[ERROR]  Data files not found. Run resume_extractor.py first.")
        sys.exit(1)

    with open(profile_path, "r", encoding="utf-8") as f:
        profile = json.load(f)
    with open(bank_path, "r", encoding="utf-8") as f:
        bank = json.load(f)

    return profile, bank


# ---------------------------------------------------------------------------
# JD input
# ---------------------------------------------------------------------------

def read_jd(args) -> str:
    if args.file:
        path = Path(args.file)
        if not path.exists():
            print(f"[ERROR]  File not found: {args.file}")
            sys.exit(1)
        return path.read_text(encoding="utf-8").strip()

    print("Paste the job description below.")
    print("Press Ctrl+Z then Enter (Windows) or Ctrl+D (Mac/Linux) when done:\n")
    lines = []
    try:
        for line in sys.stdin:
            lines.append(line)
    except EOFError:
        pass
    return "".join(lines).strip()


# ---------------------------------------------------------------------------
# LLM helpers
# ---------------------------------------------------------------------------

def _split_prompt(template: str) -> tuple[str, str]:
    """Split a prompt file into (system, user) by the --- separator."""
    system, _, body = template.partition("\n---\n")
    system = system.replace("SYSTEM:", "").strip()
    return system, body.strip()


def _call_llm(system: str, user: str, max_tokens: int = 2048, label: str = "",
              cached_prefix: str | None = None) -> str:
    """Call the Claude API.

    If `cached_prefix` is provided it is sent as the first user content block
    with cache_control=ephemeral so Anthropic caches it between calls.
    The system prompt is always cached.
    """
    client = anthropic.Anthropic(api_key=get_api_key())

    system_block = [{"type": "text", "text": system,
                     "cache_control": {"type": "ephemeral"}}]

    if cached_prefix:
        user_content = [
            {"type": "text", "text": cached_prefix,
             "cache_control": {"type": "ephemeral"}},
            {"type": "text", "text": user},
        ]
    else:
        user_content = user

    response = client.messages.create(
        model=get_model(),
        max_tokens=max_tokens,
        system=system_block,
        messages=[{"role": "user", "content": user_content}],
    )
    usage = response.usage
    tag = f"[{label}] " if label else ""
    cache_read = getattr(usage, "cache_read_input_tokens", 0) or 0
    cache_create = getattr(usage, "cache_creation_input_tokens", 0) or 0
    print(f"   {tag}Tokens — input: {usage.input_tokens:,}  output: {usage.output_tokens:,}  total: {usage.input_tokens + usage.output_tokens:,}")
    if cache_read or cache_create:
        print(f"   {tag}Cache  — created: {cache_create:,}  read: {cache_read:,}")
    return response.content[0].text


def _repair_json_strings(text: str) -> str:
    """Fix two common LLM JSON malformations inside string values:

    1. Literal newlines → replaced with a space.
    2. Unescaped double-quotes → escaped as \\".

    Uses a look-ahead on closing quotes: if the character after a `"`
    (skipping whitespace) is not a JSON structural character (`,`, `}`,
    `]`, `:`, end-of-input), the quote is treated as content, not a
    string delimiter, and gets escaped.
    """
    result: list[str] = []
    in_string = False
    escape_next = False
    i = 0
    while i < len(text):
        ch = text[i]
        if escape_next:
            result.append(ch)
            escape_next = False
        elif ch == "\\" and in_string:
            result.append(ch)
            escape_next = True
        elif ch == '"':
            if in_string:
                # Look ahead for the next non-whitespace character
                j = i + 1
                while j < len(text) and text[j] in " \t\r\n":
                    j += 1
                next_ch = text[j] if j < len(text) else ""
                if next_ch in ",}]:\n\r" or next_ch == "":
                    # Legitimate closing quote
                    result.append(ch)
                    in_string = False
                else:
                    # Unescaped quote mid-string — escape it
                    result.append('\\"')
            else:
                result.append(ch)
                in_string = True
        elif ch == "\n" and in_string:
            result.append(" ")  # collapse wrapped line into space
        else:
            result.append(ch)
        i += 1
    return "".join(result)


def _extract_first_json_object(text: str) -> str | None:
    """Walk the string and return the first complete {...} block, respecting
    string literals so braces inside quoted values are not counted."""
    start = text.find("{")
    if start == -1:
        return None
    depth = 0
    in_string = False
    escape = False
    for i, ch in enumerate(text[start:], start):
        if escape:
            escape = False
            continue
        if ch == "\\" and in_string:
            escape = True
            continue
        if ch == '"':
            in_string = not in_string
            continue
        if in_string:
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
    return None


def _parse_json(raw: str) -> dict:
    """Parse JSON from LLM response, stripping code fences and extra prose."""
    text = raw.strip()
    text = re.sub(r"^```[a-z]*\n?", "", text)
    text = re.sub(r"\n?```$", "", text)

    # Extract the first complete {...} block before repairing, so trailing
    # prose (which may contain braces) doesn't confuse the extractor.
    extracted = _extract_first_json_object(text)
    if extracted:
        text = extracted

    # Fix literal newlines and unescaped quotes the LLM may have inserted
    text = _repair_json_strings(text)
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        print(f"[ERROR]  JSON parse error: {e}")
        print(f"   Response length: {len(text):,} chars")
        print(f"   Last 200 chars: ...{text[-200:]}")
        sys.exit(1)


# ---------------------------------------------------------------------------
# Phase 1+2: Extract and analyze the job description
# ---------------------------------------------------------------------------

def phase1_extract_jd(jd_text: str) -> dict:
    print("Phase 1-2: Extracting and analyzing job description...")

    system, body = _split_prompt(load_prompt("jd_analyze"))
    prompt = body.replace("{{JD_TEXT}}", jd_text)

    raw = _call_llm(system, prompt, max_tokens=2000, label="Phase 1-2")
    return _parse_json(raw)


# ---------------------------------------------------------------------------
# Phase 3+4: Tailor experiences and assemble skills section
# ---------------------------------------------------------------------------

def _slim_bank(bank: dict) -> dict:
    """Return a minimal bank for LLM injection.

    Work entries keep: id, title, bullets, adaptable.
      Omitted: company, location, start_date, end_date, tags — restored locally via id.
    Project entries keep: id, project_name, tags, bullets, adaptable.
      Omitted: start_date, end_date — restored locally via id.
    adaptable=true means the LLM may rewrite bullets; adaptable=false means keep verbatim.
    """
    work = [
        {
            "id": e.get("id", ""),
            "title": e.get("title", ""),
            "bullets": e.get("bullets", []),
            "adaptable": e.get("adaptable", True),
        }
        for e in bank.get("work_experience", [])
    ]
    projects = [
        {
            "id": p.get("id", ""),
            "project_name": p.get("project_name", ""),
            "tags": p.get("tags", []),
            "bullets": p.get("bullets", []),
            "adaptable": p.get("adaptable", True),
        }
        for p in bank.get("projects", [])
    ]
    return {"work_experience": work, "projects": projects}


def _merge_bank_metadata(tailored: dict, bank: dict) -> dict:
    """Restore metadata fields (title, company, location, dates, etc.) from
    the local bank using id as the key, since the LLM only returns id + bullets.
    """
    work_index = {e.get("id", ""): e for e in bank.get("work_experience", [])}
    proj_index = {p.get("id", ""): p for p in bank.get("projects", [])}
    # Fallback: name-based lookup for projects in case id doesn't match
    proj_by_name = {p.get("project_name", "").lower(): p for p in bank.get("projects", [])}

    for entry in tailored.get("work_experience", []):
        eid = entry.get("id", "")
        src = work_index.get(eid, {})
        if not src:
            print(f"   [WARNING]  Work entry id '{eid}' not found in bank -- metadata will be empty.")
        entry["title"] = src.get("title", "")
        entry["company"] = src.get("company", "")
        entry["location"] = src.get("location", "")
        entry["start_date"] = src.get("start_date", "")
        entry["end_date"] = src.get("end_date", "")
        # Enforce adaptable=false: restore original bullets regardless of what LLM returned
        if not src.get("adaptable", True):
            entry["bullets"] = src.get("bullets", [])

    for proj in tailored.get("projects", []):
        pid = proj.get("id", "")
        src = proj_index.get(pid, {})
        # Fallback to name-based lookup if id lookup failed
        if not src:
            src = proj_by_name.get(proj.get("project_name", "").lower(), {})
            if src:
                print(f"   [WARNING]  Project id '{pid}' not in bank -- matched by name instead.")
            else:
                print(f"   [WARNING]  Project id '{pid}' not found in bank -- date will be empty.")
        proj["project_name"] = src.get("project_name", proj.get("project_name", ""))
        proj["start_date"] = src.get("start_date", "")
        proj["end_date"] = src.get("end_date", "")
        # Enforce adaptable=false: restore original bullets regardless of what LLM returned
        if not src.get("adaptable", True):
            proj["bullets"] = src.get("bullets", [])

    return tailored


def phase3_tailor(jd_analysis: dict, profile: dict, bank: dict) -> dict:
    print("Phase 3-4: Matching and rewriting experiences...")

    system, body = _split_prompt(load_prompt("rewrite_resume"))

    # Fill all placeholders — inject slim bank (id + label + bullets only)
    filled = (
        body
        .replace("{{EXPERIENCE_BANK}}", json.dumps(_slim_bank(bank), separators=(',', ':')))
        .replace("{{CANDIDATE_SKILLS}}", json.dumps(profile.get("skills bank", {}), separators=(',', ':')))
        .replace("{{JD_ANALYSIS}}", json.dumps(jd_analysis, separators=(',', ':')))
    )

    # Split at the marker: everything before ---JD--- is static (cached),
    # everything after is the dynamic JD analysis request.
    _SPLIT = "---JD---"
    if _SPLIT in filled:
        cached_part, dynamic_part = filled.split(_SPLIT, 1)
        raw = _call_llm(system, dynamic_part.strip(), max_tokens=8192,
                        label="Phase 3-4", cached_prefix=cached_part.strip())
    else:
        raw = _call_llm(system, filled, max_tokens=8192, label="Phase 3-4")

    return _parse_json(raw)


# ---------------------------------------------------------------------------
# Skills validation gate
# ---------------------------------------------------------------------------

def _flatten_skills_bank(profile: dict) -> set:
    """Return a lowercase set of all skills in the candidate's skills bank."""
    flat = set()
    for items in profile.get("skills bank", {}).values():
        for item in items:
            flat.add(item.lower())
    return flat


def validate_skills(tailored: dict, profile: dict) -> dict:
    """Check LLM-returned skills against the candidate's skills bank.

    Any skill not found in the bank is flagged. The user can accept or reject
    each one interactively before the resume is written.
    """
    known = _flatten_skills_bank(profile)

    # Collect unknown skills with their category
    unknown: list[tuple[str, str]] = []
    for cat, items in tailored.get("skills", {}).items():
        for skill in items:
            if skill.lower() not in known:
                unknown.append((cat, skill))

    if not unknown:
        return tailored

    print("\n[WARNING]   The following skills were suggested but are NOT in your database:")
    for i, (cat, skill) in enumerate(unknown, 1):
        print(f"   {i}. [{cat}] {skill}")

    print("\nKeep which ones? (a=all  n=none  or space-separated numbers e.g. 1 3): ", end="")
    choice = input().strip().lower()

    if choice == "a":
        keep_idx = set(range(len(unknown)))
    elif choice == "n":
        keep_idx = set()
    else:
        keep_idx = set()
        for part in choice.split():
            try:
                keep_idx.add(int(part) - 1)
            except ValueError:
                pass

    # Remove rejected skills
    rejected = {skill.lower() for i, (_, skill) in enumerate(unknown) if i not in keep_idx}
    for cat in tailored.get("skills", {}):
        tailored["skills"][cat] = [s for s in tailored["skills"][cat] if s.lower() not in rejected]

    # Drop empty categories
    tailored["skills"] = {k: v for k, v in tailored["skills"].items() if v}
    return tailored





def _fix_tech_stacks(tailored: dict, bank: dict) -> dict:
    """Ensure every project has at least 4 tech_stack items.

    If the LLM returned fewer than 4, pull additional candidates from the
    project's ``tags`` list in the experience bank (excluding Python/Pandas).
    """
    bank_by_name = {
        p.get("project_name", "").lower(): p
        for p in bank.get("projects", [])
    }
    EXCLUDED = {"python", "pandas"}

    for proj in tailored.get("projects", []):
        tech_str = proj.get("tech_stack", "")
        techs = [t.strip() for t in tech_str.split(",") if t.strip()]

        if len(techs) >= 4:
            continue

        proj_name = proj.get("project_name", "")
        bank_proj = bank_by_name.get(proj_name.lower(), {})
        tags = bank_proj.get("tags", [])

        existing_lower = {t.lower() for t in techs} | EXCLUDED
        candidates = [t for t in tags if t.lower() not in existing_lower]

        while len(techs) < 4 and candidates:
            techs.append(candidates.pop(0))

        if len(techs) < 4:
            print(
                f"   [WARNING]  '{proj_name}' has only {len(techs)} tech(s) after bank lookup. "
                f"Add more tags to experience_bank.json for this project."
            )

        proj["tech_stack"] = ", ".join(techs)

    return tailored


def _ensure_bullet_periods(tailored: dict) -> dict:
    """Ensure every bullet ends with a period."""
    for entry in tailored.get("work_experience", []):
        entry["bullets"] = [
            b.rstrip() if b.rstrip().endswith(".") else b.rstrip() + "."
            for b in entry.get("bullets", [])
        ]
    for proj in tailored.get("projects", []):
        proj["bullets"] = [
            b.rstrip() if b.rstrip().endswith(".") else b.rstrip() + "."
            for b in proj.get("bullets", [])
        ]
    return tailored


# Terms that must NEVER appear inside ** markers (process/chemical/env engineering domain)
_FORBIDDEN_BOLD_TERMS = [
    # Companies / proper names
    r"Korf Hydraulics",
    # Process engineering methods & concepts
    r"mass and energy balance",
    r"mass balance",
    r"energy balance",
    r"Aspen HYSYS",
    r"HYSYS",
    r"Gas-to-Liquids",
    r"GTL",
    r"LP turbines?",
    r"fluid flow",
    r"operational reliability",
    r"environmental compliance",
    r"Ion Chromatography",
    r"quality control",
    r"steam network",
    r"steam trap",
    r"pyrolysis",
    r"fermentation",
    r"gasification",
    r"methane",
    r"pump selection",
    r"EPA methods?",
    r"two-stage",
    r"Fischer-Tropsch",
    r"syngas",
    r"natural gas",
    r"compressor",
    r"heat exchanger",
    r"distillation",
    r"absorption",
    r"adsorption",
    r"reactor",
    r"catalyst",
    r"thermodynamic",
    r"pressure drop",
    r"flow rate",
    r"CAPEX",
    r"OPEX",
    r"DCF",
    r"Discounted Cash Flow",
    r"payback period",
    r"TCO",
    r"EIA",
    r"cost savings?",
    r"revenue",
]

_FORBIDDEN_BOLD_PATTERN = re.compile(
    r"\*\*(" + "|".join(_FORBIDDEN_BOLD_TERMS) + r")\*\*",
    flags=re.IGNORECASE,
)


def _strip_forbidden_bold(tailored: dict) -> dict:
    """Remove ** markers from any forbidden chemical/process/financial terms."""
    stripped_count = 0

    def _clean(bullet: str) -> str:
        nonlocal stripped_count
        new = _FORBIDDEN_BOLD_PATTERN.sub(lambda m: m.group(1), bullet)
        if new != bullet:
            stripped_count += 1
        return new

    for entry in tailored.get("work_experience", []) + tailored.get("projects", []):
        entry["bullets"] = [_clean(b) for b in entry.get("bullets", [])]

    if stripped_count:
        print(f"   Stripped forbidden bold from {stripped_count} bullet(s).")
    return tailored




# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# JD analysis display
# ---------------------------------------------------------------------------

def _print_jd_analysis(jd: dict) -> None:
    """Print a structured summary of the JD analysis to the terminal."""
    company  = jd.get("company_name", "-")
    role     = jd.get("job_title", "-")
    level    = jd.get("ideal_candidate", {}).get("years_experience", "-")
    keywords = ", ".join(jd.get("ats_keywords", []))
    must     = jd.get("must_have", [])
    nice     = jd.get("nice_to_have", [])
    ideal_c  = jd.get("ideal_candidate", {})
    ideal_str = "  ".join(filter(None, [
        ideal_c.get("technical_background", ""),
        ideal_c.get("domain_expertise", ""),
    ]))

    sep = "-" * 60
    print(f"\n{sep}")
    print(f"  JD Analysis -- {company}, {role}")
    print(sep)
    w = 20
    print(f"  {'Company':<{w}}{company}")
    print(f"  {'Role':<{w}}{role}")
    print(f"  {'Level':<{w}}{level}")
    print(f"  {'ATS Keywords':<{w}}{keywords}")
    print()
    print(f"  Hard requirements:")
    for item in must:
        print(f"    - {item}")
    print(f"  Preferred:")
    for item in nice:
        print(f"    - {item}")
    if ideal_str:
        print(f"\n  Ideal candidate:  {ideal_str}")
    print(sep + "\n")


# ---------------------------------------------------------------------------
# Tailored summary display + MD export
# ---------------------------------------------------------------------------

def _print_tailored_summary(tailored: dict, bank: dict) -> None:
    """Print a summary of what was selected and changed."""
    # Build full bank index for comparison
    all_work = {e.get("id"): e for e in bank.get("work_experience", [])}
    all_proj = {p.get("id"): p for p in bank.get("projects", [])}

    selected_work = tailored.get("work_experience", [])
    selected_proj = tailored.get("projects", [])

    sep = "-" * 60
    print(f"\n{sep}")
    print("  What was tailored")
    print(sep)

    # Skills
    skills = tailored.get("skills", {})
    print("  Skills:")
    for cat, items in skills.items():
        print(f"    [{cat}]  {', '.join(items)}")

    # Experience
    print("\n  Experience selected:")
    for entry in selected_work:
        eid = entry.get("id", "")
        src = all_work.get(eid, {})
        title = src.get("title", entry.get("title", eid))
        company = src.get("company", "")
        n = len(entry.get("bullets", []))
        print(f"    + {title} @ {company}  ({n} bullets)")
    skipped_work = [e for eid, e in all_work.items()
                    if eid not in {x.get("id") for x in selected_work}]
    for e in skipped_work:
        print(f"    x {e.get('title')} @ {e.get('company')}  (not selected)")

    # Projects
    print("\n  Projects selected:")
    for proj in selected_proj:
        pid = proj.get("id", "")
        src = all_proj.get(pid, {})
        name = src.get("project_name", proj.get("project_name", pid))
        n = len(proj.get("bullets", []))
        print(f"    + {name}  ({n} bullets)")
    skipped_proj = [p for pid, p in all_proj.items()
                    if pid not in {x.get("id") for x in selected_proj}]
    for p in skipped_proj:
        print(f"    x {p.get('project_name')}  (not selected)")

    print(sep + "\n")


def _save_analysis_md(jd: dict, tailored: dict, bank: dict,
                      output_dir: Path) -> Path:
    """Write jd_analysis.md into output_dir."""
    output_dir.mkdir(parents=True, exist_ok=True)

    company  = jd.get("company_name", "-")
    role     = jd.get("job_title", "-")
    level    = jd.get("ideal_candidate", {}).get("years_experience", "-")
    keywords = ", ".join(jd.get("ats_keywords", []))
    must     = jd.get("must_have", [])
    nice     = jd.get("nice_to_have", [])
    ideal_c  = jd.get("ideal_candidate", {})
    ideal_str = "  ".join(filter(None, [
        ideal_c.get("technical_background", ""),
        ideal_c.get("domain_expertise", ""),
    ]))

    all_work = {e.get("id"): e for e in bank.get("work_experience", [])}
    all_proj = {p.get("id"): p for p in bank.get("projects", [])}
    selected_work = tailored.get("work_experience", [])
    selected_proj = tailored.get("projects", [])

    lines = []
    lines.append(f"# JD Analysis — {company}, {role}\n")

    lines.append("## Overview\n")
    lines.append(f"| Field | Details |")
    lines.append(f"|---|---|")
    lines.append(f"| Company | {company} |")
    lines.append(f"| Role | {role} |")
    lines.append(f"| Level | {level} |")
    lines.append(f"| ATS Keywords | {keywords} |")
    lines.append("")

    lines.append("## Requirements\n")
    lines.append("**Hard requirements:**")
    for item in must:
        lines.append(f"- {item}")
    lines.append("")
    lines.append("**Preferred:**")
    for item in nice:
        lines.append(f"- {item}")
    lines.append("")

    if ideal_str:
        lines.append("## Ideal Candidate\n")
        lines.append(ideal_str)
        lines.append("")

    lines.append("## What Was Tailored\n")

    lines.append("### Skills\n")
    for cat, items in tailored.get("skills", {}).items():
        lines.append(f"**{cat}:** {', '.join(items)}")
    lines.append("")

    lines.append("### Experience Selected\n")
    for entry in selected_work:
        eid = entry.get("id", "")
        src = all_work.get(eid, {})
        title = src.get("title", entry.get("title", eid))
        co = src.get("company", "")
        n = len(entry.get("bullets", []))
        lines.append(f"- **{title}** @ {co} ({n} bullets)")
    skipped_work = [e for eid, e in all_work.items()
                    if eid not in {x.get("id") for x in selected_work}]
    for e in skipped_work:
        lines.append(f"- ~~{e.get('title')} @ {e.get('company')}~~ (not selected)")
    lines.append("")

    lines.append("### Projects Selected\n")
    for proj in selected_proj:
        pid = proj.get("id", "")
        src = all_proj.get(pid, {})
        name = src.get("project_name", proj.get("project_name", pid))
        n = len(proj.get("bullets", []))
        lines.append(f"- **{name}** ({n} bullets)")
    skipped_proj = [p for pid, p in all_proj.items()
                    if pid not in {x.get("id") for x in selected_proj}]
    for p in skipped_proj:
        lines.append(f"- ~~{p.get('project_name')}~~ (not selected)")
    lines.append("")

    md_path = output_dir / "jd_analysis.md"
    md_path.write_text("\n".join(lines), encoding="utf-8")
    return md_path


# ---------------------------------------------------------------------------
# Output naming
# ---------------------------------------------------------------------------

def make_output_name(jd_analysis: dict) -> str:
    company = jd_analysis.get("company_name", "Company")
    title = jd_analysis.get("job_title", "Role")
    date_str = datetime.now().strftime("%Y%m%d")

    def clean(s: str) -> str:
        s = re.sub(r"[^\w\s-]", "", s)
        s = re.sub(r"\s+", "_", s.strip())
        return s[:40]

    return f"{clean(company)}_{clean(title)}_{date_str}"


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Tailor a resume to a job description using Claude AI."
    )
    parser.add_argument("-f", "--file", help="Path to a .txt file containing the job description")
    parser.add_argument(
        "--no-compile", action="store_true", help="Skip PDF compilation (keep .tex only)"
    )
    args = parser.parse_args()

    print("=== JD Resume Tailor ===\n")

    # Always regenerate template to reflect latest profile data (HEADER + EDUCATION)
    print("Refreshing resume_template.tex from profile data...")
    generate_template()
    print(f"   Updated: {OUTPUT_TEMPLATE}\n")

    # Load stored resume data
    profile, bank = load_data()

    # Get the job description
    jd_text = read_jd(args)
    if not jd_text:
        print("[ERROR]  No job description provided.")
        sys.exit(1)

    # Phase 1+2: Extract and analyze the JD
    jd_analysis = phase1_extract_jd(jd_text)
    _print_jd_analysis(jd_analysis)

    # Pre-filter work (recency) and projects (semantic similarity) before LLM
    bank = filter_bank(bank, jd_analysis)

    # Phase 3+4: Select and rewrite experiences; assemble skills
    llm_raw = phase3_tailor(jd_analysis, profile, bank)
    tailored = _merge_bank_metadata(llm_raw, bank)

    # Validate skills against database before writing
    tailored = validate_skills(tailored, profile)

    # Ensure every project has exactly 4 tech stack items
    tailored = _fix_tech_stacks(tailored, bank)

    # Strip forbidden bold markers (process/chemical engineering terms)
    tailored = _strip_forbidden_bold(tailored)

    # Ensure every bullet ends with a period
    tailored = _ensure_bullet_periods(tailored)

    # Print tailored summary
    _print_tailored_summary(tailored, bank)

    # Phase 5: Fill template and write .tex
    print("Phase 5: Generating LaTeX resume...")
    output_name = make_output_name(jd_analysis)
    output_dir = OUTPUT_DIR / output_name

    tex_path = fill_template(profile, tailored, output_dir)
    print(f"   Saved: {tex_path}\n")

    # Save raw LLM response JSON alongside the .tex file (output_dir created by fill_template)
    llm_json_path = output_dir / "llm_raw.json"
    llm_json_path.write_text(json.dumps(llm_raw, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"   Saved: {llm_json_path}\n")

    # Save JD analysis markdown
    md_path = _save_analysis_md(jd_analysis, tailored, bank, output_dir)
    print(f"   Saved: {md_path}\n")

    # Compile to PDF
    if not args.no_compile:
        print("Compiling PDF...")
        pdf_path = compile_resume(tex_path)
        if pdf_path:
            print(f"   Saved: {pdf_path}\n")
        else:
            print("[WARNING]   PDF compilation failed. Edit the .tex file and recompile manually.")
            print(f"      See reference/latex-tips.md for troubleshooting.\n")

        # Validate bullet ratios and page overflow; regenerates PDF if changes are made
        print("Running validation...")
        tailored = run_validation(
            output_dir  = output_dir,
            tailored    = tailored,
            profile     = profile,
            bank        = bank,
            jd_analysis = jd_analysis,
            max_loops   = 1,
        )
        # Persist the (possibly updated) tailored dict
        llm_json_path.write_text(
            json.dumps(tailored, indent=2, ensure_ascii=False), encoding="utf-8"
        )

    print("[DONE]")


if __name__ == "__main__":
    main()

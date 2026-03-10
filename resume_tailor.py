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

ROOT = Path(__file__).parent
DATA_DIR = ROOT / "data"
OUTPUT_DIR = ROOT / "output"


# ---------------------------------------------------------------------------
# Data loading
# ---------------------------------------------------------------------------

def load_data() -> tuple[dict, dict]:
    profile_path = DATA_DIR / "personal_profile.json"
    bank_path = DATA_DIR / "experience_bank.json"

    if not profile_path.exists() or not bank_path.exists():
        print("❌  Data files not found. Run resume_extractor.py first.")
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
            print(f"❌  File not found: {args.file}")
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


def _parse_json(raw: str) -> dict:
    """Parse JSON from LLM response, stripping code fences if present."""
    text = raw.strip()
    text = re.sub(r"^```[a-z]*\n?", "", text)
    text = re.sub(r"\n?```$", "", text)
    # Fix literal newlines and unescaped quotes the LLM may have inserted
    text = _repair_json_strings(text)
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        print(f"❌  JSON parse error: {e}")
        print(f"   Response length: {len(text):,} chars — likely truncated (increase max_tokens)")
        print(f"   Last 200 chars: ...{text[-200:]}")
        sys.exit(1)


# ---------------------------------------------------------------------------
# Phase 1+2: Extract and analyze the job description
# ---------------------------------------------------------------------------

def phase1_extract_jd(jd_text: str) -> dict:
    print("📋  Phase 1-2: Extracting and analyzing job description...")

    system, body = _split_prompt(load_prompt("jd_analyze"))
    prompt = body.replace("{{JD_TEXT}}", jd_text)

    raw = _call_llm(system, prompt, max_tokens=2000, label="Phase 1-2")
    return _parse_json(raw)


# ---------------------------------------------------------------------------
# Phase 3+4: Tailor experiences and assemble skills section
# ---------------------------------------------------------------------------

def phase3_tailor(jd_analysis: dict, profile: dict, bank: dict) -> dict:
    print("✍️   Phase 3-4: Matching and rewriting experiences...")

    system, body = _split_prompt(load_prompt("rewrite_resume"))
    ats = load_prompt("ats-guidelines")

    # Fill all placeholders
    filled = (
        body
        .replace("{{EXPERIENCE_BANK}}", json.dumps(bank, indent=2))
        .replace("{{CANDIDATE_SKILLS}}", json.dumps(profile.get("skills bank", {}), indent=2))
        .replace("{{ATS_GUIDELINES}}", ats)
        .replace("{{JD_ANALYSIS}}", json.dumps(jd_analysis, indent=2))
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

    print("\n⚠️   The following skills were suggested but are NOT in your database:")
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




def _apply_latex_superscripts(text: str) -> str:
    """Convert plain-text superscript notation to LaTeX inline math.

    Examples: R^2 -> R$^{2}$   CO^2 -> CO$^{2}$   10^6 -> 10$^{6}$
    """
    return re.sub(r"\^(\w+)", r"$^{\1}$", text)


def _apply_latex_math_all(tailored: dict) -> dict:
    """Apply LaTeX superscript conversion to all bullet text."""
    for entry in tailored.get("work_experience", []) + tailored.get("projects", []):
        entry["bullets"] = [_apply_latex_superscripts(b) for b in entry.get("bullets", [])]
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




# ---------------------------------------------------------------------------
# Bullet length validation + LLM fix
# ---------------------------------------------------------------------------

_BULLET_SHORT_MIN = 132
_BULLET_SHORT_MAX = 136
_BULLET_LONG_MIN  = 250
_BULLET_LONG_MAX  = 270


def _bullet_is_valid(text: str) -> bool:
    n = len(text)
    return (_BULLET_SHORT_MIN <= n <= _BULLET_SHORT_MAX) or (_BULLET_LONG_MIN <= n <= _BULLET_LONG_MAX)


def _build_source_index(bank: dict) -> dict:
    """Build an id -> original bullets lookup from the experience bank."""
    index = {}
    for entry in bank.get("work_experience", []) + bank.get("projects", []):
        eid = entry.get("id", "")
        if eid:
            index[eid] = entry.get("bullets", [])
    return index


def _fix_bullet_lengths(tailored: dict, bank: dict) -> dict:
    """Find bullets outside the valid ranges and ask the LLM to fix them.

    The original source bullets from the experience bank are included in the
    prompt so the LLM can draw on the raw facts when expanding short bullets.
    """
    source_index = _build_source_index(bank)

    # Collect (entry_ref, index, text, length) for all violations
    violations: list[tuple[dict, int, str, int]] = []
    for entry in tailored.get("work_experience", []) + tailored.get("projects", []):
        for i, bullet in enumerate(entry.get("bullets", [])):
            if not _bullet_is_valid(bullet):
                violations.append((entry, i, bullet, len(bullet)))

    if not violations:
        return tailored

    print(f"⚠️   {len(violations)} bullet(s) outside valid length — fixing with LLM...")

    numbered = []
    for idx, (entry, _, text, n) in enumerate(violations, 1):
        if n > _BULLET_LONG_MAX:
            zone = f"TOO LONG ({n} chars, hard limit {_BULLET_LONG_MAX})"
        else:
            zone = f"FORBIDDEN ZONE ({n} chars, must be 132–136 or 250–270)"
        # Attach original source bullets for context
        eid = entry.get("id", "")
        src_bullets = source_index.get(eid, [])
        src_block = ""
        if src_bullets:
            src_lines = "\n".join(f"     - {b}" for b in src_bullets)
            src_block = f"\n   Original source bullets from experience bank:\n{src_lines}"
        numbered.append(f"{idx}. [{zone}]\n   Rewritten bullet: {text}{src_block}")

    prompt = (
        "Fix the following resume bullet points so each one is either:\n"
        "  • SHORT: exactly 132–136 characters (one printed line)\n"
        "  • LONG:  exactly 250–270 characters (two printed lines)\n\n"
        "Rules:\n"
        "- NEVER write a bullet between 137–249 characters.\n"
        "- NEVER exceed 270 characters.\n"
        "- Count every character including spaces before finalizing.\n"
        "- Use the original source bullets to add factual detail when expanding — do NOT fabricate.\n"
        "- Return ONLY a JSON array of the corrected strings in the same order.\n\n"
        "Bullets to fix:\n" + "\n".join(numbered)
    )

    client = anthropic.Anthropic(api_key=get_api_key())
    response = client.messages.create(
        model=get_model(),
        max_tokens=2048,
        messages=[{"role": "user", "content": prompt}],
    )
    raw = response.content[0].text.strip()
    # Strip code fences
    raw = re.sub(r"^```[a-z]*\n?", "", raw)
    raw = re.sub(r"\n?```$", "", raw)
    # Extract the JSON array in case the LLM added prose around it
    m = re.search(r"\[.*\]", raw, re.DOTALL)
    if m:
        raw = m.group(0)
    raw = _repair_json_strings(raw).strip()

    try:
        fixed: list[str] = json.loads(raw)
    except json.JSONDecodeError as e:
        print(f"   ⚠️  Could not parse LLM fix response ({e}) — skipping bullet length fix.")
        print(f"      Raw response: {raw[:200]}")
        return tailored

    for (entry, bullet_idx, _, _), new_text in zip(violations, fixed):
        entry["bullets"][bullet_idx] = new_text
        n = len(new_text)
        status = "✔" if _bullet_is_valid(new_text) else f"⚠ still {n} chars"
        print(f"   {status}  ({n} chars) {new_text[:60]}...")

    return tailored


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
    print("🔧  Refreshing resume_template.tex from profile data...")
    generate_template()
    print(f"   Updated: {OUTPUT_TEMPLATE}\n")

    # Load stored resume data
    profile, bank = load_data()

    # Get the job description
    jd_text = read_jd(args)
    if not jd_text:
        print("❌  No job description provided.")
        sys.exit(1)

    # Phase 1+2: Extract and analyze the JD
    jd_analysis = phase1_extract_jd(jd_text)
    print(f"   Role: {jd_analysis.get('job_title')} at {jd_analysis.get('company_name')}\n")

    # Phase 3+4: Select and rewrite experiences; assemble skills
    tailored = phase3_tailor(jd_analysis, profile, bank)

    # Validate skills against database before writing
    tailored = validate_skills(tailored, profile)

    # Fix any bullets outside valid length ranges
    tailored = _fix_bullet_lengths(tailored, bank)

    # Convert ^N notation to LaTeX superscripts (e.g. R^2 -> R$^{2}$)
    tailored = _apply_latex_math_all(tailored)

    # Ensure every bullet ends with a period
    tailored = _ensure_bullet_periods(tailored)

    # Phase 5: Fill template and write .tex
    print("📄  Phase 5: Generating LaTeX resume...")
    output_name = make_output_name(jd_analysis)
    output_dir = OUTPUT_DIR / output_name

    tex_path = fill_template(profile, tailored, output_dir, output_name)
    print(f"   Saved: {tex_path}\n")

    # Compile to PDF
    if not args.no_compile:
        print("🔧  Compiling PDF...")
        pdf_path = compile_resume(tex_path)
        if pdf_path:
            print(f"   Saved: {pdf_path}\n")
        else:
            print("⚠️   PDF compilation failed. Edit the .tex file and recompile manually.")
            print(f"      See reference/latex-tips.md for troubleshooting.\n")

    print("✅  Done!")


if __name__ == "__main__":
    main()

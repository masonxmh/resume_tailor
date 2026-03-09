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


def _call_llm(system: str, user: str, max_tokens: int = 2048, label: str = "") -> str:
    client = anthropic.Anthropic(api_key=get_api_key())
    response = client.messages.create(
        model=get_model(),
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": user}],
    )
    usage = response.usage
    tag = f"[{label}] " if label else ""
    print(f"   {tag}Tokens — input: {usage.input_tokens:,}  output: {usage.output_tokens:,}  total: {usage.input_tokens + usage.output_tokens:,}")
    return response.content[0].text


def _parse_json(raw: str) -> dict:
    """Parse JSON from LLM response, stripping code fences if present."""
    text = raw.strip()
    text = re.sub(r"^```[a-z]*\n?", "", text)
    text = re.sub(r"\n?```$", "", text)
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

    prompt = (
        body
        .replace("{{JD_ANALYSIS}}", json.dumps(jd_analysis, indent=2))
        .replace("{{EXPERIENCE_BANK}}", json.dumps(bank, indent=2))
        .replace("{{CANDIDATE_SKILLS}}", json.dumps(profile.get("skills bank", {}), indent=2))
        .replace("{{ATS_GUIDELINES}}", ats)
    )

    raw = _call_llm(system, prompt, max_tokens=4096, label="Phase 3-4")
    return _parse_json(raw)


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

    # Ensure the initialized template exists (pre-fills HEADER + EDUCATION from profile)
    if not OUTPUT_TEMPLATE.exists():
        print("🔧  resume_template.tex not found — generating from profile data...")
        generate_template()
        print(f"   Generated: {OUTPUT_TEMPLATE}\n")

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

#!/usr/bin/env python3
"""
resume_extractor.py  — entry point
Resume Profile & Experience Extractor

Supported input: PDF, DOCX, TEX, TXT/MD, manual paste
Output:  data/profile.json
         data/experience_bank.json
"""

import sys
import json
import re
import argparse
import subprocess
from pathlib import Path

import anthropic

# ── Local modules ─────────────────────────────────────────────────────────────
sys.path.insert(0, str(Path(__file__).parent))
from settings import get_api_key, get_model, load_prompt

# ── Paths ─────────────────────────────────────────────────────────────────────
BASE_DIR     = Path(__file__).parent
DATA_DIR     = BASE_DIR / "data"
PROFILE_F    = DATA_DIR / "profile.json"
EXPERIENCE_F = DATA_DIR / "experience_bank.json"
DATA_DIR.mkdir(exist_ok=True)

# ── Empty schemas ─────────────────────────────────────────────────────────────
EMPTY_SKILLS = {
    "Programming Language": [],
    "ML&AI": [],
    "Data Analysis & Visualization": [],
    "Statistical Analysis": [],
    "Tools": [],
    "Data Engineering": [],
}

EMPTY_PROFILE = {
    "full_name": "", "address": "", "phone": "", "email": "",
    "linkedin": "", "github": "", "website": "",
    "certificates": [],
    "needs_sponsorship": False,
    "summary": "",
    "education": [],
    "skills bank": dict(EMPTY_SKILLS),
}

EMPTY_EXPERIENCE = {
    "work_experience": [],
    "projects": [],
}


# ══════════════════════════════════════════════════════════════════════════════
#  I/O helpers
# ══════════════════════════════════════════════════════════════════════════════
def load_json(path: Path, default: dict) -> dict:
    if path.exists():
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return dict(default)


def save_json(path: Path, data: dict):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


# ══════════════════════════════════════════════════════════════════════════════
#  File text extractors
# ══════════════════════════════════════════════════════════════════════════════
def extract_pdf(path: str) -> str:
    # 1. pdftotext (poppler)
    try:
        r = subprocess.run(["pdftotext", "-layout", path, "-"],
                           capture_output=True, text=True, timeout=30)
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout
    except FileNotFoundError:
        pass
    # 2. pypdf
    try:
        import pypdf
        with open(path, "rb") as f:
            reader = pypdf.PdfReader(f)
            return "\n".join(p.extract_text() or "" for p in reader.pages)
    except ImportError:
        pass
    # 3. pymupdf
    try:
        import fitz
        doc = fitz.open(path)
        return "\n".join(page.get_text() for page in doc)
    except ImportError:
        pass
    raise RuntimeError(
        "Cannot extract PDF. Install one of:\n"
        "  sudo apt install poppler-utils\n"
        "  pip install pypdf\n"
        "  pip install pymupdf"
    )


def extract_docx(path: str) -> str:
    try:
        from docx import Document
        doc = Document(path)
        parts = [p.text for p in doc.paragraphs if p.text.strip()]
        for table in doc.tables:
            for row in table.rows:
                for cell in row.cells:
                    if cell.text.strip():
                        parts.append(cell.text)
        return "\n".join(parts)
    except ImportError:
        pass
    try:
        r = subprocess.run(["pandoc", path, "-t", "plain"],
                           capture_output=True, text=True, timeout=30)
        if r.returncode == 0:
            return r.stdout
    except FileNotFoundError:
        pass
    raise RuntimeError(
        "Cannot extract DOCX. Install one of:\n"
        "  pip install python-docx\n"
        "  sudo apt install pandoc"
    )


def extract_tex(path: str) -> str:
    import re
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        content = f.read()
    content = re.sub(r"%.*", "", content)
    content = re.sub(r"\\(textbf|textit|emph|underline|text|href|url)\{([^}]*)\}", r"\2", content)
    content = re.sub(r"\\(section|subsection|subsubsection)\*?\{([^}]*)\}", r"\2", content)
    content = re.sub(r"\\item\b", "•", content)
    content = re.sub(r"\\[a-zA-Z]+\*?(\[.*?\])?(\{[^}]*\})*", " ", content)
    content = re.sub(r"[{}]", " ", content)
    content = re.sub(r"\s+", " ", content)
    return content.strip()


def extract_text(source: str) -> str:
    path = Path(source)
    if not path.exists():
        raise FileNotFoundError(f"File not found: {source}")
    ext = path.suffix.lower()
    if ext == ".pdf":
        return extract_pdf(source)
    elif ext in (".docx", ".doc"):
        return extract_docx(source)
    elif ext in (".tex", ".latex"):
        return extract_tex(source)
    elif ext in (".txt", ".md"):
        with open(source, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    else:
        raise ValueError(f"Unsupported file type: {ext}")


# ══════════════════════════════════════════════════════════════════════════════
#  Claude API call
# ══════════════════════════════════════════════════════════════════════════════
def parse_with_claude(text: str) -> dict:
    print("\nCalling Claude API...")
    client = anthropic.Anthropic(api_key=get_api_key())
    system_prompt = load_prompt("parse_resume")

    response = client.messages.create(
        model=get_model(),
        max_tokens=8192,
        system=system_prompt,
        messages=[{
            "role": "user",
            "content": f"Parse this resume and return structured JSON:\n\n{text}"
        }]
    )

    # Warn if Claude hit the token limit — response may be cut off
    if response.stop_reason == "max_tokens":
        print("  [WARNING]  Response was cut off (max_tokens reached). Some entries may be missing.")
        print("      Consider increasing max_tokens or splitting a very long resume.")

    raw = response.content[0].text.strip()
    # Strip accidental markdown fences
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
    raw = raw.strip()

    try:
        result = json.loads(raw)
        exp = result.get("experience_bank", result)
        n_work = len(exp.get("work_experience", []))
        n_proj = len(exp.get("projects", []))
        print(f"  [OK]  Extracted: {n_work} work experience(s), {n_proj} project(s)")
        for w in exp.get("work_experience", []):
            print(f"      work -> {w.get('title', '?')} @ {w.get('company', '?')}  ({w.get('start_date','')} - {w.get('end_date','')})")
        return result
    except json.JSONDecodeError as e:
        print(f"\n[WARNING]  JSON parse error: {e}")
        print("Raw response (first 500 chars):", raw[:500])
        raise


# ══════════════════════════════════════════════════════════════════════════════
#  ID helpers
# ══════════════════════════════════════════════════════════════════════════════
def next_id(existing: list, prefix: str) -> str:
    nums = [
        int(item["id"].split("_")[1])
        for item in existing
        if item.get("id", "").startswith(prefix)
        and item["id"].split("_")[1].isdigit()
    ]
    return f"{prefix}_{(max(nums, default=0) + 1):03d}"


# ══════════════════════════════════════════════════════════════════════════════
#  Dedup & merge
# ══════════════════════════════════════════════════════════════════════════════
_STOP = {
    "a", "an", "the", "and", "or", "in", "of", "to", "for", "with", "by",
    "at", "on", "is", "was", "are", "were", "be", "been", "using", "used",
    "that", "this", "from", "as", "into", "via", "its", "it", "their",
}

def _tokens(s: str) -> set:
    return {w.lower().strip(".,;:()[]{}") for w in s.split()
            if w.lower().strip(".,;:()[]{}") not in _STOP and len(w) > 2}

def _similar_bullets(a: str, b: str, threshold: float = 0.5) -> bool:
    """True when two bullet strings share enough content words to be the same achievement."""
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return a.strip().lower() == b.strip().lower()
    return len(ta & tb) / min(len(ta), len(tb)) >= threshold

def _normalize_entry(entry: dict) -> dict:
    """Rename legacy keys; drop unwanted keys."""
    # legacy description → bullets
    if "description" in entry and "bullets" not in entry:
        entry["bullets"] = entry.pop("description")
    # legacy achievements → bullets
    if "achievements" in entry and "bullets" not in entry:
        entry["bullets"] = entry.pop("achievements")
    elif "achievements" in entry:
        entry.pop("achievements")
    # legacy skills → tags
    if "skills" in entry and "tags" not in entry:
        entry["tags"] = entry.pop("skills")
    elif "skills" in entry:
        entry.pop("skills")
    entry.pop("achievement_ids", None)
    entry.pop("role", None)
    # Strip parenthetical content from project_name → fold into tags
    if "project_name" in entry:
        name = entry["project_name"]
        parens = re.findall(r'\(([^)]+)\)', name)
        if parens:
            entry["project_name"] = re.sub(r'\s*\([^)]+\)', '', name).strip()
            extracted = [t.strip() for p in parens for t in p.split(',') if t.strip()]
            existing = {t.lower() for t in entry.get("tags", [])}
            entry.setdefault("tags", [])
            entry["tags"] += [t for t in extracted if t.lower() not in existing]
    # ensure adaptable default
    entry.setdefault("adaptable", True)
    return entry

def _is_work_dup(a: dict, b: dict) -> bool:
    return (a.get("company", "").lower() == b.get("company", "").lower()
            and a.get("title", "").lower() == b.get("title", "").lower())


def _is_proj_dup(a: dict, b: dict) -> bool:
    name_a = a.get("project_name", "").lower()
    name_b = b.get("project_name", "").lower()
    if name_a == name_b:
        return True
    # Fuzzy: high token overlap catches minor wording differences
    return _similar_bullets(name_a, name_b, threshold=0.75)


def _merge(old: dict, new: dict) -> tuple[dict, bool]:
    merged, changed = dict(old), False
    for k, v in new.items():
        if k == "id":
            continue
        ov = old.get(k)
        if k == "bullets" and isinstance(v, list) and isinstance(ov, list):
            result = list(ov)
            for new_bullet in v:
                match_idx = next(
                    (i for i, ex in enumerate(result) if _similar_bullets(ex, new_bullet)),
                    None
                )
                if match_idx is not None:
                    if len(new_bullet) > len(result[match_idx]):
                        result[match_idx] = new_bullet
                        changed = True
                else:
                    result.append(new_bullet)
                    changed = True
            merged[k] = result
        elif isinstance(v, list) and isinstance(ov, list):
            combined = ov + [x for x in v if x not in ov]
            if combined != ov:
                merged[k] = combined
                changed = True
        elif isinstance(v, str) and len(v) > len(str(ov or "")):
            merged[k] = v
            changed = True
    return merged, changed


def _get_experience_bank(parsed: dict) -> dict:
    """Extract the experience_bank section, handling both nested and flat LLM responses."""
    nested = parsed.get("experience_bank")
    if isinstance(nested, dict):
        return nested
    # Flat fallback: LLM returned work_experience/projects at the top level
    flat = {}
    for key in ("work_experience", "projects"):
        if key in parsed:
            flat[key] = parsed[key]
    if flat:
        print(f"  [INFO]  Flat response detected -- remapping keys: {list(flat.keys())}")
    return flat


def merge_into_bank(bank: dict, parsed: dict) -> dict:
    stats = {"added": 0, "merged": 0}
    exp = _get_experience_bank(parsed)

    for new_w in exp.get("work_experience", []):
        _normalize_entry(new_w)
        label = f"{new_w.get('title', '?')} @ {new_w.get('company', '?')}"
        for i, ex in enumerate(bank["work_experience"]):
            if _is_work_dup(ex, new_w):
                bank["work_experience"][i], ch = _merge(ex, new_w)
                if ch:
                    stats["merged"] += 1
                    print(f"  ↔  Merged  work: {label}")
                else:
                    print(f"  =  No-change dup: {label}")
                break
        else:
            new_w["id"] = next_id(bank["work_experience"], "work")
            bank["work_experience"].append(new_w)
            stats["added"] += 1
            print(f"  +  Added   work [{new_w['id']}]: {label}")

    for new_p in exp.get("projects", []):
        _normalize_entry(new_p)
        label = f"{new_p.get('project_name', '?')}"
        for i, ex in enumerate(bank["projects"]):
            if _is_proj_dup(ex, new_p):
                bank["projects"][i], ch = _merge(ex, new_p)
                if ch:
                    stats["merged"] += 1
                    print(f"  ↔  Merged  proj: {label}")
                else:
                    print(f"  =  No-change dup: {label}")
                break
        else:
            new_p["id"] = next_id(bank["projects"], "proj")
            bank["projects"].append(new_p)
            stats["added"] += 1
            print(f"  +  Added   proj [{new_p['id']}]: {label}")

    return stats


def merge_profile(existing: dict, new_p: dict) -> tuple[dict, int]:
    merged, updated = dict(existing), 0
    for k, v in new_p.items():
        ov = existing.get(k)
        if k == "skills bank":
            if isinstance(v, dict):
                # Merge categorized skills dicts
                base = dict(ov) if isinstance(ov, dict) else dict(EMPTY_SKILLS)
                for cat, cat_skills in v.items():
                    existing_cat = base.get(cat, [])
                    combined = existing_cat + [s for s in cat_skills if s not in existing_cat]
                    if combined != existing_cat:
                        base[cat] = combined
                        updated += 1
                merged["skills bank"] = base
            # flat list from old data — ignore, LLM now returns categorized dict
        elif k == "education" and isinstance(v, list):
            existing_edu = merged.get("education", [])
            for new_edu in v:
                inst  = new_edu.get("institution", "").lower()
                deg   = new_edu.get("degree", "").lower()
                field = new_edu.get("field", "").lower()
                already = any(
                    e.get("institution", "").lower() == inst
                    and e.get("degree", "").lower() == deg
                    and e.get("field", "").lower() == field
                    for e in existing_edu
                )
                if not already:
                    existing_edu.append(new_edu)
                    updated += 1
            merged["education"] = existing_edu
        elif isinstance(v, list) and isinstance(ov, list):
            combined = ov + [x for x in v if x not in ov]
            if combined != ov:
                merged[k] = combined
                updated += 1
        elif isinstance(v, str) and v and len(v) > len(str(ov or "")):
            merged[k] = v
            updated += 1
    return merged, updated






# ══════════════════════════════════════════════════════════════════════════════
#  Core pipeline
# ══════════════════════════════════════════════════════════════════════════════
def process_text(text: str):
    parsed  = parse_with_claude(text)
    profile = load_json(PROFILE_F,    EMPTY_PROFILE)
    bank    = load_json(EXPERIENCE_F, EMPTY_EXPERIENCE)

    profile, profile_updates = merge_profile(profile, parsed.get("personal_profile", {}))
    stats = merge_into_bank(bank, parsed)
    stats["profile_updated"] = profile_updates

    save_json(EXPERIENCE_F, bank)
    save_json(PROFILE_F, profile)
    _print_summary(bank, stats)


# ══════════════════════════════════════════════════════════════════════════════
#  Display helpers
# ══════════════════════════════════════════════════════════════════════════════
def _print_summary(bank: dict, stats: dict):
    print("\n" + "=" * 52)
    print("  [OK]  Resume database updated.")
    print("=" * 52)
    print(f"  Work experiences  : {len(bank['work_experience'])}")
    print(f"  Projects          : {len(bank['projects'])}")
    print("-" * 52)
    print(f"  Entries added     : {stats.get('added', 0)}")
    print(f"  Duplicates merged : {stats.get('merged', 0)}")
    print(f"  Profile fields    : {stats.get('profile_updated', 0)} updated")
    print("=" * 52)
    print(f"\n  data/profile.json")
    print(f"  data/experience_bank.json")


def view_stored():
    profile = load_json(PROFILE_F,    EMPTY_PROFILE)
    bank    = load_json(EXPERIENCE_F, EMPTY_EXPERIENCE)
    print("\n" + "=" * 52)
    print(f"  {profile.get('full_name') or '(no name)'}")
    if profile.get("email"):  print(f"      {profile['email']}")
    skills = profile.get("skills bank", {})
    if isinstance(skills, dict):
        for cat, items in skills.items():
            if items:
                preview = ", ".join(items[:4])
                suffix  = "..." if len(items) > 4 else ""
                print(f"      {cat}: {preview}{suffix}")
    print(f"\n  Work ({len(bank['work_experience'])}):")
    for w in bank["work_experience"]:
        print(f"      [{w['id']}] {w.get('title','')} @ {w.get('company','')}  {w.get('start_date','')} - {w.get('end_date','')}")
    print(f"\n  Projects ({len(bank['projects'])}):")
    for p in bank["projects"]:
        print(f"      [{p['id']}] {p.get('project_name','')}  {p.get('start_date','')} - {p.get('end_date','')}")
    print("=" * 52)


def manual_input():
    print("\nPaste resume text below. Type END on a new line when done.\n")
    lines = []
    while True:
        try:
            line = input()
            if line.strip().upper() == "END":
                break
            lines.append(line)
        except EOFError:
            break
    text = "\n".join(lines).strip()
    if text:
        process_text(text)
    else:
        print("[WARNING]  No content provided.")


def reset_db():
    confirm = input("[WARNING]  Delete all stored data? Type 'yes' to confirm: ").strip().lower()
    if confirm == "yes":
        save_json(PROFILE_F,    dict(EMPTY_PROFILE))
        save_json(EXPERIENCE_F, dict(EMPTY_EXPERIENCE))
        print("Database reset.")
    else:
        print("Cancelled.")


# ══════════════════════════════════════════════════════════════════════════════
#  Interactive profile editor
# ══════════════════════════════════════════════════════════════════════════════
_BASIC_FIELDS = ["full_name", "address", "phone", "email",
                 "linkedin", "github", "website",
                 "needs_sponsorship", "summary"]


def _prompt_choice(prompt: str, options: list, allow_back: bool = True) -> str:
    """Print numbered options and return the user's selection string."""
    for i, opt in enumerate(options, 1):
        print(f"  {i}. {opt}")
    if allow_back:
        print("  0. Back")
    while True:
        raw = input(f"  {prompt}: ").strip()
        if raw == "0" and allow_back:
            return "0"
        if raw.isdigit() and 1 <= int(raw) <= len(options):
            return options[int(raw) - 1]
        print(f"  Please enter a number between 0 and {len(options)}.")


def _edit_basic_info(profile: dict) -> bool:
    """Add / update a basic string field."""
    changed = False
    print("\n-- Basic Info --")
    field = _prompt_choice("Select field", _BASIC_FIELDS)
    if field == "0":
        return False
    current = profile.get(field, "")
    print(f"  Current: {current!r}")
    new_val = input("  New value (leave blank to keep): ").strip()
    if new_val:
        profile[field] = new_val
        changed = True
        print(f"  ✔  Updated '{field}'.")
    return changed


def _edit_skills(profile: dict) -> bool:
    """Add / update / remove skills in a chosen category."""
    changed = False
    cats = list(EMPTY_SKILLS.keys())
    print("\n-- Skills --")
    cat = _prompt_choice("Select category", cats)
    if cat == "0":
        return False

    skill_list: list = profile.setdefault("skills bank", {}).setdefault(cat, [])
    print(f"\n  Current skills in [{cat}]:")
    if skill_list:
        for i, s in enumerate(skill_list, 1):
            print(f"    {i}. {s}")
    else:
        print("    (none)")

    actions = ["Add skill", "Remove skill"]
    action = _prompt_choice("Action", actions)
    if action == "0":
        return False

    if action == "Add skill":
        new_s = input("  Skill to add: ").strip()
        if new_s and new_s not in skill_list:
            skill_list.append(new_s)
            changed = True
            print(f"  ✔  Added '{new_s}' to [{cat}].")
        elif new_s in skill_list:
            print("  Already exists.")
    elif action == "Remove skill":
        if not skill_list:
            print("  Nothing to remove.")
            return False
        idx_str = input(f"  Enter number to remove (1–{len(skill_list)}): ").strip()
        if idx_str.isdigit() and 1 <= int(idx_str) <= len(skill_list):
            removed = skill_list.pop(int(idx_str) - 1)
            changed = True
            print(f"  ✔  Removed '{removed}'.")
        else:
            print("  Invalid number.")
    return changed


def _edit_list_field(profile: dict, field: str) -> bool:
    """Add / remove items in a top-level list field (certificates, domains, roles)."""
    changed = False
    lst: list = profile.setdefault(field, [])
    label = field.replace("_", " ").title()
    print(f"\n-- {label} --")
    if lst:
        for i, item in enumerate(lst, 1):
            print(f"  {i}. {item}")
    else:
        print("  (none)")

    actions = [f"Add {label.rstrip('s')}", f"Remove {label.rstrip('s')}"]
    action = _prompt_choice("Action", actions)
    if action == "0":
        return False

    if "Add" in action:
        new_item = input(f"  New {label.rstrip('s')}: ").strip()
        if new_item and new_item not in lst:
            lst.append(new_item)
            changed = True
            print(f"  ✔  Added '{new_item}'.")
        elif new_item in lst:
            print("  Already exists.")
    elif "Remove" in action:
        if not lst:
            print("  Nothing to remove.")
            return False
        idx_str = input(f"  Enter number to remove (1–{len(lst)}): ").strip()
        if idx_str.isdigit() and 1 <= int(idx_str) <= len(lst):
            removed = lst.pop(int(idx_str) - 1)
            changed = True
            print(f"  ✔  Removed '{removed}'.")
        else:
            print("  Invalid number.")
    return changed


def _edit_education(profile: dict) -> bool:
    """Add or remove an education entry."""
    changed = False
    edu_list: list = profile.setdefault("education", [])
    print("\n-- Education --")
    if edu_list:
        for i, e in enumerate(edu_list, 1):
            print(f"  {i}. {e.get('degree','')} in {e.get('field','')} — {e.get('institution','')} ({e.get('start_date','')}–{e.get('end_date','')})")
    else:
        print("  (none)")

    actions = ["Add education entry", "Remove education entry"]
    action = _prompt_choice("Action", actions)
    if action == "0":
        return False

    if "Add" in action:
        entry = {}
        for field in ["institution", "degree", "field", "location", "start_date", "end_date", "gpa", "notes"]:
            entry[field] = input(f"  {field.replace('_',' ').title()}: ").strip()
        entry["coursework"] = []
        courses_raw = input("  Coursework (comma-separated, or leave blank): ").strip()
        if courses_raw:
            entry["coursework"] = [c.strip() for c in courses_raw.split(",") if c.strip()]
        # dedup check
        inst  = entry.get("institution", "").lower()
        deg   = entry.get("degree", "").lower()
        fld   = entry.get("field", "").lower()
        already = any(
            e.get("institution", "").lower() == inst
            and e.get("degree", "").lower() == deg
            and e.get("field", "").lower() == fld
            for e in edu_list
        )
        if already:
            print("  Entry already exists.")
        else:
            edu_list.append(entry)
            changed = True
            print(f"  ✔  Added education entry.")
    elif "Remove" in action:
        if not edu_list:
            print("  Nothing to remove.")
            return False
        idx_str = input(f"  Enter number to remove (1–{len(edu_list)}): ").strip()
        if idx_str.isdigit() and 1 <= int(idx_str) <= len(edu_list):
            removed = edu_list.pop(int(idx_str) - 1)
            changed = True
            print(f"  ✔  Removed: {removed.get('degree','')} @ {removed.get('institution','')}.")
        else:
            print("  Invalid number.")
    return changed


def update_profile_interactive():
    """Interactive secondary menu for editing profile.json."""
    profile = load_json(PROFILE_F, EMPTY_PROFILE)
    # Ensure certificates key exists
    profile.setdefault("certificates", [])
    profile.setdefault("skills bank", {cat: [] for cat in EMPTY_SKILLS})

    menu_options = [
        "Basic info (name, email, phone, address, etc.)",
        "Skills bank (by category)",
        "Education",
        "Certificates",
        "Back to main menu",
    ]

    while True:
        print("\n" + "-" * 45)
        print("  Update Personal Profile")
        print("-" * 45)
        for i, opt in enumerate(menu_options, 1):
            print(f"  {i}. {opt}")
        choice = input("  Select (1–5): ").strip()

        changed = False
        if choice == "1":
            changed = _edit_basic_info(profile)
        elif choice == "2":
            changed = _edit_skills(profile)
        elif choice == "3":
            changed = _edit_education(profile)
        elif choice == "4":
            changed = _edit_list_field(profile, "certificates")
        elif choice == "5":
            break
        else:
            print("  Invalid choice.")
            continue

        if changed:
            save_json(PROFILE_F, profile)
            print("  Profile saved.")


# ══════════════════════════════════════════════════════════════════════════════
#  Manual experience-bank entry
# ══════════════════════════════════════════════════════════════════════════════
def _collect_bullets() -> list[str]:
    """Prompt user to enter bullets one per line; empty line stops."""
    print("  Enter bullets one per line. Leave blank to finish:")
    bullets = []
    while True:
        line = input(f"    [{len(bullets)+1}] ").strip()
        if not line:
            break
        bullets.append(line)
    return bullets


def _add_work_entry(bank: dict) -> bool:
    print("\n-- Add Work Experience --")
    title   = input("  Title (required): ").strip()
    company = input("  Company (required): ").strip()
    if not title or not company:
        print("  Title and company are required. Cancelled.")
        return False
    location   = input("  Location: ").strip()
    start_date = input("  Start date (e.g. Jan 2022): ").strip()
    end_date   = input("  End date (e.g. Dec 2023 / Present): ").strip()
    bullets    = _collect_bullets()
    tags_raw   = input("  Tags (comma-separated): ").strip()
    tags       = [t.strip() for t in tags_raw.split(",") if t.strip()]
    adaptable  = input("  Adaptable? LLM may rewrite bullets (Y/n): ").strip().lower() != "n"

    entry = {
        "id":         next_id(bank["work_experience"], "work"),
        "title":      title,
        "company":    company,
        "location":   location,
        "start_date": start_date,
        "end_date":   end_date,
        "bullets":    bullets,
        "tags":       tags,
        "adaptable":  adaptable,
    }
    bank["work_experience"].append(entry)
    save_json(EXPERIENCE_F, bank)
    print(f"  [OK]  Added work [{entry['id']}]: {title} @ {company}")
    return True


def _add_project_entry(bank: dict) -> bool:
    print("\n-- Add Project --")
    project_name = input("  Project name (required): ").strip()
    if not project_name:
        print("  Project name is required. Cancelled.")
        return False
    start_date = input("  Start date (e.g. Jan 2023): ").strip()
    end_date   = input("  End date (e.g. Dec 2023 / Present): ").strip()
    tags_raw   = input("  Tags / tech stack (comma-separated): ").strip()
    tags       = [t.strip() for t in tags_raw.split(",") if t.strip()]
    bullets    = _collect_bullets()
    adaptable  = input("  Adaptable? LLM may rewrite bullets (Y/n): ").strip().lower() != "n"

    entry = {
        "id":           next_id(bank["projects"], "proj"),
        "project_name": project_name,
        "start_date":   start_date,
        "end_date":     end_date,
        "tags":         tags,
        "bullets":      bullets,
        "adaptable":    adaptable,
    }
    bank["projects"].append(entry)
    save_json(EXPERIENCE_F, bank)
    print(f"  [OK]  Added project [{entry['id']}]: {project_name}")
    return True


def add_entry_interactive():
    """Submenu: manually add a work experience or project to the bank."""
    bank = load_json(EXPERIENCE_F, EMPTY_EXPERIENCE)
    print("\n-- Add Entry to Experience Bank --")
    entry_type = _prompt_choice("Entry type", ["Work experience", "Project"])
    if entry_type == "0":
        return
    if entry_type == "Work experience":
        _add_work_entry(bank)
    else:
        _add_project_entry(bank)


# ══════════════════════════════════════════════════════════════════════════════
#  CLI
# ══════════════════════════════════════════════════════════════════════════════
def main():
    parser = argparse.ArgumentParser(
        description="Resume Profile & Experience Extractor",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python resume_extractor.py -f resume.pdf
  python resume_extractor.py -f resume.docx
  python resume_extractor.py -f resume.tex
  python resume_extractor.py --manual
  python resume_extractor.py --view
  python resume_extractor.py --reset
        """
    )
    parser.add_argument("--file",   "-f", help="Resume file (.pdf / .docx / .tex / .txt)")
    parser.add_argument("--manual", "-m", action="store_true", help="Paste resume text interactively")
    parser.add_argument("--view",   "-v", action="store_true", help="View stored data")
    parser.add_argument("--reset",  "-r", action="store_true", help="Reset the database")
    args = parser.parse_args()

    if args.view:   return view_stored()
    if args.reset:  return reset_db()
    if args.manual: return manual_input()

    if args.file:
        print(f"\nLoading: {args.file}")
        text = extract_text(args.file)
        print(f"    {len(text):,} characters extracted.")
        return process_text(text)

    # Interactive menu
    print("\n" + "=" * 45)
    print("  Resume Profile & Experience Extractor")
    print("=" * 45)
    print("  1. Import resume file (PDF / DOCX / TEX)")
    print("  2. Paste resume text manually")
    print("  3. View stored data")
    print("  4. Update profile")
    print("  5. Add entry to experience bank")
    print("  6. Reset database")
    print("  7. Exit")
    print("-" * 45)
    choice = input("  Select (1–7): ").strip()

    if choice == "1":
        path = input("  File path: ").strip().strip("\"'")
        text = extract_text(path)
        print(f"  {len(text):,} characters extracted.")
        process_text(text)
    elif choice == "2":
        manual_input()
    elif choice == "3":
        view_stored()
    elif choice == "4":
        update_profile_interactive()
    elif choice == "5":
        add_entry_interactive()
    elif choice == "6":
        reset_db()
    elif choice == "7":
        print("Bye!")
    else:
        print("Invalid choice.")


if __name__ == "__main__":
    main()

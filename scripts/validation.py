"""
scripts/validation.py

Phase 1: Validate and fix bullet-length ratios (too short / too long).
Phase 2: Remove bullets if the resume overflows one page.

Can be used standalone (CLI) or imported by resume_tailor.py:

    from scripts.validation import run_validation
    tailored = run_validation(output_dir, tailored, profile, bank, jd_analysis)

CLI usage:
    python -m scripts.validation <output_dir>
    python -m scripts.validation output/Company_Role_20260315 --max-loops 3
    python -m scripts.validation output/Company_Role_20260315 --phase2-only
"""

import argparse
import json
import math
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).parent.parent


# ---------------------------------------------------------------------------
# Word counting
# ---------------------------------------------------------------------------

def count_words(text: str) -> int:
    """Count words in a raw bullet (before LaTeX conversion).

    - Strips **bold** and ^^math^^ markers, keeping their inner text.
    - Each hyphen in a word adds +1  (trade-off → 2 words).
    """
    clean = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    clean = re.sub(r"\^\^(.+?)\^\^", r"\1", clean)
    total = 0
    for w in clean.split():
        w_core  = re.sub(r"[^a-zA-Z0-9-]", "", w)
        hyphens = w_core.count("-")
        total  += 1 + hyphens
    return total


# ---------------------------------------------------------------------------
# Date helpers (mirrors fill_template sort order)
# ---------------------------------------------------------------------------

_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}


def _parse_date(s: str) -> datetime:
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


def _sort_by_date(entries: list, key: str) -> list:
    return sorted(entries, key=lambda e: _parse_date(e.get(key, "")), reverse=True)


# ---------------------------------------------------------------------------
# Log parsing
# ---------------------------------------------------------------------------

def parse_log(log_path: Path) -> tuple[list[float], float, float, int]:
    """Parse a LaTeX .log file.

    Returns:
        ratios      — BULLET-RATIO floats in document order
        line_height — LINE-HEIGHT in pt
        overflow_pt — content height on page 2 (0 if single page)
        num_pages   — total compiled pages
    """
    text = log_path.read_text(encoding="utf-8", errors="ignore")

    ratios: list[float] = []
    for m in re.finditer(r"BULLET-RATIO:\s*([\d.]+)pt\s*/\s*([\d.]+)pt", text):
        den = float(m.group(2))
        ratios.append(float(m.group(1)) / den if den else 0.0)

    line_height = 12.0
    lh = re.search(r"LINE-HEIGHT:\s*([\d.]+)pt", text)
    if lh:
        line_height = float(lh.group(1))

    overflow_pt = 0.0
    ov = re.search(
        r"PAGE-OVERFLOW:\s*pagetotal=([\d.]+)pt,\s*pagegoal=([\d.]+)pt",
        text,
    )
    if ov:
        pagetotal = float(ov.group(1))
        pagegoal  = float(ov.group(2))
        # If pagetotal << pagegoal this message is from page 2 (overflow scenario);
        # pagetotal IS the overflow content height.
        # If pagetotal ≈ pagegoal it is the only page near-full.
        if pagetotal < 0.5 * pagegoal:
            overflow_pt = pagetotal
        else:
            overflow_pt = max(0.0, pagetotal - pagegoal)

    num_pages = 1
    pg = re.search(r"Output written on .+?\((\d+) pages?", text)
    if pg:
        num_pages = int(pg.group(1))
    if num_pages >= 2 and overflow_pt == 0.0 and ov:
        overflow_pt = float(ov.group(1))

    return ratios, line_height, overflow_pt, num_pages


# ---------------------------------------------------------------------------
# Ordered bullet list  (same order as \resumeItem in the .tex)
# ---------------------------------------------------------------------------

def _ordered_bullets(tailored: dict) -> list[tuple[str, str, int, str]]:
    """Return (section_id, section_type, bullet_idx, text) in .tex order."""
    out: list[tuple[str, str, int, str]] = []
    for e in _sort_by_date(tailored.get("work_experience", []), "end_date"):
        for i, b in enumerate(e.get("bullets", [])):
            out.append((e.get("id", ""), "work", i, b))
    for p in _sort_by_date(tailored.get("projects", []), "end_date"):
        for i, b in enumerate(p.get("bullets", [])):
            out.append((p.get("id", ""), "project", i, b))
    return out


# ---------------------------------------------------------------------------
# log_dict construction
# ---------------------------------------------------------------------------

def build_log_dict(ratios: list[float], tailored: dict) -> dict[str, dict]:
    """Map each BULLET-RATIO log entry to its section and bullet.

    Schema per entry:
        section      : "work_001"
        section_type : "work" | "project"
        bullet_index : 0-based index within section
        ratio        : [r0, r1, ...]   — one value per iteration
        bullet_words : [w0, w1, ...]   — one value per iteration
        bullet_text  : current raw text
        flag         : bool
    """
    log_dict: dict[str, dict] = {}
    for seq, (sid, stype, bidx, btext) in enumerate(_ordered_bullets(tailored)):
        key   = f"bullet_{seq + 1}"
        ratio = ratios[seq] if seq < len(ratios) else None
        log_dict[key] = {
            "section":      sid,
            "section_type": stype,
            "bullet_index": bidx,
            "ratio":        [ratio] if ratio is not None else [],
            "bullet_words": [count_words(btext)],
            "bullet_text":  btext,
            "flag":         False,
        }
    return log_dict


# ---------------------------------------------------------------------------
# Valid bands & flag detection
# ---------------------------------------------------------------------------

_BAND1    = (0.85, 1.05)    # single-line bullet
_BAND2    = (1.85, 2.05)    # double-line bullet
_BOUNDARY = 1.45            # midpoint(1.05, 1.85)


def is_valid_ratio(r: float) -> bool:
    return (_BAND1[0] <= r <= _BAND1[1]) or (_BAND2[0] <= r <= _BAND2[1])


def check_flags(log_dict: dict[str, dict]) -> list[str]:
    """Set 'flag' on each entry. Returns list of flagged keys."""
    flagged: list[str] = []
    for key, entry in log_dict.items():
        if not entry["ratio"]:
            continue
        entry["flag"] = not is_valid_ratio(entry["ratio"][-1])
        if entry["flag"]:
            flagged.append(key)
    return flagged


# ---------------------------------------------------------------------------
# Modified rule: target band & word delta
# ---------------------------------------------------------------------------

def _target_band(ratio: float) -> tuple[float, float, float]:
    """Return (low, high, mid) of the nearest valid band."""
    if ratio < _BOUNDARY:
        return _BAND1[0], _BAND1[1], (_BAND1[0] + _BAND1[1]) / 2   # mid = 0.95
    return _BAND2[0], _BAND2[1], (_BAND2[0] + _BAND2[1]) / 2       # mid = 1.95


def compute_word_delta(words: int, ratio: float) -> tuple[int, str]:
    """Return (delta_words, direction) for the API rewrite prompt.

    words_per_0.1 = floor(words / (ratio * 10)), min 1
    delta_words   = floor(|Δratio| * 10) * words_per_0.1
    direction     = 'increase' | 'reduce'
    """
    _, _, target_mid = _target_band(ratio)
    words_per_0_1 = max(1, math.floor(words / (ratio * 10)))
    delta_ratio   = target_mid - ratio
    steps         = math.floor(abs(delta_ratio) * 10)
    return steps * words_per_0_1, ("increase" if delta_ratio > 0 else "reduce")


# ---------------------------------------------------------------------------
# API rewrite
# ---------------------------------------------------------------------------

def _rewrite_bullet_api(bullet: str, delta_words: int, direction: str) -> str:
    """Ask Claude to rewrite a single bullet, adjusting word count."""
    import anthropic
    from settings import get_api_key, get_model

    verb = "increase" if direction == "increase" else "reduce"
    instruction = (
        f"Rewrite this resume bullet to {verb} approximately {delta_words} words. "
        "Preserve meaning, action verbs, metrics, and technical terms. "
        "Return only the rewritten bullet text, no explanation."
    )
    client   = anthropic.Anthropic(api_key=get_api_key())
    response = client.messages.create(
        model=get_model(),
        max_tokens=300,
        messages=[{"role": "user", "content": f"{instruction}\n\nBullet: {bullet}"}],
    )
    u = response.usage
    print(f"   [Validation] Tokens — input: {u.input_tokens:,}  output: {u.output_tokens:,}  "
          f"total: {u.input_tokens + u.output_tokens:,}")
    result = response.content[0].text.strip().strip('"').strip("'").strip()
    if result and not result.endswith("."):
        result += "."
    return result


# ---------------------------------------------------------------------------
# In-place tailored dict mutations
# ---------------------------------------------------------------------------

def _update_bullet(tailored: dict, section_id: str, section_type: str,
                   bullet_index: int, new_text: str) -> None:
    col = "work_experience" if section_type == "work" else "projects"
    for entry in tailored.get(col, []):
        if entry.get("id") == section_id:
            bullets = entry.get("bullets", [])
            if bullet_index < len(bullets):
                bullets[bullet_index] = new_text
            return


def _remove_bullet_from(tailored: dict, section_id: str, section_type: str,
                        bullet_index: int) -> None:
    col = "work_experience" if section_type == "work" else "projects"
    for entry in tailored.get(col, []):
        if entry.get("id") == section_id:
            bullets = entry.get("bullets", [])
            if bullet_index < len(bullets):
                bullets.pop(bullet_index)
            return


def _build_bank_index(bank: dict) -> dict[str, list[str]]:
    idx: dict[str, list[str]] = {}
    for e in bank.get("work_experience", []):
        idx[e.get("id", "")] = list(e.get("bullets", []))
    for p in bank.get("projects", []):
        idx[p.get("id", "")] = list(p.get("bullets", []))
    return idx


# ---------------------------------------------------------------------------
# File utilities
# ---------------------------------------------------------------------------

def _find_log(output_dir: Path) -> Path | None:
    logs = list(output_dir.glob("*.log"))
    for log in logs:
        if log.stem == "resume":
            return log
    return logs[0] if logs else None


def _find_llm_raw(output_dir: Path) -> Path | None:
    for pattern in ("llm_raw.json", "llm_raw_*.json"):
        found = list(output_dir.glob(pattern))
        if found:
            return found[0]
    return None


# ---------------------------------------------------------------------------
# Regenerate resume helper
# ---------------------------------------------------------------------------

def _regen_resume(tailored: dict, output_dir: Path, profile: dict) -> Path | None:
    """Re-fill LaTeX template and recompile. Returns new .log path or None."""
    from scripts.fill_template import fill_template
    from scripts.compile_resume import compile_resume

    tex_path = fill_template(profile, tailored, output_dir)
    pdf_path = compile_resume(tex_path)
    if pdf_path:
        log_path = tex_path.with_suffix(".log")
        return log_path if log_path.exists() else None
    return None


# ---------------------------------------------------------------------------
# Phase 1
# ---------------------------------------------------------------------------

def run_phase1(
    output_dir: Path,
    tailored:   dict,
    profile:    dict,
    bank:       dict,
    max_loops:  int = 1,
) -> tuple[dict, list[dict], list[dict], dict]:
    """Validate and correct bullet-length ratios.

    Returns:
        tailored          — (possibly modified) tailored dict
        api_calls         — records of every API rewrite performed
        bank_replacements — records of bullets swapped from the bank
        log_dict          — final state of all bullet entries
    """
    api_calls:         list[dict] = []
    bank_replacements: list[dict] = []

    log_path = _find_log(output_dir)
    if not log_path:
        print("[ERROR]  No .log file found in output directory.")
        return tailored, api_calls, bank_replacements, {}

    ratios, _lh, _ov, _pg = parse_log(log_path)
    log_dict = build_log_dict(ratios, tailored)
    flagged  = check_flags(log_dict)

    if not flagged:
        print("Phase 1: All bullet ratios are valid.")
        return tailored, api_calls, bank_replacements, log_dict

    print(f"Phase 1: {len(flagged)} bullet(s) flagged.")

    # ---- Correction loop ----
    for loop_i in range(max_loops):
        print(f"\n  --- Correction loop {loop_i + 1}/{max_loops} ---")
        if not flagged:
            print("  All bullets valid. Exiting loop.")
            break

        rewrites: list[tuple[str, str]] = []   # (key, new_text)

        for key in flagged:
            entry  = log_dict[key]
            ratio  = entry["ratio"][-1]
            words  = entry["bullet_words"][-1]
            dw, dr = compute_word_delta(words, ratio)

            print(f"  {key} [{entry['section']} #{entry['bullet_index']+1}]: "
                  f"ratio={ratio:.3f}  →  {dr} {dw} words")

            original = entry["bullet_text"]
            new_text = _rewrite_bullet_api(original, dw, dr)

            api_calls.append({
                "key":          key,
                "section":      entry["section"],
                "bullet_index": entry["bullet_index"],
                "original":     original,
                "rewritten":    new_text,
                "direction":    dr,
                "delta_words":  dw,
                "ratios":       list(entry["ratio"]),   # updated after regen
            })
            rewrites.append((key, new_text))

        # Apply all rewrites then regen once
        for key, new_text in rewrites:
            e = log_dict[key]
            _update_bullet(tailored, e["section"], e["section_type"],
                           e["bullet_index"], new_text)
            e["bullet_text"] = new_text

        new_log = _regen_resume(tailored, output_dir, profile)
        if not new_log:
            print("  [WARNING]  Compilation failed; stopping loop.")
            break

        new_ratios, _lh, _ov, _pg = parse_log(new_log)

        # Append new ratios & word counts to log_dict
        for seq, (sid, stype, bidx, btext) in enumerate(_ordered_bullets(tailored)):
            k = f"bullet_{seq + 1}"
            if k in log_dict:
                if seq < len(new_ratios):
                    log_dict[k]["ratio"].append(new_ratios[seq])
                log_dict[k]["bullet_words"].append(count_words(btext))
                log_dict[k]["bullet_text"] = btext

        # Persist updated ratio history into api_call records
        for record in api_calls[-len(rewrites):]:
            k = record["key"]
            if k in log_dict:
                record["ratios"] = list(log_dict[k]["ratio"])

        flagged = check_flags(log_dict)
        if not flagged:
            print("  All bullets valid after rewrite.")
            break

    # ---- Step 4: still flagged → compare with bank originals ----
    flagged = check_flags(log_dict)
    if flagged:
        print(f"\nPhase 1 Step 4: {len(flagged)} bullet(s) still flagged — "
              "comparing with bank originals...")

        bank_index = _build_bank_index(bank)

        for key in flagged:
            entry  = log_dict[key]
            ratio  = entry["ratio"][-1]
            _, _, target_mid = _target_band(ratio)
            llm_bullet  = entry["bullet_text"]
            orig_bullets = bank_index.get(entry["section"], [])
            if not orig_bullets:
                continue

            # Approximate ratio of each bank bullet relative to current line width
            words_per_line = entry["bullet_words"][-1] / ratio if ratio else 1.0
            best_bullet: str | None = None
            best_dist = float("inf")
            for ob in orig_bullets:
                approx = count_words(ob) / words_per_line
                dist   = abs(approx - target_mid)
                if dist < best_dist:
                    best_dist   = dist
                    best_bullet = ob

            if best_bullet and best_bullet != llm_bullet:
                _update_bullet(tailored, entry["section"], entry["section_type"],
                               entry["bullet_index"], best_bullet)
                entry["bullet_text"] = best_bullet
                bank_replacements.append({
                    "key":          key,
                    "section":      entry["section"],
                    "bullet_index": entry["bullet_index"],
                    "llm_bullet":   llm_bullet,
                    "bank_bullet":  best_bullet,
                })

        if bank_replacements:
            print(f"  Replaced {len(bank_replacements)} bullet(s). Recompiling...")
            _regen_resume(tailored, output_dir, profile)

    return tailored, api_calls, bank_replacements, log_dict


# ---------------------------------------------------------------------------
# Phase 2
# ---------------------------------------------------------------------------

def _get_relevance(bullet: str, jd_analysis: dict) -> float:
    keywords = [kw.lower() for kw in jd_analysis.get("ats_keywords", [])]
    if not keywords:
        return 0.0
    b = bullet.lower()
    return sum(1 for kw in keywords if kw in b) / len(keywords)


def _pick_bullet_to_remove(
    tailored: dict, jd_analysis: dict
) -> tuple[str, str, int, str] | None:
    """Choose one bullet to remove.

    Priority:
    1. Last bullet of the oldest work entry.
    2. Least-relevant bullet of the work entry with the most bullets.
    3. Least-relevant project bullet (keep min 2 per project).
    """
    work  = _sort_by_date(tailored.get("work_experience", []), "end_date")
    projs = _sort_by_date(tailored.get("projects", []), "end_date")

    # (1) oldest work, last bullet
    if work:
        oldest = work[-1]
        b = oldest.get("bullets", [])
        if len(b) > 1:
            return oldest["id"], "work", len(b) - 1, b[-1]

    # (2) most-bullet work entry, least relevant
    if work:
        busiest = max(work, key=lambda e: len(e.get("bullets", [])))
        b = busiest.get("bullets", [])
        if len(b) > 1:
            scores = [_get_relevance(x, jd_analysis) for x in b]
            idx    = scores.index(min(scores))
            return busiest["id"], "work", idx, b[idx]

    # (3) oldest project, least relevant (keep min 2)
    for proj in reversed(projs):
        b = proj.get("bullets", [])
        if len(b) > 2:
            scores = [_get_relevance(x, jd_analysis) for x in b]
            idx    = scores.index(min(scores))
            return proj["id"], "project", idx, b[idx]

    return None


def run_phase2(
    output_dir:  Path,
    tailored:    dict,
    profile:     dict,
    bank:        dict,
    jd_analysis: dict,
) -> tuple[dict, list[dict]]:
    """Remove bullets until the resume fits on one page.

    Returns:
        tailored — (possibly modified) tailored dict
        removed  — list of removal records
    """
    removed: list[dict] = []

    log_path = _find_log(output_dir)
    if not log_path:
        print("[ERROR]  No .log file found.")
        return tailored, removed

    _ratios, line_height, overflow_pt, num_pages = parse_log(log_path)

    if num_pages <= 1 and overflow_pt <= 0:
        print("Phase 2: Resume fits within one page. No changes needed.")
        return tailored, removed

    lines_to_remove = math.ceil(overflow_pt / line_height) if overflow_pt > 0 else 1
    print(f"Phase 2: overflow={overflow_pt:.2f}pt / line_height={line_height}pt "
          f"→ removing {lines_to_remove} bullet(s).")

    for _ in range(lines_to_remove):
        candidate = _pick_bullet_to_remove(tailored, jd_analysis)
        if not candidate:
            print("  [WARNING]  No removable bullet found.")
            break

        sid, stype, bidx, btext = candidate
        rel = _get_relevance(btext, jd_analysis)
        _remove_bullet_from(tailored, sid, stype, bidx)

        removed.append({
            "section":       sid,
            "section_type":  stype,
            "bullet_index":  bidx,
            "bullet_text":   btext,
            "relevance":     rel,
        })
        print(f"  Removed [{sid} #{bidx+1}]  rel={rel:.3f}  {btext[:60]}...")

        new_log = _regen_resume(tailored, output_dir, profile)
        if new_log:
            _r, lh, ov, pg = parse_log(new_log)
            if pg <= 1 and ov <= 0:
                print("  Resume now fits one page.")
                break

    return tailored, removed


# ---------------------------------------------------------------------------
# Public entry point for resume_tailor.py
# ---------------------------------------------------------------------------

def run_validation(
    output_dir:  Path,
    tailored:    dict,
    profile:     dict,
    bank:        dict,
    jd_analysis: dict = {},
    max_loops:   int  = 1,
    skip_phase1: bool = False,
    skip_phase2: bool = False,
) -> dict:
    """Run Phase 1 (bullet ratio) and/or Phase 2 (page overflow).

    Called by resume_tailor.py after fill_template + compile_resume.

    Returns the (possibly modified) tailored dict. The llm_raw JSON
    is NOT written here — caller should persist it if needed.
    """
    api_calls:         list[dict] = []
    bank_replacements: list[dict] = []
    log_dict:          dict       = {}
    removed:           list[dict] = []

    if not skip_phase1:
        print("\n=== Validation Phase 1: Bullet Ratio ===")
        tailored, api_calls, bank_replacements, log_dict = run_phase1(
            output_dir, tailored, profile, bank, max_loops=max_loops
        )

    if not skip_phase2:
        print("\n=== Validation Phase 2: Page Overflow ===")
        tailored, removed = run_phase2(
            output_dir, tailored, profile, bank, jd_analysis
        )

    if log_dict:
        print_phase1_report(log_dict, api_calls, bank_replacements)
    print_phase2_report(removed)

    save_validation_report(
        output_dir        = output_dir,
        log_dict          = log_dict,
        api_calls         = api_calls,
        bank_replacements = bank_replacements,
        removed           = removed,
        bank              = bank,
    )

    return tailored


# ---------------------------------------------------------------------------
# Report printing
# ---------------------------------------------------------------------------

_RED   = "\033[91m"
_RESET = "\033[0m"


def _fmt_ratio(r: float | None, highlight: bool = True) -> str:
    if r is None:
        return "  N/A  "
    s = f"{r:.3f}"
    if highlight and not is_valid_ratio(r):
        return f"{_RED}{s}{_RESET}"
    return s


def print_phase1_report(
    log_dict:          dict[str, dict],
    api_calls:         list[dict],
    bank_replacements: list[dict],
) -> None:
    print("\n" + "=" * 80)
    print("PHASE 1 REPORT — Bullet Length Validation")
    print("=" * 80)

    max_iters = max((len(e["ratio"]) for e in log_dict.values()), default=1)
    iter_header = "  ".join(f"ratio_API_{i}" for i in range(max_iters))
    print(f"{'Bullet':<10} {'Position':<15} {'Preview (40 chars)':<42} {iter_header}")
    print("-" * 80)

    for key, entry in log_dict.items():
        pos     = f"{entry['section']} #{entry['bullet_index']+1}"
        preview = entry["bullet_text"][:40].replace("\n", " ")
        cols    = [_fmt_ratio(r) for r in entry["ratio"]]
        while len(cols) < max_iters:
            cols.append("       ")
        print(f"{key:<10} {pos:<15} {preview:<42} {'  '.join(cols)}")

    if api_calls:
        print(f"\n{'─'*80}")
        print(f"API Rewrites ({len(api_calls)})")
        print(f"{'─'*80}")
        for rec in api_calls:
            pos = f"{rec['section']} #{rec['bullet_index']+1}"
            ratio_hist = " → ".join(_fmt_ratio(r, False) for r in rec["ratios"])
            print(f"\n  {rec['key']} [{pos}]")
            print(f"  {rec['direction'].capitalize()} {rec['delta_words']} words  |  ratios: {ratio_hist}")
            print(f"  Before : {rec['original']}")
            print(f"  After  : {rec['rewritten']}")

    if bank_replacements:
        print(f"\n{'─'*80}")
        print(f"Bank Replacements ({len(bank_replacements)})")
        print(f"{'─'*80}")
        for rec in bank_replacements:
            pos = f"{rec['section']} #{rec['bullet_index']+1}"
            print(f"\n  {rec['key']} [{pos}]")
            print(f"  LLM bullet  : {rec['llm_bullet']}")
            print(f"  Bank bullet : {rec['bank_bullet']}")

    still = [(k, e) for k, e in log_dict.items()
             if e["ratio"] and not is_valid_ratio(e["ratio"][-1])]
    if still:
        print(f"\n{'─'*80}")
        print(f"Still Flagged ({len(still)})")
        print(f"{'─'*80}")
        for key, entry in still:
            pos = f"{entry['section']} #{entry['bullet_index']+1}"
            print(f"\n  {key} [{pos}]  ratio={_fmt_ratio(entry['ratio'][-1])}")
            print(f"  Current  : {entry['bullet_text']}")


def print_phase2_report(removed: list[dict]) -> None:
    if not removed:
        return
    print("\n" + "=" * 80)
    print("PHASE 2 REPORT — Page Overflow Trimming")
    print("=" * 80)
    for i, rec in enumerate(removed, 1):
        pos = f"{rec['section']} #{rec['bullet_index']+1}"
        print(f"\n  Removed #{i}: [{pos}]  relevance={rec['relevance']:.3f}")
        print(f"  Bullet : {rec['bullet_text']}")


# ---------------------------------------------------------------------------
# Markdown report file
# ---------------------------------------------------------------------------

def save_validation_report(
    output_dir:        Path,
    log_dict:          dict[str, dict],
    api_calls:         list[dict],
    bank_replacements: list[dict],
    removed:           list[dict],
    bank:              dict,
) -> Path:
    """Write validation_report.md to output_dir and return its path."""
    lines: list[str] = []
    bank_index = _build_bank_index(bank)

    # ------------------------------------------------------------------ Phase 1
    lines.append("# Validation Report\n")
    lines.append("## Phase 1 — Bullet Length Validation\n")

    if log_dict:
        max_iters = max((len(e["ratio"]) for e in log_dict.values()), default=1)

        # Table header
        ratio_cols = " | ".join(f"ratio_API_{i}" for i in range(max_iters))
        lines.append(f"| Bullet # | Position | Latest preview | {ratio_cols} |")
        lines.append("|" + "---|" * (3 + max_iters))

        for seq, (key, entry) in enumerate(log_dict.items(), 1):
            pos     = f"{entry['section']} #{entry['bullet_index']+1}"
            preview = entry["bullet_text"][:45].replace("|", "\\|") + "…"
            ratios  = entry["ratio"]

            ratio_cells = []
            for r in ratios:
                cell = f"{r:.3f}"
                if not is_valid_ratio(r):
                    cell = f"**{cell} ⚠**"
                ratio_cells.append(cell)
            # Pad empty cells if fewer iterations than max
            while len(ratio_cells) < max_iters:
                ratio_cells.append("")

            ratio_str = " | ".join(ratio_cells)
            lines.append(f"| {seq} | {pos} | {preview} | {ratio_str} |")

        lines.append("")

    else:
        lines.append("_No bullet ratio data (Phase 1 was skipped)._\n")

    # API rewrites
    if api_calls:
        lines.append(f"### API Rewrites ({len(api_calls)})\n")
        for rec in api_calls:
            pos        = f"{rec['section']} #{rec['bullet_index']+1}"
            ratio_hist = " → ".join(f"{r:.3f}" for r in rec["ratios"])
            lines.append(f"**{rec['key']}** `[{pos}]`  "
                         f"{rec['direction'].capitalize()} {rec['delta_words']} words  "
                         f"| ratios: {ratio_hist}\n")
            lines.append(f"- **Before:** {rec['original']}")
            lines.append(f"- **After:** {rec['rewritten']}\n")

    # Bank replacements
    if bank_replacements:
        lines.append(f"### Bank Replacements ({len(bank_replacements)})\n")
        for rec in bank_replacements:
            pos = f"{rec['section']} #{rec['bullet_index']+1}"
            lines.append(f"**{rec['key']}** `[{pos}]`\n")
            lines.append(f"- **LLM bullet:** {rec['llm_bullet']}")
            lines.append(f"- **Bank bullet:** {rec['bank_bullet']}\n")

    # Still flagged
    still = [(k, e) for k, e in log_dict.items()
             if e["ratio"] and not is_valid_ratio(e["ratio"][-1])]
    if still:
        lines.append(f"### Still Flagged After All Corrections ({len(still)})\n")
        for key, entry in still:
            pos   = f"{entry['section']} #{entry['bullet_index']+1}"
            ratio = entry["ratio"][-1]
            lines.append(f"**{key}** `[{pos}]` — ratio: **{ratio:.3f} ⚠**\n")
            lines.append(f"- **Current bullet:** {entry['bullet_text']}")
            # Show all original bank bullets for this section
            orig = bank_index.get(entry["section"], [])
            if orig:
                lines.append(f"- **Bank originals for `{entry['section']}`:**")
                for ob in orig:
                    lines.append(f"  - {ob}")
            lines.append("")

    # ------------------------------------------------------------------ Phase 2
    lines.append("---\n")
    lines.append("## Phase 2 — Page Overflow Trimming\n")

    if removed:
        lines.append("| # | Position | Relevance | Bullet |")
        lines.append("|---|----------|-----------|--------|")
        for i, rec in enumerate(removed, 1):
            pos     = f"{rec['section']} #{rec['bullet_index']+1}"
            rel     = f"{rec['relevance']:.3f}"
            preview = rec["bullet_text"].replace("|", "\\|")
            lines.append(f"| {i} | {pos} | {rel} | {preview} |")
        lines.append("")
    else:
        lines.append("_Resume fits within one page — no bullets removed._\n")

    report_path = output_dir / "validation_report.md"
    report_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"   Saved: {report_path}")
    return report_path


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Validate bullet ratios and page overflow for a tailored resume."
    )
    parser.add_argument(
        "output_dir",
        help="Output directory containing .tex, .log, and llm_raw JSON",
    )
    parser.add_argument(
        "--max-loops", type=int, default=1,
        help="Max Phase 1 API correction loops (default: 1)",
    )
    parser.add_argument("--phase1-only", action="store_true")
    parser.add_argument("--phase2-only", action="store_true")
    args = parser.parse_args()

    output_dir = Path(args.output_dir).resolve()
    if not output_dir.exists():
        print(f"[ERROR]  Directory not found: {output_dir}")
        sys.exit(1)

    llm_raw_path = _find_llm_raw(output_dir)
    if not llm_raw_path:
        print("[ERROR]  No llm_raw JSON found in output directory.")
        sys.exit(1)

    with open(llm_raw_path, encoding="utf-8") as f:
        tailored: dict = json.load(f)

    data_dir = ROOT / "data"
    with open(data_dir / "profile.json", encoding="utf-8") as f:
        profile: dict = json.load(f)
    with open(data_dir / "experience_bank.json", encoding="utf-8") as f:
        bank: dict = json.load(f)

    # JD analysis is passed directly when called from resume_tailor.py.
    # When running standalone the dict stays empty; Phase 2 relevance scores will be 0.
    jd_analysis: dict = {}

    tailored = run_validation(
        output_dir   = output_dir,
        tailored     = tailored,
        profile      = profile,
        bank         = bank,
        jd_analysis  = jd_analysis,
        max_loops    = args.max_loops,
        skip_phase1  = args.phase2_only,
        skip_phase2  = args.phase1_only,
    )

    # Persist updated tailored dict
    llm_raw_path.write_text(
        json.dumps(tailored, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print("\n[DONE]")


if __name__ == "__main__":
    main()

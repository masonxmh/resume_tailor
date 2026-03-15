"""scripts/bank_filter.py

Pre-filters experience_bank before sending to the LLM.

  Work experience — keeps TOP_K_WORK most recent entries (recency sort).
  Projects        — keeps TOP_K_PROJECTS entries most relevant to the JD
                    (cosine similarity via fastembed BAAI/bge-small-en-v1.5).

Storage layout:
    data/vector_store/
        embeddings.npy   — float32 numpy array (n_projects × embed_dim)
        metadata.json    — [{"id": ..., "project_name": ...}]
        bank_hash.txt    — MD5 of experience_bank.json (cache key)

Public API:
    filter_bank(bank, jd_analysis) -> dict
        Returns a filtered copy of bank. Falls back gracefully on error.
"""

import hashlib
import json
import sys
from pathlib import Path

import numpy as np

from settings import TOP_K_PROJECTS, TOP_K_WORK

ROOT       = Path(__file__).parent.parent
VECTOR_DIR = ROOT / "data" / "vector_store"
_EMBED_MODEL = "BAAI/bge-small-en-v1.5"

# Module-level singleton — loaded once, reused across calls
_model = None


def _get_model():
    global _model
    if _model is None:
        try:
            from fastembed import TextEmbedding
            print(f"   Loading embedding model ({_EMBED_MODEL})...")
            _model = TextEmbedding(_EMBED_MODEL)
        except ImportError:
            print("   [WARNING] fastembed not installed. Run: pip install fastembed")
            return None
    return _model


def _embed_batch(texts: list[str]) -> np.ndarray:
    """Embed a list of texts and return a float32 numpy array (n × dim)."""
    model = _get_model()
    if model is None:
        return None
    vecs = list(model.embed(texts))
    return np.array(vecs, dtype=np.float32)


# ---------------------------------------------------------------------------
# Hash — cache invalidation
# ---------------------------------------------------------------------------

def _bank_hash(bank: dict) -> str:
    return hashlib.md5(
        json.dumps(bank, sort_keys=True).encode()
    ).hexdigest()


def _needs_rebuild(bank: dict) -> bool:
    hash_file  = VECTOR_DIR / "bank_hash.txt"
    embed_file = VECTOR_DIR / "embeddings.npy"
    if not embed_file.exists() or not hash_file.exists():
        return True
    return hash_file.read_text(encoding="utf-8").strip() != _bank_hash(bank)


# ---------------------------------------------------------------------------
# Text builder
# ---------------------------------------------------------------------------

def _project_text(proj: dict) -> str:
    """Concatenate project fields into a single searchable string."""
    parts = [
        proj.get("project_name", ""),
        " ".join(proj.get("tags", [])),
        " ".join(proj.get("bullets", [])),
    ]
    return " ".join(p for p in parts if p)


def _jd_query_text(jd_analysis: dict) -> str:
    """Build query string from the most signal-rich JD analysis fields."""
    parts = (
        jd_analysis.get("ats_keywords", [])
        + jd_analysis.get("must_have", [])
        + jd_analysis.get("responsibilities", [])
    )
    return " ".join(parts)


# ---------------------------------------------------------------------------
# Build / load store
# ---------------------------------------------------------------------------

def _build_store(bank: dict) -> bool:
    """Embed all projects and persist vectors + metadata to disk.
    Returns True on success, False on failure.
    """
    projects = bank.get("projects", [])
    print(f"   Building vector store ({len(projects)} projects)...")

    texts = [_project_text(p) for p in projects]
    vectors = _embed_batch(texts)
    if vectors is None:
        return False

    VECTOR_DIR.mkdir(parents=True, exist_ok=True)

    np.save(str(VECTOR_DIR / "embeddings.npy"), vectors)
    metadata = [
        {"id": p.get("id", ""), "project_name": p.get("project_name", "")}
        for p in projects
    ]
    (VECTOR_DIR / "metadata.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (VECTOR_DIR / "bank_hash.txt").write_text(
        _bank_hash(bank), encoding="utf-8"
    )
    print(f"   Vector store saved: {VECTOR_DIR}")
    return True


def _load_store() -> tuple[np.ndarray, list[dict]]:
    vectors  = np.load(str(VECTOR_DIR / "embeddings.npy"))
    metadata = json.loads((VECTOR_DIR / "metadata.json").read_text(encoding="utf-8"))
    return vectors, metadata


# ---------------------------------------------------------------------------
# Cosine similarity search
# ---------------------------------------------------------------------------

def _cosine_scores(query_vec: np.ndarray, store_vecs: np.ndarray) -> np.ndarray:
    q      = query_vec / (np.linalg.norm(query_vec) + 1e-10)
    norms  = np.linalg.norm(store_vecs, axis=1, keepdims=True) + 1e-10
    normed = store_vecs / norms
    return normed @ q


# ---------------------------------------------------------------------------
# Work experience filter (recency-based)
# ---------------------------------------------------------------------------

_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}

def _parse_end_date(entry: dict) -> tuple[int, int]:
    """Return (year, month) for sorting; 'Present' sorts highest."""
    s = entry.get("end_date", "").strip()
    if not s or s.lower() == "present":
        return (9999, 12)
    parts = s.split()
    if len(parts) == 2:
        month = _MONTHS.get(parts[0].lower()[:3], 1)
        try:
            return (int(parts[1]), month)
        except ValueError:
            pass
    return (0, 0)


def _filter_work(bank: dict) -> dict:
    """Return a copy of bank with work_experience trimmed to TOP_K_WORK (most recent first)."""
    work = bank.get("work_experience", [])
    if len(work) <= TOP_K_WORK:
        return bank
    sorted_work = sorted(work, key=_parse_end_date, reverse=True)
    kept = sorted_work[:TOP_K_WORK]
    kept_ids = {e.get("id") for e in kept}
    print(f"   Work pre-filter — top {TOP_K_WORK} of {len(work)} (by recency):")
    for e in sorted_work:
        marker = "+" if e.get("id") in kept_ids else "x"
        print(f"     {marker}  {e.get('end_date', '?'):>12}  {e.get('title', '')} @ {e.get('company', '')}")
    filtered = dict(bank)
    filtered["work_experience"] = kept
    return filtered


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def filter_bank(bank: dict, jd_analysis: dict) -> dict:
    """Return a copy of bank with work and projects pre-filtered.

    Work experience: keeps TOP_K_WORK most recent entries.
    Projects: keeps TOP_K_PROJECTS entries most relevant to the JD (cosine
              similarity via fastembed embeddings).

    Falls back gracefully if fastembed is unavailable or any error occurs.
    """
    bank = _filter_work(bank)

    projects = bank.get("projects", [])
    if len(projects) <= TOP_K_PROJECTS:
        return bank

    try:
        if _needs_rebuild(bank):
            ok = _build_store(bank)
            if not ok:
                return bank

        vectors, metadata = _load_store()

        query_vec = _embed_batch([_jd_query_text(jd_analysis)])
        if query_vec is None:
            return bank
        query_vec = query_vec[0]

        scores    = _cosine_scores(query_vec, vectors)
        top_idx   = np.argsort(scores)[::-1][:TOP_K_PROJECTS]
        top_ids   = {metadata[i]["id"] for i in top_idx}

        print(f"   Project pre-filter — top {TOP_K_PROJECTS} of {len(projects)}:")
        for i, m in enumerate(metadata):
            marker = "+" if m["id"] in top_ids else "x"
            print(f"     {marker} [{scores[i]:.3f}]  {m['project_name']}")

        filtered = dict(bank)
        filtered["projects"] = [p for p in projects if p.get("id") in top_ids]
        return filtered

    except Exception as e:
        print(f"   [WARNING] Vector pre-filter failed ({e}) — using full bank.")
        return bank


# Backward-compat alias
filter_projects = filter_bank

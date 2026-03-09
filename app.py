"""
app.py — Streamlit UI for Resume Tailor (Part 1: Resume Import & Profile Management)

Run:
    streamlit run app.py
"""

import io
import sys
import json
import tempfile
import contextlib
from pathlib import Path

import streamlit as st

# ── Local imports (reuse all logic from resume_extractor.py) ──────────────────
sys.path.insert(0, str(Path(__file__).parent))
from resume_extractor import (
    extract_text,
    process_text,
    load_json,
    save_json,
    PROFILE_F,
    EXPERIENCE_F,
    EMPTY_PROFILE,
    EMPTY_EXPERIENCE,
    EMPTY_SKILLS,
)
from settings import get_api_key, get_model

# ── Page config ───────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Resume Tailor",
    page_icon="📄",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Helpers ───────────────────────────────────────────────────────────────────
def capture_process_text(text: str) -> tuple[dict | None, str]:
    """Run process_text() and capture all print() output as a string."""
    buf = io.StringIO()
    error = None
    with contextlib.redirect_stdout(buf):
        try:
            process_text(text)
        except Exception as e:
            error = e
    log = buf.getvalue()
    return error, log


def load_profile() -> dict:
    return load_json(PROFILE_F, EMPTY_PROFILE)


def load_bank() -> dict:
    return load_json(EXPERIENCE_F, EMPTY_EXPERIENCE)


# ── Sidebar ───────────────────────────────────────────────────────────────────
with st.sidebar:
    st.title("📄 Resume Tailor")
    st.caption("Part 1 — Profile Builder")
    st.divider()

    profile = load_profile()
    bank = load_bank()
    name = profile.get("full_name") or "No name yet"
    email = profile.get("email") or ""
    st.markdown(f"**{name}**")
    if email:
        st.caption(email)

    st.divider()
    n_work = len(bank.get("work_experience", []))
    n_proj = len(bank.get("projects", []))
    col1, col2 = st.columns(2)
    col1.metric("Work", n_work)
    col2.metric("Projects", n_proj)

    st.divider()
    st.caption("Navigation")
    page = st.radio(
        "Go to",
        ["Import Resume", "View Profile", "View Experience", "Edit Profile", "Settings"],
        label_visibility="collapsed",
    )


# ══════════════════════════════════════════════════════════════════════════════
#  PAGE 1 — Import Resume
# ══════════════════════════════════════════════════════════════════════════════
if page == "Import Resume":
    st.header("Import Resume")
    st.write("Upload a file **or** paste your resume text. Claude will parse it and merge it into your profile.")

    tab_file, tab_paste = st.tabs(["📁 Upload File", "📋 Paste Text"])

    # ── File upload ──────────────────────────────────────────────────────────
    with tab_file:
        uploaded = st.file_uploader(
            "Supported formats: PDF, DOCX, TEX, TXT",
            type=["pdf", "docx", "doc", "tex", "txt", "md"],
        )

        if uploaded:
            st.info(f"File ready: **{uploaded.name}** ({uploaded.size:,} bytes)")
            if st.button("Extract & Parse", key="btn_file", type="primary"):
                with st.spinner("Extracting text from file..."):
                    suffix = Path(uploaded.name).suffix
                    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                        tmp.write(uploaded.read())
                        tmp_path = tmp.name
                    try:
                        raw_text = extract_text(tmp_path)
                    except Exception as e:
                        st.error(f"Text extraction failed: {e}")
                        raw_text = None
                    finally:
                        Path(tmp_path).unlink(missing_ok=True)

                if raw_text:
                    st.success(f"Extracted {len(raw_text):,} characters.")
                    with st.expander("Preview extracted text (first 1000 chars)"):
                        st.text(raw_text[:1000] + ("…" if len(raw_text) > 1000 else ""))

                    with st.spinner("Sending to Claude API... this may take 10–30 seconds."):
                        error, log = capture_process_text(raw_text)

                    if error:
                        st.error(f"Processing error: {error}")
                    else:
                        st.success("Resume parsed and merged into your profile!")
                        st.rerun()

                    with st.expander("Processing log"):
                        st.code(log, language=None)

    # ── Paste text ───────────────────────────────────────────────────────────
    with tab_paste:
        pasted = st.text_area(
            "Paste your resume text here",
            height=400,
            placeholder="Paste the full text of your resume...",
        )

        if st.button("Parse Pasted Text", key="btn_paste", type="primary", disabled=not pasted.strip()):
            with st.spinner("Sending to Claude API... this may take 10–30 seconds."):
                error, log = capture_process_text(pasted.strip())

            if error:
                st.error(f"Processing error: {error}")
            else:
                st.success("Resume parsed and merged into your profile!")
                st.rerun()

            with st.expander("Processing log"):
                st.code(log, language=None)


# ══════════════════════════════════════════════════════════════════════════════
#  PAGE 2 — View Profile
# ══════════════════════════════════════════════════════════════════════════════
elif page == "View Profile":
    st.header("Personal Profile")
    profile = load_profile()

    # Basic info
    st.subheader("Basic Info")
    basic_fields = [
        ("full_name", "Name"), ("email", "Email"), ("phone", "Phone"),
        ("address", "Address"), ("linkedin", "LinkedIn"), ("github", "GitHub"),
        ("personal_website", "Website"), ("visa_status", "Visa Status"),
        ("citizenship", "Citizenship"),
    ]
    cols = st.columns(2)
    for i, (key, label) in enumerate(basic_fields):
        val = profile.get(key, "")
        if val:
            cols[i % 2].markdown(f"**{label}:** {val}")

    if profile.get("summary"):
        st.subheader("Summary")
        st.write(profile["summary"])

    # Skills
    st.subheader("Skills")
    skills = profile.get("skills", {})
    if isinstance(skills, dict):
        skill_cols = st.columns(2)
        col_idx = 0
        for cat, items in skills.items():
            if items:
                with skill_cols[col_idx % 2]:
                    st.markdown(f"**{cat}**")
                    st.write(", ".join(items))
                col_idx += 1
    elif isinstance(skills, list) and skills:
        st.write(", ".join(skills))
    else:
        st.caption("No skills recorded yet.")

    # Education
    st.subheader("Education")
    edu_list = profile.get("education", [])
    if edu_list:
        for edu in edu_list:
            deg = edu.get("degree", "")
            field = edu.get("field", "")
            inst = edu.get("institution", "")
            dates = f"{edu.get('start_date', '')}–{edu.get('end_date', '')}"
            st.markdown(f"- **{deg}** in {field} — {inst} *({dates})*")
    else:
        st.caption("No education recorded yet.")

    # Certificates / domains / roles
    for key, label in [("certificates", "Certificates"), ("technical_domains", "Technical Domains"), ("preferred_roles", "Preferred Roles")]:
        items = profile.get(key, [])
        if items:
            st.subheader(label)
            st.write(", ".join(items))

    st.divider()
    with st.expander("Raw JSON"):
        st.json(profile)


# ══════════════════════════════════════════════════════════════════════════════
#  PAGE 3 — View Experience Bank
# ══════════════════════════════════════════════════════════════════════════════
elif page == "View Experience":
    st.header("Experience Bank")
    bank = load_bank()

    # Work Experience
    work = bank.get("work_experience", [])
    st.subheader(f"Work Experience ({len(work)})")
    if work:
        for entry in work:
            title = entry.get("title", "Untitled")
            company = entry.get("company", "")
            dates = f"{entry.get('start_date', '')} – {entry.get('end_date', 'Present')}"
            label = f"**{title}** @ {company}  |  {dates}  `{entry.get('id','')}`"
            with st.expander(label):
                if entry.get("location"):
                    st.caption(entry["location"])
                achievements = entry.get("achievements", [])
                if achievements:
                    for ach in achievements:
                        st.markdown(f"- {ach}")
                skills = entry.get("skills", [])
                if skills:
                    st.markdown(f"**Skills:** {', '.join(skills)}")
    else:
        st.caption("No work experience recorded yet.")

    st.divider()

    # Projects
    projects = bank.get("projects", [])
    st.subheader(f"Projects ({len(projects)})")
    if projects:
        for entry in projects:
            name = entry.get("project_name", "Unnamed")
            dates = f"{entry.get('start_date', '')} – {entry.get('end_date', '')}"
            label = f"**{name}**  |  {dates}  `{entry.get('id','')}`"
            with st.expander(label):
                if entry.get("description"):
                    st.write(entry["description"])
                achievements = entry.get("achievements", [])
                if achievements:
                    for ach in achievements:
                        st.markdown(f"- {ach}")
                skills = entry.get("skills", [])
                if skills:
                    st.markdown(f"**Skills:** {', '.join(skills)}")
                if entry.get("url"):
                    st.markdown(f"[Project Link]({entry['url']})")
    else:
        st.caption("No projects recorded yet.")

    st.divider()
    with st.expander("Raw JSON"):
        st.json(bank)


# ══════════════════════════════════════════════════════════════════════════════
#  PAGE 4 — Edit Profile
# ══════════════════════════════════════════════════════════════════════════════
elif page == "Edit Profile":
    st.header("Edit Personal Profile")
    profile = load_profile()
    profile.setdefault("certificates", [])
    profile.setdefault("skills", {cat: [] for cat in EMPTY_SKILLS})
    changed = False

    # Basic info form
    with st.expander("Basic Info", expanded=True):
        with st.form("basic_info_form"):
            basic_fields = [
                ("full_name", "Full Name"), ("email", "Email"), ("phone", "Phone"),
                ("address", "Address"), ("linkedin", "LinkedIn URL"), ("github", "GitHub URL"),
                ("personal_website", "Personal Website"), ("visa_status", "Visa Status"),
                ("citizenship", "Citizenship"),
            ]
            cols = st.columns(2)
            new_vals = {}
            for i, (key, label) in enumerate(basic_fields):
                new_vals[key] = cols[i % 2].text_input(label, value=profile.get(key, ""))
            new_summary = st.text_area("Summary", value=profile.get("summary", ""), height=100)
            new_vals["summary"] = new_summary

            if st.form_submit_button("Save Basic Info", type="primary"):
                for key, val in new_vals.items():
                    if val != profile.get(key, ""):
                        profile[key] = val
                        changed = True
                if changed:
                    save_json(PROFILE_F, profile)
                    st.success("Basic info saved.")
                    st.rerun()
                else:
                    st.info("No changes detected.")

    # Skills editor
    with st.expander("Skills"):
        skills = profile.get("skills", {cat: [] for cat in EMPTY_SKILLS})
        cat_choice = st.selectbox("Category", list(EMPTY_SKILLS.keys()), key="skill_cat")
        cat_skills = skills.get(cat_choice, [])

        col_add, col_remove = st.columns(2)
        with col_add:
            new_skill = st.text_input("Add skill", key="new_skill_input")
            if st.button("Add", key="add_skill_btn"):
                if new_skill.strip() and new_skill.strip() not in cat_skills:
                    cat_skills.append(new_skill.strip())
                    skills[cat_choice] = cat_skills
                    profile["skills"] = skills
                    save_json(PROFILE_F, profile)
                    st.success(f"Added '{new_skill.strip()}' to {cat_choice}.")
                    st.rerun()
                elif new_skill.strip() in cat_skills:
                    st.warning("Already exists.")

        with col_remove:
            if cat_skills:
                to_remove = st.selectbox("Remove skill", [""] + cat_skills, key="remove_skill_sel")
                if st.button("Remove", key="remove_skill_btn") and to_remove:
                    cat_skills.remove(to_remove)
                    skills[cat_choice] = cat_skills
                    profile["skills"] = skills
                    save_json(PROFILE_F, profile)
                    st.success(f"Removed '{to_remove}'.")
                    st.rerun()
            else:
                st.caption("No skills in this category.")

        st.write(f"**Current [{cat_choice}]:** {', '.join(cat_skills) if cat_skills else '(none)'}")

    # Education editor
    with st.expander("Education"):
        edu_list = profile.setdefault("education", [])
        if edu_list:
            for i, edu in enumerate(edu_list):
                col_info, col_del = st.columns([5, 1])
                col_info.markdown(
                    f"**{edu.get('degree','')}** in {edu.get('field','')} — "
                    f"{edu.get('institution','')} *({edu.get('start_date','')}–{edu.get('end_date','')})*"
                )
                if col_del.button("Remove", key=f"del_edu_{i}"):
                    edu_list.pop(i)
                    profile["education"] = edu_list
                    save_json(PROFILE_F, profile)
                    st.rerun()
        else:
            st.caption("No education entries yet.")

        st.markdown("**Add new education entry:**")
        with st.form("add_edu_form"):
            e_cols = st.columns(2)
            e_degree = e_cols[0].text_input("Degree (e.g. Bachelor of Science)")
            e_field = e_cols[1].text_input("Field of Study")
            e_inst = e_cols[0].text_input("Institution")
            e_loc = e_cols[1].text_input("Location")
            e_start = e_cols[0].text_input("Start Date (e.g. Aug 2020)")
            e_end = e_cols[1].text_input("End Date (e.g. May 2024)")
            if st.form_submit_button("Add Education"):
                new_edu = {
                    "degree": e_degree, "field": e_field,
                    "institution": e_inst, "location": e_loc,
                    "start_date": e_start, "end_date": e_end,
                }
                inst_l, deg_l, fld_l = e_inst.lower(), e_degree.lower(), e_field.lower()
                already = any(
                    e.get("institution", "").lower() == inst_l
                    and e.get("degree", "").lower() == deg_l
                    and e.get("field", "").lower() == fld_l
                    for e in edu_list
                )
                if already:
                    st.warning("This education entry already exists.")
                elif e_degree or e_inst:
                    edu_list.append(new_edu)
                    profile["education"] = edu_list
                    save_json(PROFILE_F, profile)
                    st.success("Education entry added.")
                    st.rerun()

    # Certificates / Domains / Roles list editors
    for field_key, field_label in [
        ("certificates", "Certificates"),
        ("technical_domains", "Technical Domains"),
        ("preferred_roles", "Preferred Roles"),
    ]:
        with st.expander(field_label):
            lst = profile.setdefault(field_key, [])
            if lst:
                for i, item in enumerate(lst):
                    c1, c2 = st.columns([5, 1])
                    c1.write(item)
                    if c2.button("Remove", key=f"del_{field_key}_{i}"):
                        lst.pop(i)
                        profile[field_key] = lst
                        save_json(PROFILE_F, profile)
                        st.rerun()
            else:
                st.caption(f"No {field_label.lower()} yet.")

            new_item = st.text_input(f"Add {field_label.rstrip('s')}", key=f"add_{field_key}_input")
            if st.button(f"Add", key=f"add_{field_key}_btn"):
                if new_item.strip() and new_item.strip() not in lst:
                    lst.append(new_item.strip())
                    profile[field_key] = lst
                    save_json(PROFILE_F, profile)
                    st.rerun()
                elif new_item.strip() in lst:
                    st.warning("Already exists.")


# ══════════════════════════════════════════════════════════════════════════════
#  PAGE 5 — Settings
# ══════════════════════════════════════════════════════════════════════════════
elif page == "Settings":
    st.header("Settings")

    # API key status
    st.subheader("API Configuration")
    try:
        key = get_api_key()
        masked = key[:8] + "..." + key[-4:]
        st.success(f"API key loaded: `{masked}`")
    except ValueError as e:
        st.error(str(e))

    model = get_model()
    st.info(f"Model: `{model}`")
    st.caption("To change: set `ANTHROPIC_API_KEY` or `CLAUDE_MODEL` in your `.env` file or environment.")

    st.divider()

    # Reset DB
    st.subheader("Reset Database")
    st.warning("This will permanently delete all stored profile and experience data.")
    confirm = st.text_input("Type **reset** to confirm", key="reset_confirm")
    if st.button("Reset Database", type="primary", disabled=(confirm != "reset")):
        save_json(PROFILE_F, dict(EMPTY_PROFILE))
        save_json(EXPERIENCE_F, dict(EMPTY_EXPERIENCE))
        st.success("Database reset. All data cleared.")
        st.rerun()

    st.divider()
    st.subheader("Data Files")
    st.code(f"Profile:    {PROFILE_F}\nExperience: {EXPERIENCE_F}", language=None)

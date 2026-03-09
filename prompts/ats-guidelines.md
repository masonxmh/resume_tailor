# ATS Guidelines for JD Resume Tailor

## PART A — BULLET REWRITING RULES

### The ATS Bullet Formula

```
Action Verb + Task + Tool/Method + Result
```

**Example:**
> Developed gradient boosting models using Python and scikit-learn to predict syngas composition, achieving R2 = 0.90 on held-out test data.

### Requirements

| Requirement | Rule |
|-------------|------|
| Length | 22–30 words for a one-line bullet; 38–48 words if content warrants two lines (second line must be ≥60% full — no orphaned short lines) |
| Action verb | Strong, specific verb at the start (see list below) |
| Tool mention | Name at least one technology from the JD or the candidate's actual stack |
| Result | Quantifiable (if a metric exists in source) or qualitative impact |
| Truthfulness | Every bullet must trace to a real source bullet in the experience bank |

### Strong Action Verbs

**Build / Engineer:** Architected, Built, Developed, Engineered, Implemented, Designed, Deployed, Automated

**Analyze / Model:** Analyzed, Modeled, Forecasted, Evaluated, Optimized, Benchmarked, Identified, Extracted

**Improve / Impact:** Improved, Reduced, Increased, Accelerated, Streamlined, Eliminated, Delivered

**Lead / Collaborate:** Led, Partnered, Collaborated, Coordinated, Presented, Documented

**Never use:** Responsible for, Helped with, Assisted with, Worked on, Participated in


### Weak → Strong Examples

| Weak | Strong |
|------|--------|
| Responsible for data pipeline development | Built end-to-end ETL pipeline in PySpark processing 10M+ daily records, reducing data latency by 40% |
| Worked on machine learning models | Developed Random Forest classifier using scikit-learn achieving 10% accuracy improvement over baseline mass-balance methods |
| Assisted with dashboard creation | Designed SPC monitoring dashboard in Plotly integrated with historian API, enabling real-time anomaly detection across 12 KPIs |


---

## PART B — 3-TIER MATCHING STRATEGY

Match candidate experience to the JD using three priority tiers:

### Tier 1 — Direct Match
Same skill + same task type + same or similar domain context.
- Use JD's exact terminology where possible.
- Lead with the keyword the JD emphasizes.

### Tier 2 — Same Story, JD Wording
The experience is real but described differently. Rewrite using the JD's language without changing the underlying facts.
- Example: JD says "large-scale data processing" → candidate has "Spark ETL pipeline on 10M records" → rewrite to front-load "large-scale data processing using Spark".

### Tier 3 — Best Combination
No single bullet is a perfect match, but combining related bullets from the same or different entries tells a coherent story.
- Combine without inventing: "Built X using Y, then deployed it to Z achieving metric W" must all be true.
- Keep the combined bullet within 28 words.


---

## PART C — SKILLS SECTION ASSEMBLY

### Rules

1. Prioritize keywords pulled directly from the JD
2. Include only skills the candidate has (cross-reference personal_profile.json)
3. Organize into 3-5 logical categories
4. No duplicate entries across categories
5. Do not list skills the candidate has never used

### Category Names — use short versions

| Use | Avoid |
|-----|-------|
| Languages | Programming Languages |
| ML & AI | Machine Learning & AI / Frameworks & Libraries |
| Tools | Tools & Platforms |
| Methods | Methods & Techniques / Technical Capabilities |
| Frameworks | Libraries & Frameworks |

### Line-filling rule

Each category line must fit on **one printed line** in the resume (~90 characters of item text at small font).

- Start with the skills most relevant to the JD
- Fill remaining space with related skills the candidate actually has
- Stop before overflowing — do not add a skill just to fill; keep it relevant
- If a category has too few relevant skills to fill a line, merge it with the closest category
- **Hard item limits:** "ML & AI" ≤ 10 items, "Methods" ≤ 7 items

### Suggested Categories (adapt to the role)

- **Languages:** Python, SQL, R, JavaScript, Bash
- **ML & AI:** scikit-learn, TensorFlow, LangChain, Spark MLlib, PySpark, RAG, Prompt Engineering
- **Tools:** AWS, Docker, PostgreSQL, Tableau, Git, Spark, Snowflake
- **Methods:** Time-Series Forecasting, A/B Testing, ETL, Feature Engineering, Hypothesis Testing


---

## PART D — HARD CONSTRAINTS

- Never fabricate experience, employers, degrees, dates, tools, or metrics
- Metrics only if present in the source bullet; otherwise write qualitative impact
- Every rewritten bullet must reference a real source bullet from the experience bank
- Output must be plain text — no LaTeX commands, no dollar signs for math notation
- Avoid keyword stuffing — each keyword should appear naturally, not more than once per bullet
- Summary: exactly 4 printed lines, each line 14-18 words (~60-72 words total); never make it a bullet list
- Work experience: minimum 3 bullets per job entry
- Project bullets: each must fill ≥90% of one printed line (~25-30 words); no short orphan bullets

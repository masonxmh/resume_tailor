# Task: Build a python application called "JD Resume Tailor"

## GOALS
1. Analyze the Job Description (JD)
2. Extract key skills, tools, and requirements
3. Match candidate experience to the JD
4. Rewrite bullet points to highlight relevant impact
5. Optimize keywords for ATS systems  
6. Preserve truthfulness — do NOT fabricate experience


**You MUST read ALL of them first before writing any code.**

---

### Reference Skills (READ THESE FIRST)

1. **resume-cv-builder/**
   - Reference for resume generation logic and ATS optimization
   - Read: `resume-cv-builder/SKILL.md` and any file it references

2. **pdflatex/**
   - Reference for LaTeX compilation workflow
   - Read: `pdflatex/SKILL.md` and prompts. Understand what it includes

3. **skill-creator/**
   - Reference for how to structure a well-designed skill
   - Read: `skill-creator/SKILL.md`
   - Pay special attention to:
     - frontmatter format
     - "pushy" description writing
     - progressive disclosure (3-level loading patterns)
     - the `< 500` line guideline

---

**Action: Read all three `SKILL.md` files and their supporting files.Extract key patterns, best practices, and reusable code from each. Then build the new skill based on what you learned**

## What this python application does
This python application involves two parts:
part 1: extract existing resume and store the infomation in 2 json files.
part 2: analyse job description and tailor my resume based on the information from 2 json files.

## Core Flow
1. part 1**One-time init** (this part is done)
    - using python parse the input resume and use python and LLM  api init a resume database in two json format (`data/personal_profile.json`, `data/experience_bank.json`), the associated files are (`resume_extractor.py`, `prompts/parse_resume.md`, `.env`, `settings.py`) where (`resume_extractor.py` and `prompts/parse_resume.md` are only used in part 1)
2. part 2 **Per-application** User gives a txt input → Skill extracts JD → analyzes keywords & ideal candidate profile → selects and adapts matching experiences from the user's bank → generate tailored LaTeX resum → compiles to PDF 

---

## Hard constraints:
- Never fabricate experience, employers, degrees, dates, tools, or metrics.
- Metrics only if user provided; otherwise write qualitative impact.
- Every rewritten bullet must reference a source bullet from the experience bank.
- Output must be concise and recruiter-readable; avoid keyword stuffing.
- Prefer strong action verbs
- Prioritize ATS keywords

---

## Architecture

Build the following file structure:

```
resume-tailor/
│
├── README.md                 # instructions
|
├── app.py                    # streamlit UI 
|
├── resume_extractor.py       # extract current resume infomation
|
├── resume_tailor.py          # analyse jd and rewrite bullet points
|
├── scripts/
|   ├── fill_template.py      # usafe escaping + placeholder validation
|   └── compile_resume.py     # latex compile with engine detection + retries
|
├── prompts/
|   ├── parse_resume.md       # store info guildlines
|   ├── ats-guidelines.md     # keyword strategy, bullet style
│   └── template-guide.md     # placeholder conventions, escaping rules
│
├── reference/
│   └── latex-tips.md         # fontspec, pdflatex vs xelatex, common errors
│
├── assets/
│   └── resume_template.tex   # Resume-style LaTex template
│
├── data/
|   ├── personal_profile.json # user profile
|   └── experience_bank.json  # experience bank
|
├── .env                      # API keys / environment variables
|
├── requirments.txt           # python dependencies
|
└── output
```

---

## Detailed Requirements for Each File

### 1. README.md
Purpose 
Explain the project to humans—developers, users, or collaborators.

### 2. app.py
Purpose 
Main entry point of the application. It contains the Python code that defines the UI layout, user interactions, and backend logic for the web app. This is just for test only, do not need to edit right now.

### 3. resume_extractor.py
Purpose
During initialization the skill collects and stores the following information:
for example:
**Personal Information** 
- name
- email
- phone
- location
- LinkedIn
- GitHub
- portfolio (optional)

**Experience Bank**

A structured list of the user's past experiences including:

- job title
- company
- date
- technologies used
- project descriptions
- resume bullet points

This file is done.

### 4.resume_tailor.py 
#### Phase 1: Extract Job Description
The job description may be provided as:
- raw text

Extract the following information using LLM api:

- job title
- company name
- responsibilities
- requirements
- technologies mentioned

#### Phase 2: Analyze Job Description
Analyze the job description and identify:
* ATS Keyword

Extract keywords that are important for applicant tracking systems.

Examples:
- programming languages
- frameworks
- tools
- methodologies

* Core Skills
Identify the most important technical and professional skills required for the role.

* Ideal Candidate Profile
Describe the type of candidate the role is targeting.

Include:

- technical background
- years of experience
- domain expertise

Produce:
- Must-have skills (hard requirements)
- Nice-to-have skills
- Domain signals (industry, product type, scale)
- Evaluation signals (ownership, impact, leadership, cross-functional)

use the prompt from `prompts/ats-guidelines.md`

#### Phase 3: Match Experiences Rewrite Experiences(3-tier)
Rank experiences using:
- Keyword overlap
- Skill-tag overlap
- Domain relevance
- Impact relevance (metrics, scale, latency/cost/revenue, etc.)

Select bullets using 3 tiers:
1) **Direct match**: same skill + same task + same context
2) **Same story, JD wording**: same project, rewrite language to mirror JD
3) **Best combination**: combine multiple relevant bullets across experiences (without inventing)

use the prompt from `prompts/ats-guidelines.md`


#### Phase 4: Assemble Skills Section
Rules:

- Prioritize keywords extracted from the job description
- Only include skills the user actually possesses
- Organize skills logically (e.g., Programming Languages, Tools, Frameworks, Libraries)

Bullet template:
Action + What + How (tools/skills) + Why (impact/metric)


#### Phase 5: Generate LaTeX Resume
Generate the final resume using the provided LaTeX template.

Steps:

1. Fill the template with tailored resume content
2. Insert the rewritten experience section
3. Insert the generated skills section
4. Ensure formatting matches the template

Using `scripts/fill_template.py` Output the final LaTeX resume.

### 5. scripts/fill_template.py
Purpose
This script fills a LaTeX resume template with generated content.
It replaces placeholder variables in the template with actual resume data.
Example placeholder:
{{NAME}}
{{EXPERIENCE_SECTION}}
{{SKILLS}}

What the File Contains
Typical functionality:
- Read `resume_template.tex`
- Replace placeholders
- Escape LaTeX special characters
- Generate final .tex

keep the generate .tex file

### 6. scripts/compile_resume.py
Purpose
This script compiles the LaTeX resume into a PDF.
It automatically runs a LaTeX engine.

Example engines:
- pdflatex
- xelatex
- lualatex

What the File Contains:

Typical steps:

- Run LaTeX compilation
- Detect errors
- Retry compilation

Output PDF the file name use the same naming method as .tex file

### 7. prompts/parse_resume.md
Purpose
Extract structured information from resume text and return ONLY valid JSON 
— no markdown, no explanation, no code fences

This file is done already no need to modify


### 8. prompts/template-guide.md
Purpose
is a rule document that tells the LLM how to correctly fill the LaTeX resume template.

Provides best practices for ATS-friendly resumes.
ATS = Applicant Tracking System.
This python application follows these guidelines when rewriting resume bullets.

What the File Contains

Typical rules:
Use action verbs
Include measurable results
Avoid filler language

Examples

### 9. prompts/ats-guidelines.md
Purpose
Its job is to teach the LLM:

How ATS systems parse resumes
How to structure bullet points
How to insert JD keywords naturally
How to avoid ATS parsing issues

So the AI doesn’t just rewrite bullets — it rewrites them in a recruiter + ATS optimized format.

Example 

TASK
Rewrite resume bullet points to match the job description while maintaining truthful experience.

INPUTS
- Job Description
- Experience Bank
- Personal Profile

OBJECTIVES
- Highlight the most relevant experiences
- Integrate job description keywords
- Maintain ATS-friendly structure

------------------------------------------------

ATS WRITING RULES

1. Bullet Structure
Use:

Action Verb + Task + Tool + Result

Example:
Developed machine learning models using Python and scikit-learn improving prediction accuracy by 18%.

2. Use Strong Action Verbs
Examples:
Developed
Implemented
Optimized
Designed
Built
Automated

3. Include Quantifiable Results
Examples:
• Improved model accuracy by 15%
• Reduced runtime by 40%

4. Bullet Length
18–28 words.

5. Include Tools
Mention technologies such as:
Python, SQL, Spark, Tableau.

6. Avoid Weak Language
Avoid:
Responsible for
Worked on
Assisted with

output 

### 10. reference/latex-tips.md
Purpose
Explains common LaTeX issues and fixes.
This is especially useful because LaTeX compilation errors are common.
What the File Contains

Examples:

Fontspec error
fontspec requires xelatex or lualatex
Solution:
Use xelatex instead of pdflatex

Missing package
Example fix:
\usepackage{latexsym}

Special character escaping
Characters that must be escaped:
# $ % & _ { }
Example:
C++ → C\+\+
How to Use
If LaTeX compilation fails, check this file for troubleshooting.

### 11. assets/resume_template.tex
Purpose
This is a sample LaTeX resume template.
The skill fills this template with tailored resume content.
What the File Contains
Example structure:
\documentclass{article}

\begin{document}

\section*{Experience}
{{EXPERIENCE}}

\section*{Skills}
{{SKILLS}}

\end{document}

How to Use

Replace placeholders with generated content.
Compile using pdflatex or xelatex.

### 12. data/personal_profile.json
Purpose  
Stores user personal information.

### 13. data/experience_bank.json
Purpose
Stores all user work experiences.
Instead of rewriting the entire resume each time, the skill selects relevant experiences.

### 14. .env
Purpose
Store API

### 15. requirments.txt
Purpose
Store python independencies

### 16. output
Purpose
Store final output .pdf and .tex file
the dir name should the same as .pdf and .tex


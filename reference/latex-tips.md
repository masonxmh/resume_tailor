# LaTeX Tips — Common Errors and Fixes

## Engine Selection

| Engine | When to use |
|--------|-------------|
| `xelatex` | Preferred. Handles Unicode natively; required for `fontspec` package |
| `pdflatex` | Default fallback. Fast; requires `\input{glyphtounicode}` for ATS-safe PDF |
| `lualatex` | Alternative Unicode engine; slower but powerful |

`compile_resume.py` tries `xelatex` → `pdflatex` → `lualatex` in that order.

---

## Common Compilation Errors

### ! LaTeX Error: File 'fontspec.sty' not found
**Cause:** `\usepackage{fontspec}` requires xelatex or lualatex. pdflatex does not support it.
**Fix:** Compile with `xelatex` instead of `pdflatex`, or remove `fontspec` from the preamble.

### ! LaTeX Error: File 'XCharter.sty' not found
**Cause:** XCharter font package not installed.
**Fix:** Install via TeX Live: `tlmgr install xcharter`
Or MiKTeX: install through the package manager.
**Alternative:** Replace `\usepackage[expert]{XCharter}` with `\usepackage{times}` or remove entirely for default Computer Modern.

### ! Undefined control sequence \textbackslash
**Cause:** Attempting to use `\textbackslash` in a context where it's not available.
**Fix:** Ensure `\usepackage{textcomp}` or any standard package is loaded. Usually resolved by having any standard package in the preamble.

### ! Missing $ inserted
**Cause:** A math character (`^`, `_`, `~`) appeared outside math mode. Most common when escaping fails.
**Fix:** The `fill_template.py` escape function handles `^` → `\textasciicircum{}` and `_` → `\_`.
If editing .tex manually: wrap in `$...$` or use `\textasciicircum{}` / `\_`.

### Overfull \hbox (text runs off margin)
**Cause:** A word or URL is too long to fit the line.
**Fix:**
- Break long URLs: `\url{long-url}` with `\usepackage{url}` handles line breaks
- Add `\sloppy` before the paragraph, or use `\linebreak` manually
- Shorten the bullet text

### Resume spills onto page 2
**Fix options (in order of preference):**
1. Remove one bullet from the longest section
2. Reduce `topsep` in itemize: `\setlist[itemize]{topsep=1pt}`
3. Tighten section spacing: `\titlespacing{\section}{0pt}{1pt}{3pt}`
4. Reduce `\vspace{-10pt}` after the header (make it `-12pt` or `-14pt`)
5. Reduce font size: change `11pt` to `10.5pt` in `\documentclass`

### ! Package inputenc Error: Unicode character not set up for use
**Cause:** Non-ASCII character in .tex file without proper encoding declaration.
**Fix:** Ensure `\usepackage[utf8]{inputenc}` is in the preamble (only needed for pdflatex).
xelatex handles UTF-8 natively without this package.

### glyphtounicode not found
**Cause:** `\input{glyphtounicode}` called but file not in TeX path.
**Fix:** This file ships with TeX Live and MiKTeX. If it fails, comment out the line:
```latex
% \input{glyphtounicode}
% \pdfgentounicode=1
```
Note: removing this reduces ATS PDF text-extraction quality for pdflatex.

---

## Special Character Reference

Characters that MUST be escaped in LaTeX resume text:

```
Original → LaTeX
&        → \&
%        → \%
$        → \$
#        → \#
_        → \_
{        → \{
}        → \}
~        → \textasciitilde{}
^        → \textasciicircum{}
\        → \textbackslash{}
C++      → C\texttt{++}  or  C{+}{+}
```

## Checking Your PDF for ATS Compatibility

1. Open the PDF in a text editor or copy text — if characters are garbled, ATS will fail
2. Use `pdftotext resume.pdf` and review the output
3. Ensure `\input{glyphtounicode}` and `\pdfgentounicode=1` are present (pdflatex only)
4. Avoid embedding images of text
5. Use standard fonts (XCharter, Times, Helvetica) — not decorative script fonts

## Manual Recompile

If `compile_resume.py` fails, run manually from the project root:

```bash
cd output/Company_Role_Date/
xelatex -interaction=nonstopmode Company_Role_Date.tex
```

Check `Company_Role_Date.log` for error details.

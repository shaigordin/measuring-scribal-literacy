"""Word copy of the SIGHUM draft, for review and markup (the PDF from main.tex is the paper).

Expands the generated-number macros (\\Q, \\C, \\gentab) into plain text, then converts with pandoc,
citations resolved from ../references.bib. Usage: python3 make_docx.py  -> main.docx
"""
import os
import sys
import re
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
GEN = os.path.join(HERE, "..", "generated")


def macros(path, cmd):
    vals = {}
    for line in open(path, encoding="utf-8"):
        m = re.match(r"\\" + cmd + r"\{([^}]*)\}\{(.*)\}\s*$", line)
        if m:
            vals[m.group(1)] = m.group(2)
    return vals


Q = macros(os.path.join(GEN, "numbers.tex"), "qtmdef")
C = {}
for line in open(os.path.join(GEN, "case_data_c.tex"), encoding="utf-8"):
    m = re.match(r"\\expandafter\\def\\csname case@([^\\]*)\\endcsname\{(.*)\}\s*$", line)
    if m:
        C[m.group(1)] = m.group(2)

STEM = sys.argv[1] if len(sys.argv) > 1 else "main"   # main (submitted version) or main_cs
src = open(os.path.join(HERE, STEM + ".tex"), encoding="utf-8").read()
body = src[src.index("\\title"):]          # drop the preamble (macro definitions, packages)
body = re.sub(r"\\Q\{([^}]*)\}", lambda m: Q.get(m.group(1), f"[{m.group(1)}?]"), body)
body = re.sub(r"\\C\{([^}]*)\}", lambda m: C.get(m.group(1), f"[{m.group(1)}?]"), body)
body = re.sub(r"\\gentab\{([^}]*)\}",
              lambda m: "\n".join(l for l in open(os.path.join(GEN, f"tab_{m.group(1)}.tex"), encoding="utf-8")
                                  if not l.startswith("%")), body)
body = re.sub(r"\\CTH\{([^}]*)\}", r"CTH \1", body)
body = body.replace("\\ut{}", "˽")
body = body.replace("\\textsuperscript{dig}'", "\\textsuperscript{dig}’")


def plain_tabular(text):
    """Replace each tabular column spec (pandoc misreads >{...}p{...}) by plain l columns."""
    out, i = [], 0
    while True:
        j = text.find("\\begin{tabular}{", i)
        if j < 0:
            return "".join(out) + text[i:]
        k, depth = j + len("\\begin{tabular}{"), 1
        start = k
        while depth:
            depth += {"{": 1, "}": -1}.get(text[k], 0)
            k += 1
        spec = text[start:k - 1]
        ncol = len(re.findall(r"[lrcpX]", re.sub(r"\{[^{}]*\}|[@>|<!*]|\s", "", spec)))
        out.append(text[i:j] + "\\begin{tabular}{" + "l" * max(ncol, 1) + "}")
        i = k


body = plain_tabular(body)
body = re.sub(r"\\todraft\{", r"\\emph{", body)
body = re.sub(r"\\term\{", r"\\emph{", body)                 # \term is defined in the preamble, which pandoc does not see
body = body.replace("\\paragraph{", "\\paragraph*{")             # run-in headings stay unnumbered
body = re.sub(r"\\(begin|end)\{(figure|table)\*\}", r"\\\1{\2}", body)  # pandoc drops captions of figure*/table*
# dictionaries are cited by their standard abbreviations (\defcitealias in the preamble)
ALIAS = dict(re.findall(r"\\defcitealias\{([^}]*)\}\{([^}]*)\}", src))
body = re.sub(r"\\citetalias\{([^}]*)\}", lambda m: ALIAS[m.group(1)], body)
body = re.sub(r"\\citetext\{((?:[^{}]|\{[^{}]*\})*)\}", r"(\1)", body)
# appendices are lettered as in the PDF: replace each \ref to an appendix by its letter and make the
# headings unnumbered "Appendix X: ..."
head, sep, app = body.partition("\\appendix")
if sep:
    letters = {}
    def heading(m):
        letter = chr(ord("A") + len(letters))
        title, label = m.group(1), m.group(2)
        if label:
            letters[label] = letter
        return f"\\section*{{Appendix {letter}: {title}}}" + (f"\\label{{{label}}}" if label else "")
    app = re.sub(r"\\section\{([^}]*)\}\s*(?:\\label\{([^}]*)\})?", heading, app)
    head, app = (re.sub(r"\\ref\{(" + "|".join(map(re.escape, letters)) + r")\}", lambda m: letters[m.group(1)], t)
                 for t in (head, app))
    # the reference list goes between the main text and the appendices, as in the PDF
    body = head + "REFERENCESMARKER\n\n" + app
body = body.replace("\\bibliography{../references}", "")
# Figure 1 (map, photo, hand copy, transliteration) goes in as one image rendered by build.sh.
FIG1 = "map_fragment_fig_cshum.tex" if "map_fragment_fig_cshum.tex" in body else "map_fragment_fig.tex"
fig1 = open(os.path.join(HERE, "..", "figures", FIG1), encoding="utf-8").read()
cap = fig1[fig1.index("\\caption{"):fig1.index("\\label{fig:fragment}")]
cap = re.sub(r"\\CTH\{([^}]*)\}", r"CTH \1", cap)
cap = re.sub(r"\\Q\{([^}]*)\}", lambda m: Q.get(m.group(1), f"[{m.group(1)}?]"), cap)
body = body.replace("\\input{../figures/" + FIG1 + "}",
                    "\\begin{figure}\\includegraphics{../figures/external/fig1_word.png}" + cap + "\\label{fig:fragment}\\end{figure}")
# Word cannot show PDF figures: use the PNG rendered next to each figure PDF.
body = re.sub(r"\\includegraphics(\[[^]]*\])?\{([^}]+)\.pdf\}",
              lambda m: "\\includegraphics" + (m.group(1) or "") + "{../figures/" + m.group(2) + ".png}", body)


def tikz_to_png(text):
    """Pandoc drops TikZ/pgfplots pictures and leaves an empty table, which Word refuses to open.
    Render each picture to a PNG with LuaLaTeX and include the PNG instead."""
    out_dir = os.path.join(HERE, "..", "figures", "external")
    os.makedirs(out_dir, exist_ok=True)
    pics = re.findall(r"\\begin\{tikzpicture\}.*?\\end\{tikzpicture\}", text, re.S)
    for n, pic in enumerate(pics, 1):
        name = f"_docx_tikz{n}"
        open(os.path.join(HERE, name + ".tex"), "w", encoding="utf-8").write(
            "\\documentclass[border=4pt]{standalone}\n\\usepackage{fontspec}\\setmainfont{TeX Gyre Termes}\n\\usepackage{pgfplots}\\pgfplotsset{compat=1.17}\n"
            "\\newlength{\\docxcol}\\setlength{\\docxcol}{7.7cm}\n\\begin{document}\n"
            + pic.replace("\\columnwidth", "\\docxcol") + "\n\\end{document}\n")
        subprocess.run(["lualatex", "-interaction=nonstopmode", "-halt-on-error", name + ".tex"],
                       check=True, cwd=HERE, stdout=subprocess.DEVNULL)
        png = os.path.join(out_dir, f"docx_tikz{n}")
        subprocess.run(["pdftocairo", "-png", "-r", "300", "-singlefile", name + ".pdf", png], check=True, cwd=HERE)
        for ext in (".tex", ".pdf", ".aux", ".log"):
            if os.path.exists(os.path.join(HERE, name + ext)):
                os.remove(os.path.join(HERE, name + ext))
        text = text.replace(pic, "\\includegraphics{" + png + ".png}", 1)
    return text


# generated TikZ figures (the tree of the traditions) are inlined so that they are rendered too
body = re.sub(r"\\input\{\.\./generated/(tree_fig)\.tex\}",
              lambda m: open(os.path.join(GEN, m.group(1) + ".tex"), encoding="utf-8").read(), body)
body = tikz_to_png(body)
tex = "\\documentclass{article}\n\\usepackage{booktabs}\n" + body
tmp = os.path.join(HERE, "_docx_source.tex")
open(tmp, "w", encoding="utf-8").write(tex)
md = subprocess.run(["pandoc", tmp, "-s", "-f", "latex", "-t", "markdown"], check=True, cwd=HERE,
                    capture_output=True, text=True).stdout
# "(text; \citealp{k})" comes out of pandoc as "(text; [@k])", which Word shows with double parentheses:
# make it one citation with the text as prefix, "[text; @k]" (cross-reference links become plain numbers)
LINK = r"\[([^\]]*)\]\(#[^)]*\)\{[^}]*\}"
md = re.sub(r"\(((?:[^()\[\]]|" + LINK + r")*?);\s*\[(@[^\]]+)\]\)",
            lambda m: "[" + re.sub(LINK, r"\1", m.group(1)).replace(";", r"\;") + r"\; " + m.group(m.lastindex) + "]", md)
md = md.replace("^dig^'", "^dig^’")  # pandoc would read it back as an opening quote
# works cited only by abbreviation (\citetalias) must still be listed in the references
md = "---\nnocite: |\n  " + ", ".join("@" + k for k in ALIAS) + "\n---\n\n" + md
md = md.replace("REFERENCESMARKER", "# References {.unnumbered}\n\n::: {#refs}\n:::\n")
open(tmp + ".md", "w", encoding="utf-8").write(md)
subprocess.run(["pandoc", tmp + ".md", "-f", "markdown", "--metadata", "title=" + re.search(r"\\title\{(.*?)\}\n", src, re.S).group(1).replace("\\\\", ""), "-o", os.path.join(HERE, STEM + ".docx"), "--citeproc",
                "--bibliography", os.path.join(HERE, "..", "references.bib"), "--number-sections"],
               check=True, cwd=HERE)
os.remove(tmp); os.remove(tmp + ".md")
print(f"wrote {STEM}.docx")

# Word refuses a file with an empty table (a row without cells); fail here instead of in Word.
import zipfile
doc = zipfile.ZipFile(os.path.join(HERE, STEM + ".docx")).read("word/document.xml").decode("utf-8")
for t in re.findall(r"<w:tbl>.*?</w:tbl>", doc, re.S):
    if "<w:tc>" not in t:
        raise SystemExit("main.docx has an empty table: Word will not open it")

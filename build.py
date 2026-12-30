#!/usr/bin/env python3
"""Turn the book's LaTeX into a website in _site/.

Usage: python3 build.py      (needs pandoc and pdftocairo)

Numbering of sections, figures and equations follows the LaTeX rules, so it
matches the PDF. To publish more of the chapter, change LAST_SECTION.
"""
import html, math, re, shutil, subprocess
from pathlib import Path

# ---- Settings -------------------------------------------------------------
CHAPTER_FILE = "latex/Chapter1.tex"
CHAPTER_NUMBER = 1
LAST_SECTION = None   # e.g. "Error Measurement" to stop there; None = whole chapter
AUTHOR = "Murshedul Arifeen"
BOOK_TITLE = "Visualizing Machine Learning with Probability and Linear Algebra"
BIBLIOGRAPHY = "latex/bibliography.bib"

# Shortcuts that ebookbook.tex defines in its preamble.
MACROS = {
    "muH": r"\mu_{\scriptscriptstyle H}",
    "sigH": r"\sigma_{\scriptscriptstyle H}",
    "muW": r"\mu_{\scriptscriptstyle W}",
    "sigW": r"\sigma_{\scriptscriptstyle W}",
    "muHW": r"\mu_{\scriptscriptstyle H|w}",
    "sigHW": r"\sigma_{\scriptscriptstyle H|w}",
}
# ---------------------------------------------------------------------------

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "_site"
warnings = []


def pandoc(tex, *args):
    return subprocess.run(["pandoc", "-f", "latex", "-t", "html", "--mathjax",
                           "--wrap=none", *args], input=tex, text=True,
                          capture_output=True, check=True, cwd=ROOT).stdout


def expand_macros(tex):
    for name, body in sorted(MACROS.items(), key=lambda m: -len(m[0])):
        tex = re.sub(r"\\%s(?![A-Za-z])" % name, lambda _: body, tex)
    return tex


def braces(s, i):
    """Return (content, end) of the {...} group starting at s[i]."""
    depth = 0
    for j in range(i, len(s)):
        if s[j] == "{" and s[j - 1] != "\\":
            depth += 1
        elif s[j] == "}" and s[j - 1] != "\\":
            depth -= 1
            if depth == 0:
                return s[i + 1:j], j + 1
    raise ValueError("Unbalanced braces near: " + s[i:i + 60])


def load():
    tex = (ROOT / CHAPTER_FILE).read_text(encoding="utf-8")
    tex = re.sub(r"(?m)^[ \t]*(?<!\\)%.*\n", "", tex)      # whole-line comments
    tex = re.sub(r"(?<!\\)%.*", "", tex)                   # trailing comments
    if LAST_SECTION:
        parts = re.split(r"(?=\\section\{)", tex)
        for i, p in enumerate(parts):
            if p.startswith("\\section{%s}" % LAST_SECTION):
                tex = "".join(parts[:i + 1])
                break
        else:
            raise SystemExit("LAST_SECTION not found: " + LAST_SECTION)
    return expand_macros(tex)


def image(path):
    """Convert a figure PDF to SVG and return its HTML."""
    src = next((p for p in (ROOT / "latex" / path, ROOT / path) if p.exists()), None)
    if not src:
        warnings.append("missing figure: " + path)
        return ('<div class="missing" role="img" aria-label="Figure not added yet">'
                "<span>Figure to be added</span><code>%s</code></div>"
                % html.escape(Path(path).name))
    name = re.sub(r"[^A-Za-z0-9]+", "-", src.stem).strip("-").lower()
    if src.suffix.lower() == ".pdf":
        dest = OUT / "figures" / (name + ".svg")
        subprocess.run(["pdftocairo", "-svg", str(src), str(dest)], check=True)
    else:
        dest = OUT / "figures" / (name + src.suffix.lower())
        shutil.copy(src, dest)
    return ('<a href="figures/%s" title="Open full size"><img src="figures/%s" alt="" '
            'loading="lazy"></a>' % (dest.name, dest.name))


def slug(label):
    return re.sub(r"[^A-Za-z0-9]+", "-", label).strip("-").lower()


def number_everything(tex):
    """Number equations, figures, tables and sections in source order."""
    labels, figures, equations = {}, [], []
    count = dict(eq=0, fig=0, tab=0, sec=0, sub=0, ssub=0)

    def note(label, num, anchor):
        # LaTeX uses the last definition when a label is repeated
        labels[label] = (num, anchor)

    def equation(m):
        body = m[2]
        label = re.search(r"\\label\{([^}]*)\}", body)
        body = re.sub(r"\\label\{[^}]*\}|\\setlength\{[^}]*\}\{[^}]*\}", "", body)
        own = re.search(r"\\tag\{([^}]*)\}", body)
        if own:
            num, body = own[1], body.replace(own[0], "")
        else:
            count["eq"] += 1
            num = "%d.%d" % (CHAPTER_NUMBER, count["eq"])
        anchor = slug(label[1]) if label else "eqn-%d" % len(equations)
        if label:
            note(label[1], num, anchor)
        equations.append(anchor)
        return "\\[EQID%dX %s \\tag{%s}\\]" % (len(equations) - 1, body.strip(), num)

    def subequations(block):
        """One number shared by the lines of an align block: 1.2a, 1.2b, ..."""
        count["eq"] += 1
        base = "%d.%d" % (CHAPTER_NUMBER, count["eq"])
        body = re.search(r"\\begin\{align\}(.*)\\end\{align\}", block, re.S)[1]
        anchor, lines = "eqn-%d" % len(equations), []
        for i, line in enumerate(re.split(r"\\\\\s*\n", body)):
            num = base + "abcdefgh"[i]
            for label in re.findall(r"\\label\{([^}]*)\}", line):
                note(label, num, anchor)
            line = re.sub(r"\\label\{[^}]*\}", "", line).strip()
            lines.append("%s \\tag{%s}" % (line, num))
        equations.append(anchor)
        return "\\[EQID%dX \\begin{align}%s\\end{align}\\]" % (
            len(equations) - 1, " \\\\ ".join(lines))

    def figure(m):
        body = m[0]
        count["fig"] += 1
        num = "%d.%d" % (CHAPTER_NUMBER, count["fig"])
        subs = re.findall(r"\\begin\{subfigure\}.*?\\end\{subfigure\}", body, re.S)
        outer = re.sub(r"\\begin\{subfigure\}.*?\\end\{subfigure\}", "", body, flags=re.S)
        def caption(s):
            m = re.search(r"\\caption\s*", s)
            if not m:
                return ""
            k = m.end()
            if s[k] == "[":                     # skip the optional short caption
                depth = 0
                while True:
                    depth += {"[": 1, "]": -1}.get(s[k], 0)
                    k += 1
                    if depth == 0:
                        break
            return braces(s, s.index("{", k))[0].strip()
        def img(s):
            return re.search(r"\\includegraphics(?:\[[^]]*\])?\{([^}]*)\}", s)[1]
        label = re.search(r"\\label\{([^}]*)\}", outer)
        anchor = slug(label[1]) if label else "fig-%d" % count["fig"]
        for i, s in enumerate(subs):
            sl = re.search(r"\\label\{([^}]*)\}", s)
            if sl:
                note(sl[1], num + "abcdefgh"[i], anchor)
        if label:
            note(label[1], num, anchor)
        panels = [(img(s), caption(s)) for s in subs] or [(img(outer), None)]
        wide = not subs and re.search(r"width=(?:0\.[89]\d*)?\\(?:line|text)width", outer)
        figures.append((num, anchor, panels, caption(outer), " wide" if wide else ""))
        if not figures[-1][3]:
            warnings.append("Figure %s has no caption" % num)
        return "\n\nFIGURE%dX\n\n" % (len(figures) - 1)

    def table(m):
        count["tab"] += 1
        num = "%d.%d" % (CHAPTER_NUMBER, count["tab"])
        label = re.search(r"\\label\{([^}]*)\}", m[0])
        if label:
            note(label[1], num, label[1])
        return m[0].replace("\\caption{", "\\caption{\\textbf{Table %s.} " % num, 1)

    def section(m):
        kind = {"": "sec", "sub": "sub", "subsub": "ssub"}[m[1]]
        count[kind] += 1
        if kind == "sec":
            count["sub"] = count["ssub"] = 0
        elif kind == "sub":
            count["ssub"] = 0
        # The book class leaves subsubsections unnumbered
        num = ".".join(str(n) for n in (CHAPTER_NUMBER, count["sec"], count["sub"]) if n)
        if m[2]:
            note(m[2], num, m[2])
        return m[0]

    pattern = re.compile(
        r"(?P<subeq>\\begin\{subequations\}.*?\\end\{subequations\})"
        r"|(?P<eq>\\begin\{(equation)\}(.*?)\\end\{equation\})"
        r"|(?P<fig>\\begin\{figure\}.*?\\end\{figure\}"
        r"|\\begin\{center\}\s*\\captionsetup\{type=figure\}.*?\\end\{center\})"
        r"|(?P<tab>\\begin\{table\}.*?\\end\{table\})"
        r"|(?P<sec>\\(?:sub){0,2}section\{)", re.S)
    out, pos = [], 0
    for m in pattern.finditer(tex):
        out.append(tex[pos:m.start()])
        if m["subeq"]:
            out.append(subequations(m[0]))
        elif m["eq"]:
            out.append(equation(re.match(r"(\\begin\{equation\})(.*)\\end\{equation\}",
                                         m["eq"], re.S)))
        elif m["fig"]:
            out.append(figure(m))
        elif m["tab"]:
            out.append(table(m))
        else:
            _, end = braces(tex, m.end() - 1)
            lab = re.match(r"\s*\\label\{([^}]*)\}", tex[end:])
            kind = re.match(r"\\((?:sub)*)section", m[0])[1]
            section({0: m[0], 1: kind, 2: lab and lab[1]})
            out.append(m[0].replace("subsubsection{", "subsubsection*{"))
        pos = m.end()
    out.append(tex[pos:])
    return "".join(out), labels, figures, equations


def references(tex, labels):
    def ref(m):
        if m[1] not in labels:
            warnings.append("reference to something not on the page: " + m[1])
            return "??"
        num, anchor = labels[m[1]]
        return "\\href{\\#%s}{%s}" % (anchor, num)
    return re.sub(r"\\ref\{([^}]*)\}", ref, tex)


def plain_citation(m):
    keys = re.match(r"([a-z]+?)(\d{4})", m[2])
    text = "%s, %s" % (keys[1].capitalize(), keys[2]) if keys else m[2]
    return "(%s%s)" % (text, ", " + m[1] if m[1] else "")


def curves():
    """The chapter's own marginal and conditional height densities."""
    def path(mu, var):
        pts = []
        for i in range(0, 121):
            h = 150 + i * 52 / 120
            d = math.exp(-(h - mu) ** 2 / (2 * var)) / math.sqrt(2 * math.pi * var)
            pts.append("%.1f,%.1f" % ((h - 150) * 600 / 52, 150 - d * 2100))
        return "M" + " L".join(pts)
    x = lambda h: (h - 150) * 600 / 52
    return ('<svg class="curves" viewBox="0 0 600 176" role="img" aria-label="'
            'Density of adult male height, and the narrower, shifted density once '
            'the weight is known to be 95 kilograms">'
            '<path class="axis" d="M0 150.5H600"/>'
            '<path class="marginal" d="%s"/><path class="conditional" d="%s"/>'
            '<text x="%.0f" y="56" text-anchor="end" class="t-marginal">height</text>'
            '<text x="%.0f" y="56" class="t-conditional">height, given weight = 95 kg</text>'
            '<text x="%.0f" y="170" text-anchor="middle">160 cm</text>'
            '<text x="%.0f" y="170" text-anchor="middle">175.8</text>'
            '<text x="%.0f" y="170" text-anchor="middle">190</text></svg>'
            % (path(175.80, 49), path(177.75, 39.08), x(170), x(183.6),
               x(160), x(175.8), x(190)))


def main():
    shutil.rmtree(OUT, ignore_errors=True)
    (OUT / "figures").mkdir(parents=True)
    shutil.copytree(ROOT / "assets", OUT / "assets")
    (OUT / ".nojekyll").touch()

    tex = load()
    title, end = braces(tex, tex.index("\\chapter{") + 8)
    tex = tex[end:]
    # Shaded "Preliminaries" boxes
    tex = re.sub(r"\\begin\{mdframed\}\s*\[.*?\n\]",
                 r"\\begin{preliminaries}\n\n\\textbf{Preliminaries}\n\n", tex, flags=re.S)
    tex = tex.replace("\\begin{mdframed}", "\\begin{preliminaries}")
    tex = tex.replace("\\end{mdframed}", "\n\n\\end{preliminaries}")
    # A line break just before a figure or a blank line is not needed
    tex = re.sub(r"\\\\[ \t]*\n(?=\s*(?:\n|\\begin\{(?:center|figure)\}))", "\n\n", tex)
    # "\\" at the end of a paragraph's line is only vertical space
    tex = re.sub(r"\\\\[ \t]*\n(?=\s*\\textbf\{)", "\n\n", tex)

    tex, labels, figures, equations = number_everything(tex)
    tex = references(tex, labels)
    figures = [(n, a, p, references(c, labels), w) for n, a, p, c, w in figures]

    args = ["--section-divs", "--number-sections",
            "--number-offset=%d" % (CHAPTER_NUMBER - 1)]
    if (ROOT / BIBLIOGRAPHY).exists():
        args += ["--citeproc", "--bibliography", BIBLIOGRAPHY, "--csl", "latex/apa.csl",
                 "-M", "link-citations=true", "-M", "reference-section-title=References"]
    else:
        warnings.append("no bibliography.bib: citations shown as (Author, year)")
        tex = re.sub(r"\\cite(?:\[([^]]*)\])?\{([^}]*)\}", plain_citation, tex)

    # The chapter heading is put back so that sections number as 1.1, 1.2, ...
    body = pandoc("\\chapter{%s}\n%s" % (title, tex), "--top-level-division=chapter", *args)
    body = re.sub(r"<h1\b.*?</h1>", "", body, count=1, flags=re.S)

    def eq(m):
        return ('<span class="math display" id="%s" tabindex="0">\\['
                % equations[int(m[1])])
    body = re.sub(r'<span class="math display">\\\[EQID(\d+)X ', eq, body)

    def fig(m):
        num, anchor, panels, cap, wide = figures[int(m[1])]
        inner = "".join(
            '<div class="panel">%s%s</div>' % (
                image(p), "" if c is None else "<p>(%s) %s</p>" % (
                    "abcdefgh"[i], re.sub(r"</?p>", "", pandoc(c)).strip() if c else ""))
            for i, (p, c) in enumerate(panels))
        cap = re.sub(r"</?p>", "", pandoc(cap)).strip()
        return ('<figure id="%s" class="panels-%d%s"><div class="panels">%s</div>'
                "<figcaption><strong>Figure %s.</strong> %s</figcaption></figure>"
                % (anchor, len(panels), wide, inner, num, cap))
    body = re.sub(r"<p>FIGURE(\d+)X</p>", fig, body)

    toc = []
    for m in re.finditer(r'<section id="([^"]+)"[^>]*>\s*<h([23])[^>]*>(.*?)</h\2>', body, re.S):
        toc.append('<li class="l%s"><a href="#%s">%s</a></li>' % (m[2], m[1], m[3]))

    page = (ROOT / "template.html").read_text(encoding="utf-8")
    for key, value in dict(TITLE=title, NUMBER=str(CHAPTER_NUMBER), AUTHOR=AUTHOR, BOOK=BOOK_TITLE,
                           TOC="\n".join(toc), CURVES=curves(), BODY=body).items():
        page = page.replace("{{%s}}" % key, value)
    (OUT / "index.html").write_text(page, encoding="utf-8")
    for w in dict.fromkeys(warnings):
        print("warning:", w)
    print("Built _site/index.html: %d figures, %d equations" % (len(figures), len(equations)))


main()

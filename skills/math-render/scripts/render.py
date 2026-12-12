#!/usr/bin/env python3
"""Render one display expression per line and print standalone Markdown images."""

import hashlib
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from xml.etree import ElementTree

TOOL_PATH = "/usr/local/bin:/usr/bin:/bin"
TEMPLATE = r"""
\RequirePackage{fix-cm}
\documentclass[12pt]{article}
\usepackage{amsmath,amssymb,xcolor}
\pagestyle{empty}
\definecolor{gold}{HTML}{FFC777}
\definecolor{blue}{HTML}{86E1FC}
\DeclareMathSizes{14}{14}{10}{7}
\begin{document}
\fontsize{14}{17}\selectfont
\color[HTML]{C8D3F5}
\noindent\(\displaystyle FORMULA\)
\end{document}
"""
# Accept math notation only. Do not pass user documents to a TeX interpreter.
SYMBOLS = """
frac dfrac tfrac binom dbinom sqrt overline underline hat widehat bar vec dot ddot
tilde widetilde acute grave breve check boxed overbrace underbrace overset underset
left right middle big Big bigg Bigg bigl bigr Bigl Bigr biggl biggr Biggl Biggr
langle rangle lceil rceil lfloor rfloor lvert rvert vert lVert rVert Vert lbrace
rbrace lbrack rbrack quad qquad enspace thinspace text textrm textbf mathrm mathbf
mathit mathsf mathbb mathcal mathfrak mathtt boldsymbol operatorname mathop mathbin
mathrel displaystyle textstyle scriptstyle scriptscriptstyle substack limits
nolimits alpha beta gamma delta epsilon varepsilon zeta eta theta vartheta iota
kappa lambda mu nu xi pi varpi rho varrho sigma varsigma tau upsilon phi varphi chi
psi omega Gamma Delta Theta Lambda Xi Pi Sigma Upsilon Phi Psi Omega infty partial
nabla ell hbar imath jmath Re Im wp prime degree angle triangle forall exists
nexists neg land lor lnot wedge vee bigwedge bigvee emptyset varnothing in notin ni
subset subseteq supset supseteq setminus cap cup bigcap bigcup sqcup sqcap uplus
complement perp parallel mid nmid div times cdot ast star circ bullet pm mp otimes
oplus odot bigoplus bigotimes le ge leq geq leqslant geqslant neq ne approx sim
simeq cong asymp equiv propto ll gg prec succ preceq succeq colon implies iff to
mapsto gets rightarrow leftarrow leftrightarrow longrightarrow longleftarrow
Rightarrow Leftarrow Leftrightarrow Longrightarrow Longleftrightarrow uparrow
downarrow ldots cdots dots vdots ddots int iint iiint oint sum prod coprod sin cos
tan cot sec csc arcsin arccos arctan sinh cosh tanh exp log ln lg lim limsup liminf
det dim ker max min sup inf arg gcd bmod pmod mod Pr therefore because
"""
COMMANDS = frozenset(SYMBOLS.split())
ENVIRONMENT = re.compile(
    r"\\(?:begin|end)\{(?:[pbBvV]?matrix|cases|aligned|gathered|smallmatrix)\}"
)
COLOR = re.compile(r"\\color\{(?:blue|gold)\}")


def validate(tex):
    if (
        len(tex) > 2048
        or not tex.isascii()
        or not tex.isprintable()
        or any(c in tex for c in ("^^", "$", "%", "#", "~", "\x00"))
    ):
        raise ValueError("use a short ASCII math expression without delimiters")
    plain = COLOR.sub("", tex)
    for command in re.findall(r"\\([A-Za-z]+|.)", ENVIRONMENT.sub("", plain)):
        if command not in COMMANDS and command not in set(r",;:! {}|_\%"):
            raise ValueError(f"unsupported command: \\{command}")
    if not plain.strip():
        raise ValueError("empty formula")
    return plain


def run(folder, *args):
    result = subprocess.run(
        args,
        check=False,
        cwd=folder,
        capture_output=True,
        timeout=12,
        env={
            "PATH": TOOL_PATH,
            "HOME": str(folder),
            "openin_any": "p",
            "openout_any": "p",
        },
    )
    if result.returncode:
        message = (result.stdout + result.stderr).decode(errors="replace")
        raise ValueError(f"{args[0]} failed: {message[-450:]}")


def render(tex, cache):
    plain = validate(tex)
    source = TEMPLATE.replace("FORMULA", tex)
    key = hashlib.sha256(Path(__file__).read_bytes() + source.encode()).hexdigest()[:24]
    target = cache / f"{key}.png"
    if not target.is_file():
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            work = Path(tmp)
            (work / "math.tex").write_text(source)
            run(
                work,
                "latex",
                "-no-shell-escape",
                "-halt-on-error",
                "-interaction=nonstopmode",
                "math.tex",
            )
            run(
                work,
                "dvisvgm",
                "--no-fonts",
                "--exact",
                "--bbox=3pt",
                "-o",
                "math.svg",
                "math.dvi",
            )
            box = ElementTree.parse(work / "math.svg").getroot().attrib["viewBox"]
            # SVG points to CSS pixels, zoom 2.55, four samples per axis.
            width, height = (math.ceil(float(n) * 3.4) for n in box.split()[2:])
            limit = (
                768 if width >= 2 * height else 480 if width >= 1.01 * height else 400
            )
            if width > limit or height > 240:
                raise ValueError(
                    f"{width}x{height} exceeds {limit}x240. Split at a logical step or use display TeX."
                )
            run(work, "rsvg-convert", "-z", "10.2", "math.svg", "-o", "large.png")
            run(
                work,
                "magick" if shutil.which("magick", path=TOOL_PATH) else "convert",
                "large.png",
                "-filter",
                "Lanczos",
                "-resize",
                "25%",
                "PNG32:math.png",
            )
            (work / "math.png").replace(target)
    return f"![$${plain}$$]({target})"


def main():
    root = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    cache = root.absolute() / "codex/math-render"
    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    for number, line in enumerate(sys.stdin, 1):
        if line.strip():
            try:
                print(render(line.strip(), cache), flush=True)
            except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
                sys.exit(f"Line {number}: {exc}")


if __name__ == "__main__":
    main()

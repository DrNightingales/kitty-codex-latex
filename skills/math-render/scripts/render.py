#!/usr/bin/env python3
"""Render one formula or MusiXTeX excerpt per line and print standalone Markdown images."""

import argparse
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


SCORE_TEMPLATE = r"""
\documentclass{article}
\usepackage{musixtex,xcolor}
\pagestyle{empty}
\begin{document}
\color[HTML]{C8D3F5}
\begin{music}
\nobarnumbers
SETTINGS
\startextract
NOTATION
\endextract
\end{music}
\end{document}
"""
# Match each command and its arguments before invoking a tool on a saved score.
SETTINGS = re.compile(
    r"(?:(?P<pair>\\setstaffs1(?:2|\{2\}))(?:\\setclef1\{[06]{2}\})?"
    r"|(?:\\setclef1\{[06]\})?)"
    r"(?:\\generalsignature\{-?[0-7]\})?"
    r"(?:\\generalmeter\{\\meterfrac[1-9][248]\})?"
)
GROUP = re.compile(r"\\(?:notes|Notes|NOtes|NOTes|NOTEs)(.*?)\\en")
PITCH = r"(?:[A-Na-u]|\{[A-Na-u]\})"
PITCHES = r"(?:[A-Na-u]|\{[A-Na-u]+\})"
DYNAMIC = r"\\(?:p{1,4}|f{1,4}|mp|mf|fp|sF|sfz|sfzp)"
MARK = re.compile(
    r"\\(?:"
    r"(?:wh|[hq][aul]|c{1,2}[aul]|z[qh])\{[A-Na-u]+\}"
    r"|(?:sh|fl|na|[qh]ap|z[hqc][ul]|[ul](?:sfz?|st|p{1,2}z|pzst)|triolet)\{[A-Na-u]\}"
    r"|qp|ds|qs|hpause|pause|sk"
    rf"|xtuplet(?:[2-9]|\{{[2-9]\}}){PITCH}"
    rf"|[zc]char\{{-?(?:[0-9]|1[0-9])\}}\{{{DYNAMIC}\}}"
    rf"|[zc]charnote\{{[A-Na-u]\}}\{{{DYNAMIC}\}}"
    r")"
)
# MusiXTeX allocates six beam IDs and a separate pool of six for ties/slurs.
BEAM_START = re.compile(r"\\ib{1,2}([ul])([0-5])" + PITCH + r"(?:[0-9]|\{-?[0-9]\})")
BEAM_NOTE = re.compile(r"\\z?qb([0-5])" + PITCHES)
BEAM_END = re.compile(r"\\tq([ulhb])([0-5])" + PITCH)
# A separate beam end must immediately precede the last note on that beam.
BEAM_STOP = re.compile(r"\\tb([ul])([0-5])\\qb\2" + PITCH)
CURVE_START = re.compile(r"\\i(tie|slur)[ud]([0-5])" + PITCH)
TIE_END = re.compile(r"\\t(tie)([0-5])")
SLUR_END = re.compile(r"\\t(slur)([0-5])" + PITCH)


def check_staff(staff, beams, curves):
    if not staff:
        raise ValueError("empty staff")
    pos = 0
    while pos < len(staff):
        if match := MARK.match(staff, pos):
            pos = match.end()
            continue
        if match := BEAM_START.match(staff, pos):
            direction, slot = match.groups()
            if slot in beams:
                raise ValueError("beam already open")
            beams[slot] = direction
        elif match := BEAM_NOTE.match(staff, pos):
            if match[1] not in beams:
                raise ValueError("note outside a beam")
        elif match := BEAM_END.match(staff, pos) or BEAM_STOP.match(staff, pos):
            direction, slot = match.groups()
            expected = "u" if direction in "uh" else "l"
            if beams.pop(slot, None) != expected:
                raise ValueError("unmatched beam ending")
        elif match := CURVE_START.match(staff, pos):
            kind, slot = match.groups()
            if slot in curves:
                raise ValueError("tie or slur already open")
            curves[slot] = kind
        elif match := TIE_END.match(staff, pos) or SLUR_END.match(staff, pos):
            kind, slot = match.groups()
            if curves.pop(slot, None) != kind:
                raise ValueError("unmatched tie or slur ending")
        else:
            raise ValueError("unsupported MusiXTeX command or argument")
        pos = match.end()


def score_source(tex):
    if not tex or len(tex) > 512:
        raise ValueError("use one short MusiXTeX excerpt per line")
    prefix = SETTINGS.match(tex)
    settings = prefix.group()
    music = tex[prefix.end() :]
    paired = bool(prefix["pair"])
    if paired:
        # Keep a grand staff within the same preview height as a single staff.
        settings = "\\smallmusicsize\n" + settings
    beams, curves = {}, {}
    for bar in music.split(r"\bar"):
        if not bar:
            raise ValueError("empty measure")
        pos = 0
        while pos < len(bar):
            group = GROUP.match(bar, pos)
            if not group:
                raise ValueError(r"expected MusiXTeX groups like \Notes\qa{cdef}\en")
            staves = group[1].split("|")
            if len(staves) != (2 if paired else 1):
                raise ValueError("staff count does not match the score settings")
            for staff in staves:
                check_staff(staff, beams, curves)
            pos = group.end()
    if beams or curves:
        raise ValueError("unclosed beam, tie or slur")
    return SCORE_TEMPLATE.replace("SETTINGS", settings).replace("NOTATION", music)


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


def run(folder, *args, score=False):
    env = {
        "PATH": TOOL_PATH,
        "HOME": str(folder),
        "openin_any": "p",
        "openout_any": "p",
    }
    if score:
        data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
        texmf = data / "kitty-codex-latex/texmf"
        if texmf.is_dir():
            env["TEXMFHOME"] = str(texmf.absolute())
    result = subprocess.run(
        args,
        check=False,
        cwd=folder,
        capture_output=True,
        timeout=12,
        env=env,
    )
    if result.returncode:
        message = (result.stdout + result.stderr).decode(errors="replace")
        raise ValueError(f"{args[0]} failed: {message[-450:]}")


def typeset(source, work, score):
    (work / "math.tex").write_text(source)
    run(
        work,
        "latex",
        "-no-shell-escape",
        "-halt-on-error",
        "-interaction=nonstopmode",
        "math.tex",
        score=score,
    )
    run(
        work,
        "dvisvgm",
        *(["--fontmap=+musix.map"] if score else []),
        "--no-fonts",
        "--exact",
        "--bbox=3pt",
        "-o",
        "math.svg",
        "math.dvi",
        score=score,
    )
    box = ElementTree.parse(work / "math.svg").getroot().attrib["viewBox"]
    # SVG points to CSS pixels, zoom 2.55, four samples per axis.
    width, height = (math.ceil(float(n) * 3.4) for n in box.split()[2:])
    limit = 768 if width >= 2 * height else 480 if width >= 1.01 * height else 400
    if width > limit or height > 240:
        hint = (
            "Split the score at a bar."
            if score
            else "Split at a logical step or use display TeX."
        )
        raise ValueError(f"{width}x{height} exceeds {limit}x240. {hint}")
    return work / "math.svg"


def render(tex, cache, *, score=False):
    if score:
        source = score_source(tex)
        alt = f"MusiXTeX `{tex}`"
    else:
        alt = "$$" + validate(tex) + "$$"
        source = TEMPLATE.replace("FORMULA", tex)
    key = hashlib.sha256(Path(__file__).read_bytes() + source.encode()).hexdigest()[:24]
    target = cache / f"{key}.png"
    if not target.is_file():
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            work = Path(tmp)
            typeset(source, work, score)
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
    return f"![{alt}]({target})"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--score", action="store_true", help="render MusiXTeX excerpts")
    mode.add_argument(
        "--score-svg", action="store_true", help="write one score as SVG for the reader"
    )
    args = parser.parse_args()
    if args.score_svg:
        try:
            source = score_source(sys.stdin.read(513))
            with tempfile.TemporaryDirectory() as tmp:
                sys.stdout.buffer.write(typeset(source, Path(tmp), True).read_bytes())
        except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
            sys.exit(str(exc))
        return

    root = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    cache = root.absolute() / "codex/math-render"
    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    for number, line in enumerate(sys.stdin, 1):
        if line.strip():
            try:
                print(render(line.strip(), cache, score=args.score), flush=True)
            except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
                sys.exit(f"Line {number}: {exc}")


if __name__ == "__main__":
    main()

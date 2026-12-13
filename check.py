"""Check the local toolchain. Never edit Kitty or Codex configuration."""

import argparse
import runpy
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
READER = ROOT / "reader/math_reader.py"
RENDERER = ROOT / "skills/math-render/scripts/render.py"
SAMPLE = r"\frac{1}{2}"
SCORE = (
    r"\setstaffs1{2}\setclef1{60}\Notes\ha{L}\sk\sk\sk\ha{N}|"
    r"\zchar{-6}{\mf}\ibu0c2\qb0{cde}\tqu0f\ha{g}\en"
)


def tool(*names, path=None, optional=False):
    for name in names:
        found = shutil.which(name, path=path)
        if found:
            print(f"OK   {name} at {found}")
            return True
    print("WARN" if optional else "FAIL", "Missing", " or ".join(names))
    return optional


def image_alt(score):
    return f"MusiXTeX `{SCORE}`" if score else "$$" + SAMPLE + "$$"


def check_skill(score):
    renderer = runpy.run_path(str(RENDERER))
    path = renderer["TOOL_PATH"]
    checks = [tool(name, path=path) for name in ("latex", "dvisvgm", "rsvg-convert")]
    checks.append(tool("magick", "convert", path=path))
    if not all(checks):
        return None
    with tempfile.TemporaryDirectory() as folder:
        try:
            example = SCORE if score else SAMPLE
            markdown = renderer["render"](example, Path(folder), score=score)
            png = next(Path(folder).glob("*.png")).read_bytes()
        except (OSError, ValueError, subprocess.SubprocessError, StopIteration) as exc:
            print("FAIL Rendering failed", exc)
            return None
        if not (
            png.startswith(b"\x89PNG\r\n\x1a\n")
            and png[25:26] == b"\x06"
            and markdown.startswith(f"![{image_alt(score)}](")
        ):
            print("FAIL Expected an RGBA PNG with LaTeX alt text")
            return None
        print("OK   TeX to RGBA PNG and Markdown")
        return markdown


def check_reader(markdown, score):
    if sys.platform != "linux":
        print("FAIL Automatic history requires Linux /proc")
        return False
    try:
        reader = runpy.run_path(str(READER))
    except (ImportError, OSError) as exc:
        print("FAIL Check PyQt6, PyQt6-WebEngine and reader files", exc)
        return False
    print("OK   PyQt6 and Qt WebEngine imports")
    path = reader["TOOL_PATH"]
    tool("wl-paste", path=path, optional=True)
    if not tool("pandoc", path=path):
        return False
    html = reader["document"](markdown)
    if score:
        if 'src="data:image/svg+xml;base64,' not in html or SCORE not in html:
            print("FAIL Score recovery failed. Check MusiXTeX and its fonts.")
            return False
        print("OK   Reader recovered the score without a PNG")
        return True
    if "<mfrac" not in html or SAMPLE not in html or "<img" in html:
        print("FAIL Pandoc did not recover MathML. Check --sandbox and MathML support.")
        return False
    print("OK   Reader recovered a fraction and its LaTeX without a PNG")
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--score", action="store_true", help="also test MusiXTeX")
    parser.add_argument(
        "--only", choices=["reader", "skill"], help="Check one component"
    )
    parser.add_argument(
        "--binding", metavar="KEY", help="Print a Kitty map for a key you choose"
    )
    args = parser.parse_args()
    if args.binding is not None and (
        not args.binding
        or any(c.isspace() for c in args.binding)
        or args.only == "skill"
    ):
        parser.error("--binding needs a Kitty key combination and the reader")
    ok = tool("kitty")
    ok = tool("codex") and ok
    for score in [False, True] if args.score else [False]:
        markdown = None
        if args.only != "reader":
            markdown = check_skill(score)
            ok = bool(markdown) and ok
        if args.only != "skill":
            # The renderer's temporary directory is already gone.
            sample = markdown or f"![{image_alt(score)}](/missing.png)"
            ok = check_reader(sample, score) and ok
    if ok and args.binding:
        print("\n# Optional line for kitty.conf")
        print(
            f"map {args.binding} launch --type=overlay --stdin-source=@screen_scrollback "
            + shlex.join([sys.executable, "-I", str(READER)])
        )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

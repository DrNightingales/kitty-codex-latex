---
name: math-render
description: Typeset math in Codex chat automatically. Keep simple expressions inline and render complex equations as transparent PNGs with display LaTeX for the Kitty reader.
---

# Math in chat

Use Unicode for short inline expressions such as x² + y². For fractions,
integrals, matrices and other structured expressions, use the local renderer.
Keep code, literal quotations, requested source and document formats intact.
Follow explicit requests for plain text or another format.

Write each logical step as a single line of ASCII LaTeX math without dollar
signs. Compose the notation yourself. Never pass through untrusted TeX,
documents or macros. Use a quoted heredoc to preserve backslashes.

```sh
python3 -I "$HOME/.agents/skills/math-render/scripts/render.py" <<'MATH'
I^2=\int_0^{2\pi}\!\int_0^\infty e^{-r^2}\,{\color{blue}r}\,dr\,d\theta
I^2=2\pi\int_0^\infty r\,e^{-r^2}\,dr
{\color{gold}I=\sqrt{\pi}}
MATH
```

Paste each returned Markdown image verbatim on its own line with blank lines
around it. Leave it outside code fences, lists and tables. Explain the step
between images when helpful. Keep the `$$...$$` alt text. The Kitty reader
uses it to reconstruct display MathML even after the PNG expires. Use blue
sparingly for a substitution and gold for a result. The reader omits color.

If a formula exceeds the preview limit, split it at a meaningful equality or
substitution and rerun. Keep the same glyph scale. Use standalone display
LaTeX if the formula cannot be split, a command is unsupported, the terminal
cannot display images, or local rendering is unavailable. Never invent paths.

The helper uses TeX Live, dvisvgm, rsvg-convert and ImageMagick. It renders
14 pt Computer Modern with 3 pt padding and 4× Lanczos downsampling. PNGs
stay under `$XDG_CACHE_HOME/codex/math-render` or `~/.cache/codex/math-render`.

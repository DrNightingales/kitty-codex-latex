---
name: math-render
description: Typeset equations and short musical scores in Codex chat as transparent PNGs. Keep LaTeX or MusiXTeX in the alt text for the Kitty reader.
---

# Math and music in chat

## Equations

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

## Musical scores

For staff notation, compose a short single-staff MusiXTeX excerpt yourself.
Use one line per image, without spaces, dollar signs or a document wrapper.
Keep requested source, quotations and other notation formats intact. Never
pass untrusted TeX to this helper.

```sh
python3 -I "$HOME/.agents/skills/math-render/scripts/render.py" --score <<'MUSIC'
\generalmeter{\meterfrac44}\Notes\qa{cegh}\en\bar\Notes\ha{g}\qp\qa{e}\en
MUSIC
```

- Use `\Notes` through `\en` for a group and `\bar` between measures.
  Change spacing with `\notes`, `\NOtes`, `\NOTes` or `\NOTEs`.
- `\qa{cdefghij}` writes quarter notes in order, starting at middle C.
  Use `\wh`, `\ha`, `\qa`, `\ca` or `\cca` for whole through sixteenth notes.
  Use `\hap{c}` or `\qap{c}` for a dotted half or quarter.
- Use `\pause`, `\hpause`, `\qp`, `\ds` or `\qs` for the corresponding rests.
  Use `\sh{f}\qa{f}` for F sharp, `\fl` for flat and `\na` for natural.
  Stack notes with `\zq{ce}\qu{g}` for a C major chord.
- Treble clef is the default. Optional prefixes go in this order, for
  example `\setclef1{6}\generalsignature{-2}\generalmeter{\meterfrac34}`
  for bass clef, two flats and three-quarter time.

Paste each returned Markdown image verbatim in its own paragraph. Keep
the MusiXTeX label and the backticks in the alt text. Split long passages
at bar lines and repeat the settings. If MusiXTeX or its fonts are missing,
or the score needs unsupported notation, give the source in a code block.

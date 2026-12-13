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

For staff notation, compose a short MusiXTeX excerpt for one or two staves.
Write the music yourself. Use up to 512 characters per line, one image per
line. Omit spaces, dollar signs and the document wrapper.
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

### Beams and tuplets

Open an upward beam with `\ibu0c2`. The arguments are the beam ID,
starting pitch and slope. Use `\ibl` for downward stems. Double the `b`
for sixteenths. Write a negative slope in braces, as in `\ibbl0j{-2}`.
Use `\qb` for notes on the beam and `\tqu` or `\tql` for its last note.
The first line below ends with `\tqu`. The second uses the equivalent
`\tbu` followed by `\qb`.

Place `\triolet{n}` above a triplet or `\xtuplet5p` above a quintuplet.
The last pitch sets the number's height. For `\xtuplet` use 2 through 9.
Count the notes and set their spacing yourself.

```tex
\Notes\triolet{n}\ibu0c2\qb0{cd}\tqu0e\en
\notes\xtuplet5p\ibbu0c2\qb0{cdef}\tbu0\qb0g\en
```

### Ties and slurs

Start a tie with `\itieu` above or `\itied` below the note. End it with
`\ttie` before the same pitch. For a slur, use `\isluru` or `\islurd`
and give `\tslur` the ending pitch. Use IDs 0 through 5. Ties and slurs
share IDs. Beams have their own set. Close each before the excerpt ends.

```tex
\Notes\itied0c\qu{c}\en\bar\Notes\ttie0\qu{c}\islurd0d\qu{de}\tslur0f\qu{f}\en
```

### Articulations and dynamics

Put the mark before its note. The first example shows an accent, tenuto,
staccato and marcato. Replace the initial `u` with `l` for marks below.
For dynamics, `\zchar{-5}{\mp}` places mezzo piano five staff steps
below the bottom line. Adjust the height to clear the stems. Use `\p`
through `\pppp`, `\f` through `\ffff`, `\mp`, `\mf`, `\fp`, `\sF`,
`\sfz` or `\sfzp` inside the second argument.

```tex
\Notes\usf{j}\ql{j}\ust{k}\ql{k}\upz{l}\ql{l}\usfz{m}\ql{m}\en
\Notes\zchar{-5}{\mp}\qa{ef}\zchar{-5}{\sfz}\qa{gh}\en
```

### Voices and staves

For two voices on one staff, place a note without advancing time, then
write the other voice at the same position. Use `\zhl`, `\zql` or `\zcl`
for downward stems and `\zhu`, `\zqu` or `\zcu` for upward stems.
Use `\zqb` for a beamed note. In the first line the lower voice holds
a half note while the upper voice plays two quarters.

For two staves, put `\setstaffs1{2}` before the clefs. Write the lower
staff first, then `|` and the upper staff in every group. `\setclef1{60}`
gives bass below and treble above. Use `\sk` to advance one position
without printing a note. In the second line it aligns the second bass
note with the third treble note.

```tex
\Notes\zhl{e}\qu{ij}\zql{f}\qu{k}\zql{g}\qu{l}\en
\setstaffs1{2}\setclef1{60}\Notes\ha{L}\sk\ha{N}|\qa{efgh}\en
```

Paste each returned Markdown image verbatim in its own paragraph. Keep
the MusiXTeX label and the backticks in the alt text. Split long passages
at bar lines and repeat the settings. If MusiXTeX or its fonts are missing,
or the score needs unsupported notation, give the source in a code block.

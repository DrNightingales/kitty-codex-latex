# kitty-codex-latex

[MIT license](LICENSE) · [Agent setup guide](AGENTS.md) · [Demo](reader/demo.md)

Read typeset math and short musical scores in Codex CLI. Open a finished
reply in a scrollable Kitty overlay. Use either part on its own or install both.

| Component | What you get |
| --- | --- |
| [Codex skill](skills/math-render/SKILL.md) | Transparent PNGs with LaTeX or MusiXTeX in the alt text. |
| [Kitty reader](reader/) | Pandoc converts Markdown to HTML and MathML. Qt draws the reply over the terminal. Browse older replies, jump to formulas or scores, and copy LaTeX or code. |

The reader also accepts ordinary display LaTeX. It can reconstruct a formula
after its PNG has disappeared. The default colors suit dark backgrounds.

**Setting this up with Codex?** Open this checkout in Codex and ask it to
follow [AGENTS.md](AGENTS.md). Tell it which components you want, whether to
render math automatically and which key, if any, should open the reader.

## 1. Get the files and dependencies

Keep the checkout in a permanent location. Clone your copy with
`git clone <repository-url> kitty-codex-latex` or transfer the directory.
For an offline transfer, run `git bundle create ../kitty-codex-latex.bundle --all`
inside the source checkout. Copy the bundle to the other machine and run
`git clone kitty-codex-latex.bundle kitty-codex-latex` there.

Run the remaining commands from the repository root in a Linux shell.
The checker leaves your settings alone.

| Needed for | Dependencies |
| --- | --- |
| Both | [Kitty](https://sw.kovidgoyal.net/kitty/binary/), [Codex CLI](https://developers.openai.com/codex/cli/) on the same machine and Python 3.10 or later. Run `codex` and sign in on the destination machine. |
| Reader | Linux, **Pandoc** with `--sandbox` and MathML output, PyQt6 and PyQt6-WebEngine with a recent Chromium engine. Automatic history needs readable `/proc` and local Codex JSONL logs. |
| Chat PNGs | TeX Live with `latex`, `fix-cm`, `amsmath`, `amssymb`, `xcolor` and Computer Modern fonts, plus `dvisvgm`, `rsvg-convert` from librsvg and ImageMagick `magick` or `convert`. |
| Musical scores | [MusiXTeX](https://ctan.org/pkg/musixtex) and its fonts, `latex`, `xcolor` and `dvisvgm`. Use `texlive-music` on Arch or CachyOS. Chat also needs the PNG tools above. |
| Optional | `wl-paste` from wl-clipboard for manual Wayland clipboard input. Latin Modern Math, IBM Plex Sans and Fira Code Nerd Font Mono match the reader's CSS. Fontconfig falls back to installed fonts. |

The Arch and CachyOS command below covers both components for math.
Add `texlive-music` for scores. Install Codex CLI separately using the link above.

```sh
sudo pacman -S --needed kitty python pandoc-cli python-pyqt6 python-pyqt6-webengine \
  texlive-bin texlive-basic texlive-latex texlive-latexrecommended \
  texlive-fontsrecommended dvisvgm librsvg imagemagick
```

Optional Arch packages are `wl-clipboard`, `ttf-ibm-plex` and `ttf-firacode-nerd`.
Other distributions split TeX Live and Qt differently. Match the executables
and Python imports above. Helpers look for system tools in `/usr/local/bin`,
`/usr/bin` and `/bin`. Use the Python interpreter that owns the Qt bindings.
For a virtual environment, substitute its Python path in the commands below.
Python's `-I` flag excludes packages installed only in the user site.

```sh
kitty --version
codex --version
python3 -IB check.py
```

Use `--only reader` or `--only skill` for a partial setup. The check runs a
sample in a temporary directory. With both components it creates an RGBA PNG,
deletes it and checks whether Pandoc recovers the fraction from its alt text.
It never reads your conversations or clipboard.

## 2. Try the reader without changing Kitty

```sh
kitty python3 -I "$PWD/reader/math_reader.py" --demo
```

A separate Kitty window should show a fraction and a numbered Python listing.
Press `f` to highlight the fraction, `x` to jump to code, `?` for help and
`q` to exit. Enter copies the current target to the system clipboard.
The [demo](reader/demo.md) skips session discovery.

## 3. Connect the reader to Kitty

Choose an unused key or key sequence. There is no default binding. The
following command prompts for your choice and **prints** a mapping with the
absolute Python and reader paths.

```sh
printf 'Kitty key or sequence: '
read -r binding
python3 -IB check.py --only reader --binding "$binding"
```

Use [Kitty key syntax](https://sw.kovidgoyal.net/kitty/mapping/), for example
`ctrl+shift+f9` or a sequence such as `ctrl+f9>m`. Check for collisions in
`kitty.conf` and its includes. The checker does not inspect existing bindings.

Copy only the printed `map` line into your active Kitty config. Normally this
is `~/.config/kitty/kitty.conf`. Respect `KITTY_CONFIG_DIRECTORY`,
`XDG_CONFIG_HOME` or a custom `kitty --config` path. Reload the config or
open a fresh Kitty process. No remote control, global theme change or extra
copy shortcut is required.

The [launch action](https://sw.kovidgoyal.net/kitty/launch/) passes the screen
and scrollback to the reader. If you use a custom `CODEX_HOME`, make sure the
Kitty process also sees it. A variable set only in an interactive shell may
be missing from a GUI-launched Kitty.

### Optional local images

The reader shows image captions by default. To display screenshots and other
local pictures too, append `--show-images` after the script path in the
generated Kitty mapping, then reload Kitty. For example, the command at
the end of the mapping might look like this:

```sh
/usr/bin/python3 -I /path/to/reader/math_reader.py --show-images
```

Use Markdown such as `![Settings](</tmp/Settings panel.png>)`. For a reply
from session history, the reader resolves `![Chart](outputs/chart.png)`
against the working directory recorded for that turn. It falls back to the
session directory if needed. Relative paths with `..` are skipped. For pasted
Markdown or replies without a recorded directory, use an absolute path.
The reader also accepts `file:///…` and `sandbox:/…` when the file exists
on this machine. It supports PNG, JPEG, GIF and WebP through Qt's installed
image plugins. It skips missing files, symlinks, remote URLs and supplied
data URLs. A page can request up to eight local pictures with a combined
limit of 12 MiB and 16 megapixels. Captions remain visible if loading fails.
Standalone formulas and MusiXTeX scores still use their source captions.

Enable this only for trusted replies and clipboard text. While enabled,
opening a page can display local images named in its Markdown. Remove the
flag to restore the default.

## 4. Add the Codex skill

Link the bundled skill into the [user skill directory](https://developers.openai.com/codex/skills/).
Check for an existing `math-render` skill first, including any legacy copy
under `$CODEX_HOME/skills`. Keep one active copy. This Linux command refuses
to replace an existing destination.

```sh
mkdir -p "$HOME/.agents/skills"
ln -sT "$PWD/skills/math-render" "$HOME/.agents/skills/math-render"
```

For on-demand use, start a fresh Codex session and mention `$math-render`
in a prompt. For automatic rendering, merge [codex/always-on.md](codex/always-on.md)
once into the effective [Codex instructions](https://developers.openai.com/codex/guides/agents-md/).
Use `${CODEX_HOME:-$HOME/.codex}/AGENTS.md` unless an active
`AGENTS.override.md` takes precedence. For one project, use its instruction
file instead. Preserve the existing rules. The repo's root `AGENTS.md` is
a setup guide and should stay in this checkout.

Test the helper directly. Expect a Markdown image line with display LaTeX
and a real local PNG path.

```sh
python3 -I "$HOME/.agents/skills/math-render/scripts/render.py" <<'MATH'
\frac{1}{2}+\frac{1}{3}=\frac{5}{6}
MATH
```

The renderer accepts a restricted set of ASCII math commands, one expression
per line. Only give it math you composed or reviewed. It disables shell escape.
Split oversized formulas into steps. If your CLI cannot display local images
or a command is unsupported, use standalone display LaTeX in the reader.

## 5. Typeset a short score

For example, try two measures in four-four time. The first measure has
four quarter notes. The second has a half note, a quarter rest and a
quarter note.

```sh
python3 -IB check.py --score
python3 -I skills/math-render/scripts/render.py --score <<'MUSIC'
\generalmeter{\meterfrac44}\Notes\qa{cegh}\en\bar\Notes\ha{g}\qp\qa{e}\en
MUSIC
```

Use one single-staff excerpt per line, up to 512 characters. The helper
wraps each excerpt in `\startextract` and `\endextract`. The [skill guide](skills/math-render/SKILL.md#musical-scores)
covers pitches, chords, rests and optional clef, key and meter settings.
Split long passages at bar lines. The renderer does not check the beat count.

Keep each Markdown image in its own paragraph. The reader runs the
bundled `skills/math-render/scripts/render.py` on the MusiXTeX caption
to make a fresh SVG. It needs that file even for a reader-only setup.
It ignores the image path. To bound preview time and size, it tries up
to six scores per reply within six seconds. If rendering fails or a limit
is reached, the source stays visible. Formula-only use needs no music packages.

A private TeX tree at `$XDG_DATA_HOME/kitty-codex-latex/texmf`
(default `~/.local/share/kitty-codex-latex/texmf`) also works. The helper
uses it only for scores. Keep the TeX Live directory layout for the macros,
font metrics, Type 1 fonts and `musix.map`.

## 6. Check the combined setup

Start Codex in Kitty and try this prompt. Omit the skill name to test the
automatic rule.

> Use $math-render. Show how to add one half and one third. Include a heading,
> a typeset equation and a Python code block using fractions.Fraction.

Wait for the reply to finish. Open the reader with your chosen shortcut.
Check that the fraction renders and that copying the code excludes line numbers.
The controls below apply only while the reader is open.

| Reader keys | Action |
| --- | --- |
| `?`, `q` or `Esc` | Toggle help, close help or cancel a selection. Outside help and selection, `q` or `Esc` closes the reader. |
| `j` / `k`, arrows, wheel | Scroll. Use `h` / `l` to pan wide content. |
| `Space` / `b`, `Ctrl+D` / `Ctrl+U` | Move one page or half a page. |
| `g` / `G`, `+` / `-` / `0` | Jump to the top or bottom, zoom in or out, reset zoom. |
| `[` / `]` | Previous or next completed reply in this session. |
| `n` / `p`, `f` / `F`, `x` / `X` | Jump between headings, between formulas and scores, or between code blocks. |
| `Tab` / `Shift+Tab` | Visit all three kinds in reading order. |
| `Enter` | Copy the selection or current jump target. Formulas and scores copy as TeX source. |
| `v` / `Shift+V` | Select characters or whole logical lines. Extend with `j` / `k`. Each display formula or score counts as one item. |
| Click a link | Open an HTTP(S) link in the default browser with `xdg-open`, or jump to a `#section` in the reply. Drag to select text instead. |
| `y`, drag, Copy button | Copy a selection, copy on mouse release or copy the whole listing. |
| `c` | Read Markdown from the Wayland clipboard. This replaces the preview. |

## If something goes wrong

- **No match.** The reader compares the end of the scrollback with up to 20
  recent replies per open local Codex log. A tie or a very short reply can
  prevent a match. It checks `$CODEX_HOME/sessions` or `~/.codex/sessions`
  and the XDG Codex sessions directory. With SSH, hidden process descriptors
  or a different log format, copy the reply as Markdown via `/copy`, reopen
  the reader and press `c` on Wayland.
- **History.** The reader loads older pages on demand with `[`, including
  replies before compaction if they remain in the same log. It snapshots
  the log when opened. Reopen for new replies. Preview size is 256 KiB per
  reply.
- **No formulas.** Run `python3 -IB check.py`. If TeX reports a missing file,
  use `kpsewhich xcolor.sty` or substitute the missing filename. Check that the
  sandbox permits the skill to write to `${XDG_CACHE_HOME:-$HOME/.cache}/codex/math-render`.
  PNGs can remain there after the session.
- **Fonts or color.** The reader uses a private [Fontconfig file](reader/math_fonts.conf)
  unless `FONTCONFIG_FILE` is already set. Adjust [the CSS](reader/math_reader.css)
  for your display. The transparent reader inherits Kitty's background.
- **Clipboard.** Copy uses OSC 52. Check your terminal's clipboard write
  policy. Manual clipboard input is optional and separate from copy.

The reader processes scrollback and local session text on this machine.
It uses Pandoc's sandbox, removes supplied image tags and disables page
scripts and external resources. With `--show-images`, the reader sends
local raster data to the isolated Qt context. WebEngine still has no direct
file or network access. Only the local helper generates score images.
The helper checks each score command and argument before running LaTeX
with shell escape disabled. The reader runs its selection code in an
isolated Qt context.
Treat local logs and cached PNGs as private.

## Updates, tests and removal

Review changes before updating the checkout. The mapping and skill link
point into it. If you move it, regenerate the mapping and update the link.

```sh
python3 -IB -m unittest discover -s reader -p test_math_reader.py
python3 -IB -m unittest discover -s skills/math-render/scripts
```

The tests use offscreen Qt, simulated terminal input and a mock clipboard.
The reference system used CachyOS, Kitty 0.51.1, Codex CLI 0.177.3,
Python 3.14 and Pandoc 3.11. Other distributions need local verification.

To uninstall, remove your one Kitty mapping and any optional math instruction
you added. Check `readlink "$HOME/.agents/skills/math-render"` and unlink
only the symlink pointing here. Reload Kitty and start a fresh Codex session.
You can remove the generated PNGs separately.

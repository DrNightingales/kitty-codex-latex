# Setting up kitty-codex-latex

Follow this guide when the user asks to set up the reader or skill. For a
code review or development task, leave the host configuration alone.
[README.md](README.md) contains the dependency table, controls and manual steps.
Run commands from this repository's root.

## Inspect the destination

1. Determine the requested scope. The overlay and PNG skill work independently.
   Use the user's choice of shortcut and instruction scope. If unspecified,
   complete the checks first. Leave the shortcut unbound and the skill
   on demand until the user chooses otherwise.
2. Check the OS, `kitty --version`, `codex --version` and `python3 --version`.
   Use a local Linux desktop for the full setup. Automatic history requires
   readable `/proc` and open local Codex JSONL session files. A separate SSH
   host or WSL instance may not share those processes or files with Kitty.
3. Identify the active Kitty config and includes, `CODEX_HOME` (default
   `~/.codex`), any `AGENTS.override.md` and existing `math-render` skill.
   Respect XDG settings, custom paths and local dotfile rules. Check Git
   status where applicable. Inspect only relevant settings. Do not copy
   credentials, logs, caches, personal configs or unrelated keymaps.
4. Use a permanent checkout path. The reader needs its adjacent CSS, JS,
   Fontconfig file and demo. The skill needs its entire directory.

## Check dependencies

Run `python3 -IB check.py` for both parts or append `--only reader` or
`--only skill`. The checker only writes temporary test data. Report missing
requirements by component. For scores, add `--score` to the check. Keep
the bundled renderer in place for the reader and check MusiXTeX and its
fonts. Music support is optional for formula-only setups.

- The reader needs Pandoc with sandbox and MathML support, PyQt6 and
  PyQt6-WebEngine. Use a Python 3.10+ interpreter that can import them with
  `-I`. Clipboard input via `c` additionally needs Wayland and `wl-paste`.
- The skill needs TeX Live, `latex`, `dvisvgm`, `rsvg-convert` and ImageMagick.
  Match the TeX files and commands in the README to the destination's package
  manager. Keep the renderer's command restrictions and disabled shell escape.
- Check package names on the host. Use the Arch example only on compatible
  systems. Follow local authorization rules for system packages, GUI actions
  and elevated commands. Never disable a sandbox to make a test pass.

## Install only the requested parts

**Reader.** If the user supplied a key, check existing mappings and prefixes.
Run the following with `binding` set to the chosen key or sequence.

```sh
python3 -IB check.py --only reader --binding "$binding"
```

Review the printed `map` line and merge that line once into the active Kitty
config or its user-managed include. Preserve existing mappings. If there is a
collision, leave it unchanged and ask for another key. If the correct mapping
already exists, skip the edit. Do not enable remote control or change the
theme, opacity or clipboard permissions. Reload only the affected config
when appropriate. Without a binding, the standalone demo still works.

**Skill.** Check both regular files and symlinks at the destination. If it
already resolves to this checkout, skip it. If another skill occupies this
name, preserve it and report the conflict. Otherwise, on Linux run

```sh
mkdir -p "$HOME/.agents/skills"
ln -sT "$PWD/skills/math-render" "$HOME/.agents/skills/math-render"
```

**Automatic use.** Only when requested, merge the contents of
[codex/always-on.md](codex/always-on.md) once into the effective instruction
file for the selected scope. Preserve existing text. For user-wide use,
check `${CODEX_HOME:-$HOME/.codex}/AGENTS.override.md` before `AGENTS.md`.
For project scope, use that project's active instructions. Never install this
setup guide as the user's global instructions.

## Verify and report

1. Rerun the selected checks. For the reader, run
   `python3 -IB -m unittest discover -s reader -p test_math_reader.py`.
   These tests mock clipboard writes. If a GUI test is appropriate, run
   `kitty python3 -I "$PWD/reader/math_reader.py" --demo`. Verify the
   fraction, code listing, jump keys and help. Copying in the real reader
   changes the user's clipboard.
2. For the installed skill, test the actual link using a quoted heredoc.

   ```sh
   python3 -I "$HOME/.agents/skills/math-render/scripts/render.py" <<'MATH'
   \frac{1}{2}+\frac{1}{3}=\frac{5}{6}
   MATH
   ```

   Expect a real PNG and a Markdown image with the source in its alt text.
3. In a fresh Codex session, use the README test prompt when authorized.
   Check the chosen overlay shortcut on a finished reply, then `[` and `]`
   if multiple replies exist. If testing only offscreen, say so.
4. Report changed paths, dependencies installed or missing, shortcut and skill
   scope, successful checks, untested behavior and how to undo each change.
   Remove only the specific mapping, instruction block and verified link
   created for this setup when the user requests removal.

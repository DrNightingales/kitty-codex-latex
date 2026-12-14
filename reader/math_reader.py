"""Show a completed local Codex reply in a Kitty graphics overlay."""

import argparse
import base64
import html
import json
import mmap
import os
import re
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import termios
import time
import tty
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from fcntl import ioctl
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote, urlsplit

from PyQt6.QtCore import (
    QBuffer,
    QByteArray,
    QEvent,
    QIODevice,
    QMimeDatabase,
    QProcess,
    QProcessEnvironment,
    QSocketNotifier,
    Qt,
    QTimer,
    QtMsgType,
    QUrl,
    qFormatLogMessage,
    qInstallMessageHandler,
)
from PyQt6.QtGui import QColor, QImage, QImageReader
from PyQt6.QtWebEngineCore import (
    QWebEnginePage,
    QWebEngineProfile,
    QWebEngineSettings,
)
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import QApplication

CSS = Path(__file__).with_suffix(".css").read_text()
SCORE_RENDERER = (
    Path(__file__).resolve().parents[1] / "skills/math-render/scripts/render.py"
)
SCORE_CAPTION = re.compile(
    r'<figcaption(?: aria-hidden="true")?>MusiXTeX <code>([^<]{1,512})</code></figcaption>'
)
FORMAT = (
    "markdown-raw_tex-raw_html-raw_attribute-yaml_metadata_block"
    "+tex_math_single_backslash+autolink_bare_uris"
)
MAX_INPUT = 256 * 1024
TOOL_PATH = "/usr/local/bin:/usr/bin:/bin"
PANDOC = shutil.which("pandoc", path=TOOL_PATH)
WL_PASTE = shutil.which("wl-paste", path=TOOL_PATH)
XDG_OPEN = shutil.which("xdg-open", path=TOOL_PATH)
DESKTOP_ENV = QProcessEnvironment.systemEnvironment()


def open_sessions():
    """Only consider local rollouts that a running Codex process still owns."""
    home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
    roots = {
        (home / "sessions").resolve(),
        (
            Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
            / "codex/sessions"
        ).resolve(),
    }
    found = set()
    for proc in Path("/proc").glob("[0-9]*"):
        try:
            if (
                proc.stat().st_uid != os.getuid()
                or (proc / "comm").read_text().strip() != "codex"
            ):
                continue
            for fd in (proc / "fd").iterdir():
                try:
                    path = fd.readlink()
                except OSError:
                    continue
                if path.match("rollout-*.jsonl") and any(
                    path.is_relative_to(r) for r in roots
                ):
                    found.add(path)
        except OSError:
            continue
    return found


class SessionReply(str):
    """Keep Markdown as text for matching, with the originating turn's directory."""

    def __new__(cls, text, cwd):
        reply = super().__new__(cls, text)
        reply.cwd = cwd
        return reply


def reply_directory(log, before):
    # The turn may start on a previous history page. Skip tool payloads.
    while before > 0:
        end = before - 1
        start = log.rfind(b"\n", 0, end) + 1
        before = start
        header = log[start : min(start + 128, end)]
        if b'"turn_context"' not in header and b'"session_meta"' not in header:
            continue
        try:
            event = json.loads(log[start:end])
        except (ValueError, RecursionError):
            continue
        match event:
            case {
                "type": "turn_context" | "session_meta",
                "payload": {"cwd": str(cwd)},
            }:
                if Path(cwd).is_absolute() and "\0" not in cwd:
                    return Path(cwd)
                return None
    return None


def session_reply(log, start, text):
    if "![" in text:
        return SessionReply(text, reply_directory(log, start))
    return text


def replies(log, start, end):
    # Assign a record to the page containing its first byte, even if it
    # crosses a page boundary. Skip large image/tool records without decoding.
    if start:
        boundary = log.find(b"\n", start - 1, end)
        if boundary < 0:
            return
        start = boundary + 1
    while start < end:
        stop = log.find(b"\n", start)
        if stop < 0:
            stop = len(log)
        if log.find(b'"task_complete"', start, stop) >= 0:
            try:
                event = json.loads(log[start:stop])
            except (ValueError, RecursionError):
                event = {}
            match event:
                case {
                    "type": "event_msg",
                    "payload": {
                        "type": "task_complete",
                        "last_agent_message": str(text),
                    },
                } if text.strip():
                    yield session_reply(log, start, text)
        start = stop + 1


def reply_pages(path, page_size=8 * 1024**2):
    """Read the newest nonempty page first. Keep replies in reading order."""
    try:
        with path.open("rb") as stream:
            if not os.fstat(stream.fileno()).st_size:
                return
            with mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as log:
                end = len(log)
                while end:
                    start = max(0, end - page_size)
                    page = list(replies(log, start, end))
                    if page:
                        yield page
                    end = start
    except OSError:
        return


def words(text):
    return " ".join(re.findall(r"[^\W_]+", text.casefold()))


def match_reply(screen, sessions):
    # Terminals wrap prose and drop Markdown punctuation. Match short phrases
    # near the bottom, never file modification times or just the working directory.
    pane = words(screen[-32000:]).split()
    if not pane:
        return [], 0, iter(())
    positions = {}
    matches = []
    for path in sessions:
        older = reply_pages(path)
        history = next(older, [])
        # Limit the matching work, never the number of browsable replies.
        for index in range(max(0, len(history) - 20), len(history)):
            text = history[index]
            tokens = words(text[-8000:]).split()
            size = min(len(tokens), 6)
            if not size:
                continue
            if size not in positions:
                positions[size] = {
                    " ".join(pane[i : i + size]): i + size
                    for i in range(len(pane) - size + 1)
                }
            phrases = {
                " ".join(tokens[i : i + size]) for i in range(len(tokens) - size + 1)
            }
            hits = [
                positions[size][p]
                for p in phrases
                if len(p) >= 20 and p in positions[size]
            ]
            if hits:
                matches.append((max(hits), len(hits), history, index, older))
    if not matches:
        return [], 0, iter(())
    matches.sort(key=lambda item: item[:2], reverse=True)
    if len(matches) > 1 and matches[0][:2] == matches[1][:2]:
        return [], 0, iter(())
    return matches[0][2:]


@lru_cache(maxsize=1)
def mathml_flag():
    # Pandoc 3.11 deprecates the flag used by older distributions.
    help_text = subprocess.check_output([PANDOC, "--help"], timeout=4)
    return "--math-method=mathml" if b"--math-method" in help_text else "--mathml"


def score_svg(source, timeout):
    return subprocess.check_output(
        [sys.executable, "-IB", SCORE_RENDERER, "--score-svg"],
        input=source.encode(),
        stderr=subprocess.DEVNULL,
        timeout=timeout,
    )


def render_scores(body):
    """Rebuild only explicit score captions. Never load a supplied image URL."""
    deadline = time.monotonic() + 6

    def replace(match):
        source = match[1]
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not source.isascii():
            return match[0]
        try:
            svg = score_svg(source, remaining)
        except (OSError, subprocess.SubprocessError):
            return match[0]
        # Bound the extra data passed to Qt's setHtml.
        if not svg or len(svg) > 64 * 1024:
            return match[0]
        data = base64.b64encode(svg).decode("ascii")
        return (
            f'<img class="reader-score" alt="{html.escape(source)}" '
            f'src="data:image/svg+xml;base64,{data}">'
        )

    return SCORE_CAPTION.sub(replace, body, count=6)


CAPTION = re.compile(r"\s*<figcaption[^>]*>")


def image_slots(body, images, cwd):
    """Keep Pandoc captions and never pass a supplied image tag to WebEngine."""

    def replace(match):
        caption = CAPTION.match(body, match.end())
        if caption:
            start = caption.end()
            if body.startswith(
                ("<math ", '<span class="math ', "MusiXTeX <code>"), start
            ):
                return ""
        alt = re.search(r' alt="([^"]*)"', match[0])
        fallback = "" if caption or not alt else html.escape(html.unescape(alt[1]))
        if images is None or len(images) >= 8:
            return fallback
        source = re.search(r' src="([^"]*)"', match[0])
        if not source:
            return fallback
        path = local_image_path(html.unescape(source[1]), cwd)
        if path is None:
            return fallback
        images.append(path)
        return f'<span data-reader-image="{len(images)-1}">{fallback}</span>'

    return re.sub(r"<img\b[^>]*>", replace, body)


def local_image_path(source, cwd=None):
    try:
        url = urlsplit(source)
        path = Path(unquote(url.path, errors="strict"))
    except ValueError:
        return None
    if (
        url.scheme not in ("", "file", "sandbox")
        or url.netloc
        or "\0" in str(path)
        or path.suffix.lower() not in IMAGE_FORMATS
    ):
        return None
    if not path.is_absolute():
        if url.scheme or cwd is None or ".." in path.parts:
            return None
        path = cwd / path
    return path


IMAGE_FORMATS = {
    ".png": b"png",
    ".jpg": b"jpeg",
    ".jpeg": b"jpeg",
    ".webp": b"webp",
    ".gif": b"gif",
}


def read_image(path, remaining):
    """Bound both file I/O and decoded dimensions, skipping links and non-files."""
    flags = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_NOCTTY
    try:
        if not stat.S_ISREG(path.lstat().st_mode):
            return None
        with os.fdopen(os.open(path, flags), "rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= remaining:
                return None
            data = stream.read(info.st_size)
    except OSError:
        return None
    kind = IMAGE_FORMATS[path.suffix.lower()]
    if QMimeDatabase().mimeTypeForData(data[:512]).name() != "image/" + kind.decode():
        return None
    buffer = QBuffer()
    buffer.setData(data)
    buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    reader = QImageReader(buffer, kind)
    reader.setAutoDetectImageFormat(False)
    size = reader.size()
    if size.isEmpty():
        return None
    return kind.decode(), data, size.width() * size.height()


def load_images(page, images):
    # Keep raster data out of setHtml's 2 MiB limit and the reply cache.
    remaining = 12 * 1024**2
    pixels = 16_000_000
    for index, path in enumerate(images):
        result = read_image(path, remaining)
        if not result:
            continue
        kind, data, area = result
        remaining -= len(data)
        if area > pixels:
            continue
        pixels -= area
        encoded = base64.b64encode(data).decode("ascii")
        page.runJavaScript(
            f'showReaderImage({index}, "data:image/{kind};base64,{encoded}")', 1
        )


def reply_page(text, show_images):
    return render_page(str(text), show_images, getattr(text, "cwd", None))


@lru_cache(maxsize=8)
def render_page(text, show_images, cwd):
    if len(text.encode()) > MAX_INPUT:
        text = "This reply exceeds the 256 KiB preview limit."
    try:
        if not PANDOC:
            raise FileNotFoundError("pandoc")
        body = subprocess.run(
            [
                PANDOC,
                "--sandbox",
                "-f",
                FORMAT,
                "-t",
                "html5",
                mathml_flag(),
                "--wrap=none",
                "--preserve-tabs",
            ],
            input=text,
            capture_output=True,
            text=True,
            timeout=6,
            check=True,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        body = (
            "<p>Pandoc could not convert this reply.</p><pre>"
            + html.escape(text)
            + "</pre>"
        )
    images = [] if show_images else None
    body = image_slots(body, images, cwd)
    if "MusiXTeX" in body:
        body = render_scores(body)
    page = f"""<!doctype html><meta charset="utf-8">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'">
    <style>{CSS}</style><body>{body}</body>"""
    return page, tuple(images or ())


def document(text):
    return reply_page(text, False)[0]


def prepare(screen, demo=False, show_images=False):
    if demo:
        sample = Path(__file__).with_name("demo.md").read_text()
        return [sample], 0, iter(())
    history, index, older = match_reply(screen, open_sessions())
    if history:
        reply_page(history[index], show_images)
    return history, index, older


# Kitty opens and unlinks each POSIX shared memory object after receiving
# its name. Keep a bound on pending frames if the terminal stops reading.
pending = set()


def draw(pixmap):
    for path in pending.copy():
        if not path.exists():
            pending.remove(path)
    if len(pending) < 2:
        try:
            image = pixmap.toImage().convertToFormat(QImage.Format.Format_RGBA8888)
            with tempfile.NamedTemporaryFile(
                dir="/dev/shm", prefix="math-", delete=False
            ) as f:
                path = Path(f.name)
                pending.add(path)
                bits = image.constBits()
                bits.setsize(image.sizeInBytes())
                f.write(memoryview(bits))
            name = base64.b64encode(b"/" + path.name.encode())
            params = f"a=T,i=1,C=1,q=2,t=s,f=32,s={image.width()},v={image.height()}"
            sys.stdout.buffer.write(
                b"\033[H\033_G" + params.encode() + b";" + name + b"\033\\"
            )
            sys.stdout.buffer.flush()
            return
        except OSError:
            pass
    # Fallback for environments where shared memory isn't writable.
    draw_png(pixmap)


def draw_png(pixmap):
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    pixmap.save(buf, "PNG")
    encoded = base64.b64encode(data)
    # Reuse a single graphics id. Keep the cursor at the top left.
    out = sys.stdout.buffer
    out.write(b"\033[H")
    for start in range(0, len(encoded), 4096):
        params = b"a=T,f=100,i=1,C=1,q=2," if not start else b"q=2,"
        more = int(start + 4096 < len(encoded))
        out.write(
            b"\033_G"
            + params
            + b"m=%d;" % more
            + encoded[start : start + 4096]
            + b"\033\\"
        )
    out.flush()


CSI = re.compile(rb"\x1b\[[0-?]*[ -/]*[@-~]")
MOUSE = re.compile(rb"\x1b\[<(\d{1,3});(\d{1,6});(\d{1,6})([Mm])")
ARROWS = {b"\x1b[A": b"k", b"\x1b[B": b"j", b"\x1b[C": b"l", b"\x1b[D": b"h"}
JUMPS = {
    b"n": ("heading", 1),
    b"p": ("heading", -1),
    b"f": ("formula", 1),
    b"F": ("formula", -1),
    b"x": ("code", 1),
    b"X": ("code", -1),
    b"\t": ("all", 1),
    b"\x1b[Z": ("all", -1),
}
MOTIONS = {
    b"h": ("backward", "character"),
    b"l": ("forward", "character"),
    b"k": ("backward", "line"),
    b"j": ("forward", "line"),
    b"b": ("backward", "word"),
    b"w": ("forward", "word"),
    b"0": ("backward", "lineboundary"),
    b"$": ("forward", "lineboundary"),
    b"g": ("backward", "documentboundary"),
    b"G": ("forward", "documentboundary"),
}


def parse_input(data):
    """Split bursts of keys and pixel mouse events, retaining partial CSI."""
    events = []
    pos = 0
    while pos < len(data):
        if data.startswith(b"\x1b[", pos) or (data[pos] == 27 and pos == len(data) - 1):
            match = CSI.match(data, pos)
            if not match:
                break
            events.append(match[0])
            pos = match.end()
        else:
            events.append(data[pos : pos + 1])
            pos += 1
    return events, data[pos:]


def copy_text(text):
    if text:
        # Kitty's OSC 52 clipboard write keeps selection local to the terminal.
        sys.stdout.buffer.write(
            b"\033]52;c;" + base64.b64encode(text.encode()) + b"\033\\"
        )
        sys.stdout.buffer.flush()


def pointer_result(result):
    if isinstance(result, str):
        copy_text(result)
    elif XDG_OPEN and isinstance(result, dict) and isinstance(result.get("href"), str):
        url = QUrl(result["href"], QUrl.ParsingMode.StrictMode)
        if not url.isValid() or url.scheme() not in ("http", "https") or not url.host():
            return
        opener = QProcess()
        opener.setProgram(XDG_OPEN)
        opener.setArguments([url.toString(QUrl.ComponentFormattingOption.FullyEncoded)])
        opener.setProcessEnvironment(DESKTOP_ENV)
        opener.setStandardInputFile(QProcess.nullDevice())
        opener.setStandardOutputFile(QProcess.nullDevice())
        opener.setStandardErrorFile(QProcess.nullDevice())
        opener.startDetached()


class Reader(QWebEngineView):
    def __init__(self, fd, history=None, index=0, *, initial=None, show_images=False):
        super().__init__()
        self.show_images = show_images
        self.help_open = False
        self.visual = self.dragging = False
        self.buffer = b""
        # Page timers may not run with JavaScript disabled in the view.
        self.copy_flash = QTimer(self)
        self.copy_flash.setSingleShot(True)
        self.copy_flash.timeout.connect(
            lambda: self.page().runJavaScript("clearCopy()", 1)
        )
        self.escape = QTimer(self)
        self.escape.setSingleShot(True)
        self.escape.timeout.connect(self.expire_input)
        self.fd = fd
        self.zoom = 1.0
        self.unit = 25
        self.profile = QWebEngineProfile(self)
        self.setPage(QWebEnginePage(self.profile, self))
        for flag in (
            "JavascriptEnabled",
            "LocalContentCanAccessFileUrls",
            "LocalContentCanAccessRemoteUrls",
        ):
            self.settings().setAttribute(
                getattr(QWebEngineSettings.WebAttribute, flag), False
            )
        self.controls = Path(__file__).with_name("math_selection.js").read_text()
        self.events = deque()
        # Leave the background to Kitty so its opacity and blur apply once.
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.page().setBackgroundColor(QColor("transparent"))
        self.loaded = False
        self.loadFinished.connect(self.ready)
        self.frame = QTimer(self)
        self.frame.setSingleShot(True)
        self.frame.timeout.connect(lambda: draw(self.grab()))
        self.input = QSocketNotifier(fd, QSocketNotifier.Type.Read, self)
        self.input.activated.connect(self.keys)
        self.resize_timer = QTimer(self)
        self.resize_timer.timeout.connect(self.fit)
        self.resize_timer.start(250)
        self.fit()
        self.show()
        self.history, self.index, self.older = (
            initial.result() if initial else (history, index, iter(()))
        )
        self.display()

    def ready(self, ok):
        # setHtml creates a new JS context. Install our isolated helpers on
        # every load, including history navigation and clipboard previews.
        if ok:
            self.page().runJavaScript(self.controls + "\ntrue;", 1, self.controls_ready)
        else:
            QApplication.exit(1)

    def controls_ready(self, ok):
        if not ok:
            print("Failed to initialize reader controls.", file=sys.stderr)
            QApplication.exit(1)
            return
        self.loaded = True
        load_images(self.page(), self.images)
        self.frame.start(16)
        self.dispatch_events()

    def event(self, event):
        result = super().event(event)
        if (
            event.type() == QEvent.Type.UpdateRequest
            and getattr(self, "loaded", False)
            and not self.frame.isActive()
        ):
            self.frame.start(16)
        return result

    def fit(self):
        rows, cols, width, height = struct.unpack(
            "HHHH", ioctl(self.fd, termios.TIOCGWINSZ, bytes(8))
        )
        width, height = width or cols * 10, height or rows * 20
        if width and height and (width, height) != (self.width(), self.height()):
            self.resize(width, height)
            self.unit = height / max(rows, 1)
            self.setZoomFactor(self.zoom * self.unit / 25)

    def display(self, text=None):
        if text is None:
            text = (
                self.history[self.index]
                if self.history
                else (
                    "## No matching Codex reply\n\nCopy the reply as Markdown with "
                    "`/copy`, reopen this reader and press **c**. Press **q** to close."
                )
            )
        self.visual = self.dragging = self.loaded = False
        self.input.setEnabled(False)
        self.frame.stop()
        self.copy_flash.stop()
        page, self.images = reply_page(text, self.show_images)
        self.setHtml(page)

    def keys(self):
        data = os.read(self.fd, 4096)
        if not data:
            QApplication.quit()
            return
        events, self.buffer = parse_input(self.buffer + data)
        self.escape.stop()
        if self.buffer:
            self.escape.start(45)
        self.events.extend(events)
        self.dispatch_events()

    def dispatch_events(self):
        # A single terminal read may include another jump or scroll after [.
        # Leave the remaining events queued until the next document is ready.
        while self.loaded and self.events:
            event = self.events.popleft()
            mouse = MOUSE.fullmatch(event)
            if mouse:
                self.mouse_input(
                    int(mouse[1]), int(mouse[2]), int(mouse[3]), mouse[4] == b"m"
                )
            else:
                self.key(ARROWS.get(event, event))
        self.input.setEnabled(self.loaded)

    def expire_input(self):
        if self.buffer == b"\x1b":
            self.events.append(self.buffer)
            self.dispatch_events()
        self.buffer = b""

    def mouse_input(self, button, x, y, released):
        button &= ~28  # strip keyboard modifiers
        if button in (64, 65, 66, 67) and not released:
            dx, dy = {64: (0, -108), 65: (0, 108), 66: (-108, 0), 67: (108, 0)}[button]
            self.page().runJavaScript(f"scrollReader({dx},{dy})", 1)
            if not self.dragging:
                return
        elif self.help_open or button not in (0, 32):
            return
        zoom = self.zoomFactor()
        start = button == 0 and not released
        if start:
            self.visual = False
            self.dragging = True
        if self.dragging:
            phase = "press" if start else "release" if released else "drag"
            script = f"handlePointer({(x - 1) / zoom}, {(y - 1) / zoom}, '{phase}')"
            if released:
                self.dragging = False
                self.page().runJavaScript(script, 1, pointer_result)
            else:
                self.page().runJavaScript(script, 1)

    def copy_from_keyboard(self, text):
        if text:
            copy_text(text)
            if self.loaded:
                self.copy_flash.start(400)

    def key(self, key):
        if key == b"?" or (self.help_open and key in (b"q", b"\x1b")):
            self.help_open = not self.help_open
            self.dragging = False
            if self.loaded:
                self.page().runJavaScript(f"showHelp({json.dumps(self.help_open)})", 1)
        elif self.help_open and key != b"\x03":
            self.scroll_key(key)
        elif key in JUMPS and not self.visual and self.loaded:
            kind, step = JUMPS[key]
            self.page().runJavaScript(f"jumpTo('{kind}', {step})", 1)
        elif self.visual and key in (self.visual, b"\x1b"):
            self.visual = False
            self.page().runJavaScript("cancelSelection()", 1)
        elif key in (b"v", b"V"):
            if self.visual == b"V":
                self.page().runJavaScript("cancelSelection()", 1)
            self.visual = key
            self.page().runJavaScript(
                "startLines()" if key == b"V" else "startSelection()", 1
            )
        elif self.visual == b"V" and key in MOTIONS:
            delta = {b"j": 1, b"k": -1, b"g": "-Infinity", b"G": "Infinity"}.get(key)
            if delta is not None:
                self.page().runJavaScript(f"moveLines({delta})", 1)
        elif self.visual and key in MOTIONS:
            direction, unit = MOTIONS[key]
            self.page().runJavaScript(f"moveSelection('{direction}','{unit}')", 1)
        elif key in (b"y", b"\r", b"\n"):
            use_jump = key != b"y" and not self.visual
            self.visual = False
            self.page().runJavaScript(
                f"copySelection({json.dumps(use_jump)})", 1, self.copy_from_keyboard
            )
        else:
            self.navigate(key)

    def navigate(self, key):
        if key in (b"", b"q", b"\x1b", b"\x03"):
            QApplication.quit()
        elif key == b"c":
            if not WL_PASTE:
                self.display("Install wl-clipboard to read the Wayland clipboard.")
                return
            try:
                self.display(
                    subprocess.check_output(
                        [WL_PASTE, "--type", "text"], text=True, timeout=2
                    )
                )
            except (OSError, subprocess.SubprocessError, UnicodeError):
                self.display("No text available from the Wayland clipboard.")
        elif key in (b"[", b"]") and self.history:
            if key == b"[" and self.index == 0:
                page = next(self.older, [])
                self.history[:0] = page
                self.index = len(page)
            self.index = min(
                len(self.history) - 1, max(0, self.index + (1 if key == b"]" else -1))
            )
            self.display()
        elif key in (b"+", b"=", b"-", b"0"):
            factor = 1 / 1.1 if key == b"-" else 1.1
            self.zoom = 1 if key == b"0" else max(0.5, min(3, self.zoom * factor))
            self.setZoomFactor(self.zoom * self.unit / 25)
        else:
            self.scroll_key(key)

    def scroll_key(self, key):
        page = int(self.height() / self.zoomFactor() * 0.85)
        moves = {
            b"j": (0, 40),
            b"k": (0, -40),
            b"h": (-64, 0),
            b"l": (64, 0),
            b" ": (0, page),
            b"b": (0, -page),
            b"\x04": (0, page // 2),
            b"\x15": (0, -page // 2),
            b"\x1b[6~": (0, page),
            b"\x1b[5~": (0, -page),
        }
        if key in moves:
            x, y = moves[key]
            self.page().runJavaScript(f"scrollReader({x},{y})", 1)
        elif key in (b"g", b"gg", b"G"):
            self.page().runJavaScript(
                "scrollReader(0,1,true)" if key == b"G" else "scrollReader(0,0,true)",
                1,
            )


OFFSCREEN_WARNINGS = (
    "This plugin does not support createPlatformVulkanInstance",
    "QVulkanInstance: Failed to initialize Vulkan",
    "GLX: No XCB Connection.",
)


def qt_message(level, context, message):
    if (
        level == QtMsgType.QtWarningMsg
        and message in OFFSCREEN_WARNINGS
        and os.environ.get("QT_QPA_PLATFORM") == "offscreen"
    ):
        return
    # Late Qt messages show through the reader's transparent background.
    if message != "GPUInfo not initialized on GpuInfoUpdate":
        print(qFormatLogMessage(level, context, message), file=sys.stderr, flush=True)


def main():
    qInstallMessageHandler(qt_message)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--demo", action="store_true")
    parser.add_argument(
        "--show-images",
        action="store_true",
        help="Display local raster images in Markdown",
    )
    args = parser.parse_args()
    demo = args.demo
    screen = "" if demo or sys.stdin.isatty() else sys.stdin.read()
    # Make TeX Live's Latin Modern Math visible only to this reader.
    os.environ.setdefault(
        "FONTCONFIG_FILE", str(Path(__file__).with_name("math_fonts.conf"))
    )
    os.environ.update(
        QT_QPA_PLATFORM="offscreen",
        QT_SCALE_FACTOR="1",
        QTWEBENGINE_CHROMIUM_FLAGS="--disable-gpu",
    )
    with open("/dev/tty", "rb", buffering=0) as terminal:
        fd = terminal.fileno()
        previous = termios.tcgetattr(fd)
        tty.setraw(fd)
        try:
            print("\033[?25lOpening math reader…", end="", flush=True)
            with ThreadPoolExecutor(max_workers=1) as pool:
                initial = pool.submit(prepare, screen, demo, args.show_images)
                app = QApplication(["math-reader"])
                reader = Reader(fd, initial=initial, show_images=args.show_images)
            print("\033[2J\033[H\033[?1016h\033[?1002h", end="", flush=True)
            app.exec()
            reader.close()
        finally:
            print("\033[?1002l\033[?1016l", end="", flush=True)
            for path in pending:
                path.unlink(missing_ok=True)
            termios.tcsetattr(fd, termios.TCSADRAIN, previous)
            print("\033_Ga=d,d=I,i=1,q=2;\033\\\033[?25h", end="", flush=True)


if __name__ == "__main__":
    main()

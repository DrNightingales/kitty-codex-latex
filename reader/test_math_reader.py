"""Run with python -B -m unittest discover -s reader -p test_math_reader.py."""

import io
import json
import os
import pty
import struct
import subprocess
import tempfile
import termios
import tty
import unittest
from contextlib import contextmanager
from fcntl import ioctl
from pathlib import Path
from unittest.mock import Mock, patch

from math_reader import (
    Reader,
    document,
    load_images,
    local_image_path,
    match_reply,
    parse_input,
    pointer_result,
    qt_message,
    read_image,
    reply_page,
    reply_pages,
)
from PyQt6.QtCore import QEvent, qCritical, qInstallMessageHandler, qWarning
from PyQt6.QtGui import QImage
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication


class ReaderTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def session(self, name, *texts):
        path = self.root / name
        with path.open("w") as stream:
            for text in texts:
                payload = {"type": "task_complete", "last_agent_message": text}
                print(
                    json.dumps({"type": "event_msg", "payload": payload}), file=stream
                )
            stream.write('{"type":"event_msg","payload":{"type":"task_complete"')
        return path

    def test_wrapped_reply_and_history(self):
        earlier = "A paragraph from an earlier completed message."
        latest = r"**Рассмотрим** интеграл от функции на отрезке $[0,1]$."
        wanted = self.session("one", earlier, latest)
        other = self.session(
            "two", "This other conversation belongs to a different pane."
        )
        self.assertEqual(list(reply_pages(wanted)), [[earlier, latest]])
        pane = earlier + "\n• Рассмотрим интеграл от\n  функции на отрезке [0,1]."
        self.assertEqual(match_reply(pane, [wanted, other])[:2], ([earlier, latest], 1))

    def test_reply_pages_keep_complete_records(self):
        texts = ["First reply", "Длинный ответ " * 25, "Last reply"]
        path = self.session("pages", *texts)
        # Exercise page breaks at and inside JSON records and UTF-8 characters.
        for size in (1, 31, 127, 512, path.stat().st_size):
            pages = list(reply_pages(path, page_size=size))
            self.assertEqual([t for page in reversed(pages) for t in page], texts)

    def test_match_limit_does_not_limit_navigation(self):
        texts = [f"Reply number {i}" for i in range(25)]
        latest = "The most recent response in this particular session."
        path = self.session("many", *texts, latest)
        history, index, older = match_reply(latest, [path])
        self.assertEqual(history, texts + [latest])
        self.assertEqual(index, len(texts))
        self.assertEqual(list(older), [])

    def test_dont_guess_session(self):
        text = "This sentence is identical in two conversations."
        first = self.session("one", text)
        second = self.session("two", text)
        self.assertEqual(match_reply(text, [first, second])[:2], ([], 0))
        self.assertEqual(match_reply("unrelated shell prompt", [first])[:2], ([], 0))

    def test_qt_diagnostics(self):
        previous = qInstallMessageHandler(qt_message)
        try:
            with patch("sys.stderr", new_callable=io.StringIO) as errors:
                qWarning("GPUInfo not initialized on GpuInfoUpdate")
                qWarning("Other Qt warning")
            self.assertNotIn("GPUInfo", errors.getvalue())
            self.assertIn("Other Qt warning", errors.getvalue())
        finally:
            qInstallMessageHandler(previous)

    def test_offscreen_graphics_warnings(self):
        unsupported = "This plugin does not support createPlatformVulkanInstance"
        failed = "QVulkanInstance: Failed to initialize Vulkan"
        previous = qInstallMessageHandler(qt_message)
        try:
            with (
                patch.dict(os.environ, QT_QPA_PLATFORM="offscreen"),
                patch("sys.stderr", new_callable=io.StringIO) as errors,
            ):
                qWarning(unsupported)
                qWarning(failed)
                qWarning("GLX: No XCB Connection.")
                self.assertEqual(errors.getvalue(), "")
                qWarning("Another Vulkan warning")
                qCritical(failed)
                self.assertIn("Another Vulkan warning", errors.getvalue())
                self.assertIn(failed, errors.getvalue())
                os.environ["QT_QPA_PLATFORM"] = "wayland"
                qWarning(unsupported)
                self.assertIn(unsupported, errors.getvalue())
        finally:
            qInstallMessageHandler(previous)

    def test_fragmented_mouse_and_multiple_keys(self):
        events, partial = parse_input(b"jj\x1b[A\x1b[<0;300;")
        self.assertEqual(events, [b"j", b"j", b"\x1b[A"])
        events, partial = parse_input(partial + b"70M\x1b[<32;310;70M\x1b[<0;320;70my")
        self.assertEqual(partial, b"")
        self.assertEqual(
            events, [b"\x1b[<0;300;70M", b"\x1b[<32;310;70M", b"\x1b[<0;320;70m", b"y"]
        )
        self.assertEqual(parse_input(b"\x1b"), ([], b"\x1b"))

    @contextmanager
    def reader_session(self, text, *, show_images=False):
        # Exercise Qt's actual text layout. Do not write to the real clipboard.
        with (
            patch.dict(
                os.environ,
                QT_QPA_PLATFORM="offscreen",
                QT_SCALE_FACTOR="1",
                QTWEBENGINE_CHROMIUM_FLAGS="--disable-gpu",
            ),
            patch("math_reader.draw"),
            patch("math_reader.copy_text") as copy,
        ):
            # Qt WebEngine needs one QApplication for the whole test process.
            ReaderTests.app = QApplication.instance() or QApplication(["reader-test"])
            master, slave = pty.openpty()
            self.addCleanup(os.close, master)
            self.addCleanup(os.close, slave)
            tty.setraw(slave)
            ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 23, 50, 1250, 805))
            reader = Reader(slave, [text], 0, show_images=show_images)
            try:

                def wait_for(condition):
                    for _ in range(250):
                        if condition():
                            return
                        QTest.qWait(20)
                    self.fail("Reader timed out")

                wait_for(lambda: reader.loaded)
                yield reader, master, copy, wait_for
            finally:
                reader.close()
                reader.deleteLater()
                self.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def test_local_images_are_opt_in(self):
        text = """![Screenshot](</tmp/окно 1.png>)

![$$x^2$$](/tmp/formula.png)

Inline ![A & B](file:///tmp/a%26b.jpg) and ![remote](https://example.org/a.png)
"""
        disabled = document(text)
        self.assertNotIn("data-reader-image", disabled)
        self.assertNotIn("/tmp/", disabled)
        self.assertNotIn("<img", disabled)
        self.assertIn("Screenshot", disabled)
        enabled, images = reply_page(text, True)
        self.assertEqual(images, (Path("/tmp/окно 1.png"), Path("/tmp/a&b.jpg")))
        self.assertEqual(enabled.count("data-reader-image="), 2)
        self.assertIn("A &amp; B", enabled)
        self.assertIn("remote", enabled)
        self.assertNotIn("https://example.org", enabled)
        for page in [disabled, enabled]:
            self.assertEqual(page.count("<math "), 1)
            self.assertIn("x^2", page)
        self.assertEqual(document(text), disabled)

    def test_relative_images_follow_the_reply_directory(self):
        text = "![Chart](<outputs/plot 1.png>)\n\n![Other](../other.png)"
        path = self.root / "turns"
        with path.open("w") as stream:
            for event, cwd in [("session_meta", "/first"), ("turn_context", "/second")]:
                print(json.dumps({"type": event, "payload": {"cwd": cwd}}), file=stream)
                payload = {"type": "task_complete", "last_agent_message": text}
                print(
                    json.dumps({"type": "event_msg", "payload": payload}), file=stream
                )
        for size in (32, path.stat().st_size):
            pages = list(reply_pages(path, page_size=size))
            first, second = [reply for page in reversed(pages) for reply in page]
            for reply, cwd in [(first, "/first"), (second, "/second")]:
                page, paths = reply_page(reply, True)
                self.assertEqual(paths, (Path(cwd) / "outputs/plot 1.png",))
                self.assertEqual(page.count("data-reader-image="), 1)
                self.assertEqual(reply_page(reply, False)[1], ())
        self.assertEqual(reply_page(text, True)[1], ())

    def test_local_image_paths(self):
        for source in (
            "//host/a.png",
            "file://host/a.jpg",
            "https://host/path.png",
            "data:image/png;base64,AAAA",
            "/tmp/bad%00.png",
            "/tmp/a.svg",
            "relative.png",
            "/tmp/%FF.png",
        ):
            with self.subTest(source=source):
                self.assertIsNone(local_image_path(source))
        for source in ("../a.jpg", "%2e%2e/a.jpg", "file:a.jpg", "//host/a.jpg"):
            self.assertIsNone(local_image_path(source, self.root))
        self.assertEqual(
            local_image_path("sandbox:/mnt/data/a.WEBP"), Path("/mnt/data/a.WEBP")
        )
        _, images = reply_page(" ".join(f"![x](/tmp/{i}.gif)" for i in range(10)), True)
        self.assertEqual(len(images), 8)

    def test_local_image_in_webengine(self):
        path = self.root / "sample file.png"
        image = QImage(3, 2, QImage.Format.Format_RGB32)
        image.fill(0)
        self.assertTrue(image.save(str(path)))
        text = f"![Caption](<{path}>)\n\n![$$x^2$$](<{path}>)"
        with self.reader_session(text, show_images=True) as (reader, _, _, wait_for):
            results = []

            def loaded():
                reader.page().runJavaScript(
                    "Array.from(document.images, img => img.naturalWidth)",
                    1,
                    results.append,
                )
                return results and results[-1] == [3]

            wait_for(loaded)

    def test_image_limits_and_fallback(self):
        missing = self.root / "missing.png"
        link = self.root / "link.png"
        target = self.root / "large.png"
        target.write_bytes(b"not an image")
        link.symlink_to(target)
        pipe = self.root / "pipe.png"
        os.mkfifo(pipe)
        with patch("math_reader.QImageReader") as decoder:
            for path in (missing, link, pipe, target):
                self.assertIsNone(read_image(path, 8))
            decoder.assert_not_called()
        page = Mock()
        with patch(
            "math_reader.read_image",
            side_effect=[None, ("png", b"a", 10_000_000), ("jpeg", b"b", 7_000_000)],
        ) as read:
            load_images(page, [missing, target, target])
        self.assertEqual(read.call_args.args[1], 12 * 1024**2 - 1)
        page.runJavaScript.assert_called_once_with(
            'showReaderImage(1, "data:image/png;base64,YQ==")', 1
        )

    def test_bare_link_outside_code(self):
        body = document("https://example.org/one and `https://example.org/two`")
        self.assertIn('href="https://example.org/one"', body)
        self.assertNotIn('href="https://example.org/two"', body)

    def test_score_recovery_failure_leaves_source(self):
        source = r"\Notes\qa{ceg}\en"
        text = f"![MusiXTeX `{source}`](https://example.invalid/never.png)"
        with patch(
            "math_reader.score_svg", side_effect=subprocess.TimeoutExpired("score", 6)
        ):
            body = document(text)
        self.assertIn(source, body)
        self.assertNotIn("<img", body)

    def test_local_score_uses_only_the_recovered_svg(self):
        source = r"\Notes\qa{ceg}\en"
        with patch("math_reader.score_svg", return_value=b"<svg/>"):
            body, images = reply_page(f"![MusiXTeX `{source}`](/tmp/score.png)", True)
        self.assertEqual(images, ())
        self.assertIn('class="reader-score"', body)
        self.assertNotIn("score.png", body)

    def test_score_jump_copy_and_layout(self):
        source = r"\Notes\qa{cdef}\en"
        text = f"$$x$$\n\n![MusiXTeX `{source}`](/missing.png)\n\n![other](https://example.invalid/x)"
        svg = b'<svg xmlns="http://www.w3.org/2000/svg" width="160" height="40"><rect width="160" height="40"/></svg>'
        with (
            patch("math_reader.score_svg", return_value=svg) as render,
            self.reader_session(text) as (reader, master, copy, wait_for),
        ):
            result = []
            reader.page().runJavaScript(
                "Array.from(document.images, img => img.naturalWidth)", 1, result.append
            )
            wait_for(lambda: bool(result))
            self.assertEqual(result[0], [160])
            self.assertEqual(render.call_args.args[0], source)
            for keys, expected in [
                (b"ff\r", source),
                (b"F\r", "x"),
                (b"fVky", "x\n" + source),
            ]:
                copy.reset_mock()
                os.write(master, keys)
                wait_for(lambda: copy.called)
                copy.assert_called_once_with(expected)

    def test_web_link_dispatch(self):
        url = "https://example.org/a%20b?x=1&y=2#part"
        with (
            patch("math_reader.XDG_OPEN", "/usr/bin/xdg-open"),
            patch("math_reader.QProcess") as process,
            patch("math_reader.copy_text") as copy,
        ):
            pointer_result(url)
            copy.assert_called_once_with(url)
            for href in (
                "file:///tmp/test",
                "javascript:alert(1)",
                "data:text/plain,test",
                "//example.org",
                "https:///missing-host",
                "http://bad host",
                "#part",
            ):
                pointer_result({"href": href})
            process.assert_not_called()
            pointer_result({"href": url})
            opener = process.return_value
            opener.setProgram.assert_called_once_with("/usr/bin/xdg-open")
            opener.setArguments.assert_called_once_with([url])
            opener.startDetached.assert_called_once_with()
            self.assertEqual(copy.call_count, 1)

    def test_link_click_and_drag(self):
        url = "https://example.org/page?x=1&y=2#part"
        text = f"[**Select this link**]({url})"
        with (
            self.reader_session(text) as (reader, master, copy, wait_for),
            patch("math_reader.XDG_OPEN", "/usr/bin/xdg-open"),
            patch("math_reader.QProcess") as process,
        ):
            points = []
            reader.page().runJavaScript(
                """(() => {
                    const box = document.querySelector('a strong').getBoundingClientRect();
                    return [box.left + 1, box.right - 1, box.top + box.height / 2];
                })()""",
                1,
                points.append,
            )
            wait_for(lambda: bool(points))
            left, right, middle = [
                round(value * reader.zoomFactor()) + 1 for value in points[0]
            ]
            start, end = f"{left};{middle}", f"{right};{middle}"
            os.write(master, f"\x1b[<0;{start}M\x1b[<0;{start}m".encode())
            opener = process.return_value
            wait_for(lambda: opener.startDetached.called)
            opener.setArguments.assert_called_once_with([url])
            copy.assert_not_called()
            os.write(master, f"\x1b[<0;{start}M\x1b[<32;{end}M\x1b[<0;{end}m".encode())
            wait_for(lambda: copy.called)
            copy.assert_called_once_with("Select this link")
            opener.startDetached.assert_called_once_with()

    def test_section_link_fragments(self):
        text = "[Go](#caf%C3%A9)\n\n" + "Line\n\n" * 45 + "# Café"
        with self.reader_session(text) as (reader, _master, _copy, wait_for):
            results = []
            reader.page().runJavaScript(
                """(() => {
                    const link = document.querySelector('a');
                    const target = document.getElementById('café');
                    function click() {
                        scrollTo(0, 0);
                        const {x, y} = link.getBoundingClientRect();
                        handlePointer(x + 5, y + 5, 'press');
                        handlePointer(x + 5, y + 5, 'release');
                        return target.getBoundingClientRect().top < innerHeight;
                    }
                    const encoded = click();
                    link.setAttribute('href', '#café');
                    const literal = click();
                    link.setAttribute('href', '#caf%C3');
                    return [encoded, literal, click()];
                })()""",
                1,
                results.append,
            )
            wait_for(lambda: bool(results))
            self.assertEqual(results[0], [True, True, False])

    def test_reader_input(self):
        text = "## Select this heading\n\n" + "Some text.\n\n" * 40
        with self.reader_session(text) as (reader, master, copy, wait_for):
            os.write(master, b"vwwy")
            wait_for(lambda: copy.called)
            self.assertEqual(copy.call_args.args[0].strip(), "Select this")
            copy.reset_mock()
            os.write(master, b"\x1b[<0;130;56M\x1b[<32;350;56M\x1b[<0;350;56m")
            wait_for(lambda: copy.called)
            self.assertIn("Select", copy.call_args.args[0])
            # Kitty supplies the background. The reader draws opaque glyphs.
            frame = reader.grab().toImage()
            self.assertEqual(frame.pixelColor(5, 5).alpha(), 0)
            self.assertTrue(
                any(
                    frame.pixelColor(x, y).alpha() == 255
                    for y in range(25, 100, 2)
                    for x in range(130, 450, 2)
                )
            )
            os.write(master, b"\x1b[<65;150;56M")
            wait_for(lambda: reader.page().scrollPosition().y() > 0)
            os.write(master, b"gg")
            wait_for(lambda: reader.page().scrollPosition().y() == 0)

    def test_history_reload_keeps_controls_and_queued_input(self):
        older = "## Older\n\n~~~python\nprint(42)\n~~~\n\n" + "Line\n\n" * 50
        latest = "## Latest\n\n" + "Text\n\n" * 50
        with self.reader_session(latest) as (reader, master, copy, wait_for):
            reader.history = [older, latest]
            reader.index = 1

            def check_page(index, blocks):
                wait_for(lambda: reader.index == index and reader.loaded)
                result = []
                reader.page().runJavaScript(
                    "[typeof scrollReader, document.querySelectorAll('.reader-listing').length, document.querySelector('h2').textContent]",
                    1,
                    result.append,
                )
                wait_for(lambda: bool(result))
                self.assertEqual(
                    result[0], ["function", blocks, ("Older", "Latest")[index]]
                )

            os.write(master, b"[")
            check_page(0, 1)
            os.write(master, b"j")
            wait_for(lambda: reader.page().scrollPosition().y() > 0)
            os.write(master, b"]j")
            check_page(1, 0)
            wait_for(lambda: reader.page().scrollPosition().y() > 0)

            # A burst can span several new JS contexts before the copy.
            os.write(master, b"[][x\r")
            wait_for(lambda: copy.called)
            copy.assert_called_once_with("print(42)")
            check_page(0, 1)

    def test_history_across_compaction(self):
        first = "## First reply before compaction"
        latest = "## Latest response after a large compaction record"
        path = self.session("compacted", first)
        # The session fixture ends in an incomplete line. Skip it too.
        with path.open("ab") as stream:
            stream.write(b'\n{"type":"compacted","payload":{"data":"')
            stream.write(b"x" * (9 * 1024**2))
            stream.write(b'"}}\n')
            stream.write(self.session("tail", latest).read_bytes())
        with self.reader_session(latest) as (reader, master, copy, wait_for):
            reader.history, reader.index, reader.older = match_reply(latest, [path])
            self.assertEqual(reader.history, [latest])
            for keys, expected in [(b"[", first), (b"]", latest), (b"[][", first)]:
                copy.reset_mock()
                os.write(master, keys + b"n\r")
                wait_for(lambda: copy.called)
                copy.assert_called_once_with(expected.removeprefix("## "))
                self.assertEqual(reader.history, [first, latest])

    def test_jumps_in_reading_order(self):
        text = r"""# First

Inline $x$ and inline code `ignored`.

$$x^2$$

~~~python
print(1)
~~~

### Second

![$$y^2$$](/tmp/missing.png)

~~~
output
~~~
"""
        with self.reader_session(text) as (reader, master, copy, wait_for):

            def target():
                result = []
                reader.page().runJavaScript(
                    "Array.from(document.querySelectorAll(jumpSelectors.all)).indexOf(document.querySelector('.reader-target'))",
                    1,
                    result.append,
                )
                wait_for(lambda: bool(result))
                return result[0]

            for key, index in [
                (b"n", 0),
                (b"n", 3),
                (b"p", 0),
                (b"f", 1),
                (b"f", 4),
                (b"F", 1),
                (b"x", 2),
                (b"x", 5),
                (b"X", 2),
                (b"\t", 3),
                (b"\x1b[Z", 2),
                (b"X", 5),
                (b"\t", 0),
                (b"\x1b[Z", 5),
            ]:
                os.write(master, key)
                wait_for(lambda expected=index: target() == expected)
            os.write(master, b"gg")
            wait_for(lambda: target() == -1)
            os.write(master, b"p")
            wait_for(lambda: target() == 3)
            copy.assert_not_called()

    def test_enter_copies_selected_text_or_jump_target(self):
        text = "# First heading\n\n![$$x^2$$](/missing.png)\n\n~~~python\nif x:\n    print(x)\n~~~"
        with self.reader_session(text) as (reader, master, copy, wait_for):

            def feedback():
                result = []
                reader.page().runJavaScript(
                    """document.querySelector('.reader-copied')?.localName ||
                       (CSS.highlights.has('reader-copy') ? 'selection' : '')""",
                    1,
                    result.append,
                )
                wait_for(lambda: bool(result))
                return result[0]

            for keys, expected, flash in [
                (b"n\r", "First heading", "h1"),
                (b"f\r", "x^2", "math"),
                (b"x\r", "if x:\n    print(x)", ""),
                (b"nv\r", "F", "selection"),
            ]:
                copy.reset_mock()
                os.write(master, keys)
                wait_for(lambda: copy.called)
                copy.assert_called_once_with(expected)
                self.assertEqual(feedback(), flash)
                wait_for(lambda: not feedback())
            copy.reset_mock()
            os.write(master, b"\x1b[<0;130;56M\x1b[<0;290;56m")
            wait_for(lambda: copy.called)
            selected = copy.call_args.args[0]
            self.assertIn("First", selected)
            copy.reset_mock()
            os.write(master, b"\r")
            wait_for(lambda: copy.called)
            copy.assert_called_once_with(selected)

    def test_square_root_layout_and_copy(self):
        source = r"\frac{\sqrt{3}}{2}+\sqrt{1+\sqrt{x}}+\sqrt{\frac{a}{b}}"
        text = f"![$${source}$$](/missing.png)"
        with self.reader_session(text) as (reader, master, copy, wait_for):
            for zoom in (1, 1.75):
                reader.setZoomFactor(zoom)
                result = []
                reader.page().runJavaScript(
                    """Array.from(document.querySelectorAll('msqrt'), root => {
                        const mark = getComputedStyle(root, '::before');
                        const box = root.getBoundingClientRect();
                        const base = root.firstElementChild.getBoundingClientRect();
                        return mark.clipPath.startsWith('polygon(') &&
                            box.left < base.left && box.top < base.top &&
                            box.right >= base.right && box.bottom >= base.bottom;
                    })""",
                    1,
                    result.append,
                )
                wait_for(lambda result=result: bool(result))
                self.assertEqual(result[0], [True] * 4)
            os.write(master, b"f\r")
            wait_for(lambda: copy.called)
            copy.assert_called_once_with(source)

    def test_visual_lines(self):
        source = "if x:\n\tprint(x)\n\n# " + "wrapped " * 20 + "tail"
        text = f"# Title\n\n![$$x^2$$](/missing.png)\n\n~~~python\n{source}\n~~~\n\nUse $x$ here."
        with self.reader_session(text) as (reader, master, copy, wait_for):
            for keys, expected in [
                (b"Vy", "Title"),
                (b"fV\r", "x^2"),
                (b"xVjy", "if x:\n\tprint(x)"),
                (b"xVjjjy", source),
                (b"xVkk\r", "Title\nx^2\nif x:"),
                (b"fV\x1b[B\x1b[Ay", "x^2"),
                (b"xVGy", source + "\nUse $x$ here."),
                (b"xVgy", "Title\nx^2\nif x:"),
                (b"VjVx\r", source),
                (b"Vj\x1bf\r", "x^2"),
            ]:
                with self.subTest(keys=keys):
                    copy.reset_mock()
                    os.write(master, keys)
                    wait_for(lambda: copy.called)
                    copy.assert_called_once_with(expected)
                    self.assertFalse(reader.visual)

    def test_partial_formula_selection_copies_latex(self):
        formula = r"xyz + \frac{1}{y}"
        with self.reader_session("$$" + formula + "$$") as (
            reader,
            master,
            copy,
            wait_for,
        ):
            points = []
            reader.page().runJavaScript(
                """[...document.querySelectorAll('math mi')].slice(0, 2).map(node => {
                    const r = node.getBoundingClientRect();
                    return [r.left + 1, r.top + r.height / 2];
                })""",
                1,
                points.append,
            )
            wait_for(lambda: bool(points))
            zoom = reader.zoomFactor()
            start, end = [
                f"{round(x * zoom) + 1};{round(y * zoom) + 1}" for x, y in points[0]
            ]
            # Drag over the first variable, then copy the same selection with Enter.
            os.write(master, f"\x1b[<0;{start}M\x1b[<32;{end}M\x1b[<0;{end}m".encode())
            wait_for(lambda: copy.called)
            copy.assert_called_once_with(formula)
            copy.reset_mock()
            os.write(master, b"\r")
            wait_for(lambda: copy.called)
            copy.assert_called_once_with(formula)

    def test_shortcut_help_keeps_reply_position(self):
        with self.reader_session("Paragraph.\n\n" * 50) as (
            reader,
            master,
            copy,
            wait_for,
        ):

            def help_state():
                result = []
                reader.page().runJavaScript(
                    "document.querySelector('.reader-help')?.scrollTop ?? -1",
                    1,
                    result.append,
                )
                wait_for(lambda: bool(result))
                return result[0]

            os.write(master, b"jj")
            wait_for(lambda: reader.page().scrollPosition().y() > 0)
            position = reader.page().scrollPosition()
            for close in (b"?", b"q", b"\x1b"):
                os.write(master, b"?")
                wait_for(lambda: reader.help_open)
                self.assertEqual(help_state(), 0)
                os.write(master, b"G")
                wait_for(lambda: help_state() > 0)
                os.write(master, close)
                wait_for(lambda: not reader.help_open)
                self.assertEqual(help_state(), -1)
                self.assertEqual(reader.page().scrollPosition(), position)
            copy.assert_not_called()

    def test_code_copy_and_selection(self):
        source = 'if 1 < 3:\n\tprint("test")\n\n# ' + "wrap " * 16 + "here"
        output = "  text\n\n  more"
        text = f"~~~python\n{source}\n~~~\n\n~~~\n{output}\n~~~"
        with self.reader_session(text) as (reader, master, copy, wait_for):

            def evaluate(script):
                result = []
                reader.page().runJavaScript(script, 1, result.append)
                wait_for(lambda: bool(result))
                return result[0]

            def pixel(x, y):
                return f"{round(x * reader.zoomFactor()) + 1};{round(y * reader.zoomFactor()) + 1}"

            # Drag across two lines of a larger listing, including a tab.
            points = evaluate("""(() => {
                const lines = document.querySelectorAll('pre code > span');
                const a = lines[0].getBoundingClientRect();
                const b = lines[1].getBoundingClientRect();
                return [[a.left + 1, a.top + a.height/2], [b.right - 1, b.top + b.height/2]];
            })()""")
            start, end = [pixel(*point) for point in points]
            os.write(master, f"\x1b[<0;{start}M\x1b[<32;{end}M\x1b[<0;{end}m".encode())
            wait_for(lambda: copy.called)
            copy.assert_called_once_with(source.split("\n\n")[0])

            for index, expected in enumerate([source, output]):
                # Use the button's actual position at non-default zoom.
                x, y = evaluate(f"""(() => {{
                    const button = document.querySelectorAll('button')[{index}];
                    button.scrollIntoView({{block: 'center'}});
                    const r = button.getBoundingClientRect();
                    return [r.x + r.width / 2, r.y + r.height / 2];
                }})()""")
                coords = pixel(x, y)
                copy.reset_mock()
                os.write(master, f"\x1b[<0;{coords}M\x1b[<0;{coords}m".encode())
                wait_for(lambda: copy.called)
                copy.assert_called_once_with(expected)
                self.assertEqual(
                    evaluate(f"document.querySelectorAll('button')[{index}].ariaLabel"),
                    "Copied",
                )
                # Native selection and the y key must exclude generated labels.
                evaluate(f"""(() => {{
                    const range = document.createRange();
                    range.selectNodeContents(document.querySelectorAll('pre code')[{index}]);
                    getSelection().removeAllRanges();
                    getSelection().addRange(range);
                }})()""")
                copy.reset_mock()
                os.write(master, b"y")
                wait_for(lambda: copy.called)
                copy.assert_called_once_with(expected)

    def test_math_and_code(self):
        body = document(r"""
For \(a \ne 0\) take $x^2$.

$$
\frac{\sqrt{x}}{2}
$$

\[
\begin{pmatrix}a & b \\ c & d\end{pmatrix}
\]

```python
print("$x^2$")
```

<script>alert(1)</script>
![image](https://example.invalid/x)
""")
        self.assertEqual(body.count("<math "), 4)
        for tag in (
            "<msqrt",
            "<mfrac",
            "<mtable",
            "<pre",
            "$x^2$",
            "default-src 'none'",
        ):
            self.assertIn(tag, body)
        self.assertNotIn("<script", body)
        self.assertNotIn("<img", body)


if __name__ == "__main__":
    unittest.main()

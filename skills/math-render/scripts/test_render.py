"""Tests for the input boundary shared by chat and the reader."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from render import render, score_source, validate


class ScoreTests(unittest.TestCase):
    def test_extract(self):
        settings = r"\setclef1{6}\generalsignature{-2}\generalmeter{\meterfrac34}"
        music = r"\NOtes\qa{CEG}\en\bar\Notes\ha{C}\qp\en"
        source = score_source(settings + music)
        self.assertIn(
            settings + "\n\\startextract\n" + music + "\n\\endextract", source
        )

    def test_groups_and_chords(self):
        music = r"\Notes\zq{ce}\qu{g}\sh{f}\qa{f}\en\notes\ca{gh}\ds\qs\en"
        self.assertIn(music, score_source(music))

    def test_invalid_score_never_invokes_tools(self):
        valid = r"\Notes\qa{cdef}\en"
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("render.subprocess.run") as run,
        ):
            for source in [
                "",
                valid * 40,
                valid + r"\bar",
                r"\Notes\en",
                r"\Notes\qa{c}",
                r"\Notes\qa{a^^62}\en",
                r"\Notes\qa{c%}\en",
                r"\Notes\qa{c d}\en",
                r"\Notes\qa{c}\input{file}\en",
                r"\Notes\qa{\end{music}}\en",
                r"\generalmeter{\meterfrac44}\write18{x}" + valid,
                valid + "\n" + valid,
                valid + r"\special{test}",
                r"\frac{1}{2}",
            ]:
                with self.subTest(source=source), self.assertRaises(ValueError):
                    render(source, Path(folder), score=True)
            run.assert_not_called()

    def test_modes_are_separate(self):
        with self.assertRaises(ValueError):
            validate(r"\Notes\qa{c}\en")
        self.assertEqual(validate(r"{\color{blue}x}"), "{x}")


if __name__ == "__main__":
    unittest.main()

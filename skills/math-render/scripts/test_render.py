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

    def test_beams_and_tuplets(self):
        for music in [
            r"\Notes\triolet{n}\ibu0c2\qb0{cd}\tqu0e\en",
            r"\notes\xtuplet5p\ibbu0c2\qb0{cdef}\tbu0\qb0g\en",
            r"\Notes\ibbl1j{-2}\qb1{jih}\tql1g\en",
            r"\Notes\ibl0j0\qb0j\en\Notes\tbl0\qb0{k}\en",
        ]:
            with self.subTest(music=music):
                self.assertIn(music, score_source(music))

    def test_ties_and_slurs_share_ids_but_beams_are_independent(self):
        music = (
            r"\Notes\itied0c\qu{c}\en\bar\Notes\ttie0\qu{c}\en"
            r"\Notes\islurd0d\ibu0d2\qb0{de}\tslur0f\tqu0f\en"
        )
        self.assertIn(music, score_source(music))

    def test_marks_and_voices(self):
        for music in [
            r"\Notes\usf{j}\ql{j}\ust{k}\ql{k}\upz{l}\ql{l}\usfz{m}\ql{m}\en",
            r"\Notes\zchar{-5}{\mp}\qa{ef}\zchar{-5}{\sfz}\qa{gh}\en",
            r"\Notes\zhl{e}\qu{ij}\zql{f}\qu{k}\zql{g}\qu{l}\en",
            r"\Notes\ibu0i1\zqb0i\ql{e}\tqu0j\en",
        ]:
            with self.subTest(music=music):
                self.assertIn(music, score_source(music))

    def test_grand_staff(self):
        settings = r"\setstaffs1{2}\setclef1{60}\generalmeter{\meterfrac44}"
        music = r"\Notes\ha{L}\sk\ha{N}|\qa{efgh}\en"
        source = score_source(settings + music)
        self.assertIn("\\smallmusicsize\n" + settings, source)
        self.assertIn(music, source)
        self.assertNotIn(r"\smallmusicsize", score_source(r"\Notes\qa{c}\en"))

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
                r"\Notes\ibu0c0\qb0c\en",
                r"\Notes\ibu0c0\qb0c\tql0d\en",
                r"\Notes\ibu0c0\qb0c\tbu0\qb1d\en",
                r"\Notes\ibu0c0\ibu0d0\tqu0e\en",
                r"\Notes\qb0c\en",
                r"\Notes\itieu0c\qu{c}\tslur0e\qu{e}\en",
                r"\Notes\islurd0c\itied0c\qu{c}\ttie0\en",
                r"\Notes\isluru6c\ql{c}\tslur6d\ql{d}\en",
                r"\Notes\ttie0\qa{c}\en",
                r"\Notes\xtuplet0p\qa{ce}\en",
                r"\Notes\zchar{-5}{\input{file}}\qa{c}\en",
                r"\Notes\zchar{-5}{\mf\special{test}}\qa{c}\en",
                r"\Notes\zql{\input{file}}\qu{g}\en",
                r"\Notes\qa{e}|\qa{g}\en",
                r"\setstaffs1{2}\setclef1{6}\Notes\qa{L}|\qa{e}\en",
                r"\setstaffs1{2}\Notes\qa{L}|\en",
                r"\setstaffs1{2}\Notes\qa{L}|\qa{e}\en\Notes\qa{f}\en",
                r"\setstaffs1{2}\Notes\qa{L}|\qa{e}|\qa{g}\en",
                r"\setstaffs1{2}\Notes\qa{L}|\input{file}\en",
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

"""Checks for the Learn screen's lesson content in ``lessons``."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

GAME_DIR = Path(__file__).resolve().parents[1]
if str(GAME_DIR) not in sys.path:
    sys.path.insert(0, str(GAME_DIR))

import lessons
from chess_rules import Position, parse_square


class LessonContentTests(unittest.TestCase):
    """Every lesson is well formed and every diagram is a legal position."""

    def test_three_tiers_of_eight_lessons(self) -> None:
        """24 lessons, eight per tier, with unique keys and titles."""

        self.assertEqual(len(lessons.LESSONS), 24)
        for tier in lessons.TIERS:
            with self.subTest(tier=tier):
                self.assertEqual(len(lessons.lessons_in(tier)), 8)
        self.assertEqual(len({lesson.key for lesson in lessons.LESSONS}), 24)
        self.assertEqual(len({lesson.title for lesson in lessons.LESSONS}), 24)
        self.assertTrue(all(lesson.tier in lessons.TIERS for lesson in lessons.LESSONS))

    def test_every_page_has_text_a_legal_diagram_and_real_squares(self) -> None:
        """FENs load, highlighted and arrow squares exist, and every page says something."""

        for lesson in lessons.LESSONS:
            self.assertTrue(lesson.pages, lesson.key)
            for number, page in enumerate(lesson.pages):
                with self.subTest(lesson=lesson.key, page=number):
                    Position.from_fen(page.fen)
                    for name in page.highlights:
                        parse_square(name)
                    for origin, target in page.arrows:
                        parse_square(origin)
                        parse_square(target)
                    self.assertGreater(len(page.text), 40)
                    self.assertLessEqual(len(page.text), 320)

    def test_tiers_are_listed_in_teaching_order(self) -> None:
        """Beginner lessons come first and advanced ones last."""

        order = [lessons.TIERS.index(lesson.tier) for lesson in lessons.LESSONS]
        self.assertEqual(order, sorted(order))


if __name__ == "__main__":
    unittest.main()

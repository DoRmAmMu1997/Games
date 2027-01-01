"""Icon and build recipe checks: the exe gets its icon, and the window finds its own."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

GAME_DIR = Path(__file__).resolve().parents[1]
if str(GAME_DIR) not in sys.path:
    sys.path.insert(0, str(GAME_DIR))

import pygame

import main
from settings import ICON_FILE


class IconTests(unittest.TestCase):
    """The two icon files and where they are used."""

    def test_the_window_icon_lies_beside_the_program(self) -> None:
        """From source it is found next to main.py, and in an exe in the folder it unpacks to."""

        path = Path(main._resource_path(ICON_FILE))
        self.assertEqual(path.parent, GAME_DIR)
        self.assertEqual(pygame.image.load(path).get_size(), (256, 256))
        with mock.patch.object(sys, "_MEIPASS", "unpacked", create=True):
            self.assertEqual(Path(main._resource_path(ICON_FILE)), Path("unpacked") / ICON_FILE)

    def test_the_program_starts_without_its_icon(self) -> None:
        """A missing or broken picture is not worth a crash."""

        for loader in (mock.Mock(side_effect=pygame.error("broken")), mock.Mock()):
            with mock.patch.object(main.pygame, "init"), mock.patch.object(main.pygame, "quit"), \
                    mock.patch.object(main.pygame.image, "load", loader), \
                    mock.patch.object(main.pygame.display, "set_icon"), \
                    mock.patch.object(main, "LongGrassApp") as app:
                main.main()
            app.assert_called_once()

    def test_the_build_recipe_names_files_that_exist(self) -> None:
        """The spec bundles the window's icon and gives the exe its own."""

        spec = (GAME_DIR / "The Long Grass.spec").read_text(encoding="utf-8")
        for name in (ICON_FILE, "long_grass_icon.ico"):
            self.assertIn(f"'{name}'", spec)
            self.assertTrue((GAME_DIR / name).exists())
        self.assertIn("name='The Long Grass'", spec)


if __name__ == "__main__":
    unittest.main()

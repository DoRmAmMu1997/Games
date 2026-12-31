# Games

Six desktop games written in Python. Each one runs from source and ships
with a PyInstaller spec for building a single Windows `.exe`. Every game
keeps its progress under `%APPDATA%` so saves survive moving the executable.

## What's in this repository

| Folder | Game | Engine |
|---|---|---|
| `Python Sputnika Game/` | **[Orbital Orchard](Python%20Sputnika%20Game/README.md)** — a Suika-style merge puzzle. Drop celestial bodies into a bubble, bounce and merge them up to a Quasar Crown. | pygame |
| `Python Solitaire Game/` | **[Klondike Solitaire](Python%20Solitaire%20Game/README.md)** — the classic single-player card game with hints, auto-solve, undo, and a confetti win celebration. | tkinter (+ pygame-ce for sound) |
| `Python Monopoly Game/` | **[Monopoly](Python%20Monopoly%20Game/README.md)** — full standard rules, 1-4 humans + AI to fill out four players, thirteen themed boards, auctions, trading, and autosave + resume. | pygame |
| `Python Ludo Game/` | **[Ludo](Python%20Ludo%20Game/README.md)** — classic competitive Ludo for 4-6 total players, 1-6 humans, heuristic AI, clockwise token movement, and a classic square board (4P) plus compact radial boards (5P/6P). | pygame |
| `Python Chess Game/` | **[Chess](Python%20Chess%20Game/README.md)** — every rule of chess against ten bot levels from about 800 to 1800 Elo (our own engine for 1-5, Stockfish for 6-10), a named opening book, a review of your last five games that points out your mistakes, fullscreen, and a hidden Final Boss you unlock by beating Level 10 without takebacks. | pygame (+ optional Stockfish) |
| `Python Long Grass Game/` | **[The Long Grass](Python%20Long%20Grass%20Game/README.md)** — an original political satire set in the Indian Parliament. Win elections, build coalitions, sign lobbies, dodge questions on television, and kick your scandals into the long grass. 1-4 humans + AI. | pygame |

Click into a folder for the full per-game README with rules, controls,
features and build notes.

## Run from source

Each game has its own `requirements.txt` with `pygame-ce` (Solitaire draws
with tkinter and uses pygame-ce only for sound; without it, it runs silently).
Every game has procedural sound effects and music: press Ctrl+M to switch
sound off or on. Every game also plays in fullscreen: press F11 or Alt+Enter,
or use the Fullscreen button on its first screen. Both choices are remembered.
Install the deps once and start playing:

```bash
cd "Python Ludo Game"              # or another game's folder
pip install -r requirements.txt
python main.py                     # python solitaire.py for the Solitaire game
```

Python 3.12 or newer is recommended for all six.

## Tests

Every game has a headless test suite under its own `tests/` folder. Run one
from inside that game's folder:

```bash
cd "Python Ludo Game"              # or another game's folder
python -m unittest discover -s tests
```

The pygame games read `SDL_VIDEODRIVER=dummy` for fully headless runs, and
each has an autotest mode (`LUDO_AUTOTEST=1`, `MONOPOLY_AUTOTEST=1`,
`ORBITAL_ORCHARD_AUTOTEST=1`, `CHESS_AUTOTEST=1`, `LONG_GRASS_AUTOTEST=1`) that
plays a short hidden-window session as a smoke test. Solitaire's suite never opens a
window, so it needs no display at all, but Python's `tkinter` module must be
installed, because the game file imports it.

## Build a standalone .exe

Every game ships with a PyInstaller spec, so packaging is a one-liner from
inside the game's folder:

```bash
pip install pyinstaller
pyinstaller "<Game Name>.spec"
```

The finished `.exe` appears under `dist\`. The relevant spec files are:

- `Python Sputnika Game/Orbital Orchard Game.spec`
- `Python Solitaire Game/Solitaire Game.spec`
- `Python Monopoly Game/Monopoly Game.spec`
- `Python Ludo Game/Ludo Game.spec`
- `Python Chess Game/Chess.spec` (put the official `stockfish.exe` in
  `Python Chess Game/engines/` first to bundle it; see that folder's README)
- `Python Long Grass Game/The Long Grass.spec`

See each game's README for the exact filename and per-game notes.

## Save data

Every game stores progress in its own per-user folder so nothing is lost
when the `.exe` is moved or rebuilt:

- `%APPDATA%\Orbital Orchard\save_data.json` — high score, games played, best tier, sound and fullscreen settings.
- `%APPDATA%\Klondike Solitaire\solitaire_high_score.json` — high score, lifetime wins / losses, sound and
  fullscreen settings.
- `%APPDATA%\Monopoly\stats.json` — lifetime games / wins.
- `%APPDATA%\Monopoly\savegame.json` — one in-progress saved Monopoly game.
- `%APPDATA%\Monopoly\options.json` — sound and fullscreen settings.
- `%APPDATA%\Ludo\stats.json` — lifetime games, wins, player-count mix, average turns, sound and
  fullscreen settings.
- `%APPDATA%\Ludo\savegame.json` — one in-progress saved Ludo game.
- `%APPDATA%\Chess\stats.json` — results per level, the Final Boss unlock, lessons read, puzzles solved,
  your last choices, sound and fullscreen settings.
- `%APPDATA%\Chess\savegame.json` — the in-progress Chess game.
- `%APPDATA%\Chess\history.json` — your last five finished games and their analysis.
- `%APPDATA%\The Long Grass\stats.json` — games played and won.
- `%APPDATA%\The Long Grass\savegame.json` — one game in progress.
- `%APPDATA%\The Long Grass\options.json` — level, debate clock, sound and fullscreen settings.

If saving ever fails (a full disk, say), the game carries on and notes the
reason in `error.log` in the same folder. A Ludo, Monopoly, Chess or Long Grass
save that turns out to be damaged is renamed to `savegame.bad.json` rather than
deleted.
Linux and macOS have no `%APPDATA%`; there the same folders are made in your
home folder.

## Repository layout

```
Games/
├── README.md                    -- this file
├── AGENTS.md / CLAUDE.md        -- how to work on the code: conventions and checks
├── LICENSE                      -- MIT license
├── pyproject.toml               -- settings of the code checkers (ruff, mypy, bandit)
├── requirements-dev.txt         -- the tools that run the tests and checks
├── .pre-commit-config.yaml      -- optional checks before each commit
├── .github/                     -- automatic checks and dependency updates on GitHub
├── .gitignore
├── Python Sputnika Game/        -- Orbital Orchard (pygame)
├── Python Solitaire Game/       -- Klondike Solitaire (tkinter)
├── Python Monopoly Game/        -- Monopoly (pygame)
├── Python Ludo Game/            -- Ludo (pygame)
├── Python Chess Game/           -- Chess (pygame)
└── Python Long Grass Game/      -- The Long Grass (pygame)
```

Generated `.exe` files and the `build/`, `dist/` and `__pycache__/` folders
are kept out of the repository by `.gitignore` — only the source ships here.
Your saves are never part of it either: they live under `%APPDATA%` (see
above).

## Notes

All visuals are drawn by code; the only image files are the window and `.exe`
icons. Comments throughout the code are deliberately beginner-friendly:
docstrings on every method, inline explanations on non-obvious logic, and
tuning knobs grouped together in each game's `settings.py` (for Solitaire, at
the top of `solitaire.py`).

The games were written collaboratively with Claude Code (Anthropic) and
Codex (OpenAI); the original Codex output supplied the playable base, and
later passes added per-user save persistence, crash-safe atomic writes,
gameplay and graphics improvements, Monopoly, Ludo, Chess, The Long Grass, and
the EXE-build workflow. Chess's levels 6-11 use [Stockfish](https://stockfishchess.org/)
(GPL-3.0), which is never part of this repository; see
`Python Chess Game/THIRD_PARTY_NOTICES.md`.

## License

Released under the MIT License — see [LICENSE](LICENSE).

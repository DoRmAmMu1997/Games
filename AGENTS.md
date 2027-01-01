# AGENTS.md — guide for AI coding agents working in this repository

This file is the single source of truth for ANY coding agent (Claude Code,
Codex, Copilot, or anything else) touching this repo. `CLAUDE.md` simply
imports it. If repo conventions change, update THIS file in the same commit.

## 1. What this project is

Six self-contained Python desktop games, each in its own folder, each
shipping as a single Windows `.exe` via PyInstaller:

| Folder | Game | Stack |
|---|---|---|
| `Python Sputnika Game/` | **Orbital Orchard** — Suika-style merge puzzle in a circular bubble | pygame-ce |
| `Python Solitaire Game/` | **Klondike Solitaire** — hints, auto-solve, undo | tkinter + pygame-ce (audio only) |
| `Python Monopoly Game/` | **Monopoly** — full standard rules, AI seats, trading, auctions | pygame-ce |
| `Python Ludo Game/` | **Ludo** — 4-6 players, clockwise movement, classic 4P cross + radial 5P/6P boards | pygame-ce |
| `Python Chess Game/` | **Chess** — full rules, ten bot levels (own engine 1-5, Stockfish 6-10), a hidden Final Boss, an opening book | pygame-ce (+ an optional Stockfish binary) |
| `Python Long Grass Game/` | **The Long Grass** — an original political satire set in the Indian Parliament: elections, coalitions, votes, lobbies, scandals, television debates | pygame-ce |

These are hobby games, but they are maintained to production hygiene: typed,
linted, security-scanned, and tested in CI. All art, sound effects and music
are procedural — there are no image/audio assets except the window icons (an
`.ico` for the exe, plus a `.png` copy that the pygame games load for the
window).

## 2. Mandatory workflow skills

Before starting ANY task in this repo, activate (if your environment provides
them) the skills the owner uses everywhere:

| When | Skill |
|---|---|
| First, always | `using-superpowers` (skill-discovery discipline) |
| Writing/reviewing/refactoring code | `karpathy-guidelines` (surgical changes, no speculative complexity) |
| Any feature or bugfix | `test-driven-development` |
| Before claiming something works | `verification-before-completion` (run the gates; evidence before assertions) |
| Job complete (before the final report or PR hand-off) | `/code-review` and `/security-review` of the whole diff, one final time (see §10) |

The Karpathy rules matter here specifically: each game deliberately duplicates
small helpers instead of sharing a package (see §5) — do not "helpfully"
deduplicate across game folders.

## 3. Repository map

```
Games/
├── AGENTS.md / CLAUDE.md        -- this guide (CLAUDE.md just imports it)
├── README.md                    -- player-facing overview
├── LICENSE                      -- MIT license
├── pyproject.toml               -- ruff + mypy + bandit config (repo-wide)
├── requirements-dev.txt         -- exact-pinned dev/CI toolchain
├── .pre-commit-config.yaml      -- check-only hooks (never rewrite files)
├── .github/workflows/quality-and-security.yml
├── .github/dependabot.yaml      -- weekly version-update PRs (pip, pre-commit, actions)
└── Python <Name> Game/          -- one self-contained game per folder
    ├── main.py                  -- entry point (Solitaire: solitaire.py)
    ├── game.py                  -- UI-free rules engine (pygame games)
    ├── settings.py              -- ALL tuning knobs and constants
    ├── audio.py                 -- procedural synth, SoundBank, MusicPlayer (shared core)
    ├── tests/                   -- headless test suite
    ├── requirements.txt         -- runtime deps (pygame-ce)
    └── <Name>.spec              -- PyInstaller build recipe
```

Per-game module patterns (pygame games): `models.py` (dataclasses),
`ai.py` (heuristics), `board_render.py`/`ui.py`/`visual_theme.py`/`assets.py`
(drawing), `simulation.py` (seeded all-AI batches for tuning). Orbital
Orchard also keeps its pure scoring and fail-timer rules in a pygame-free
`rules.py`. Solitaire is `solitaire.py` (`KlondikeGame` rules + `SolitaireApp`
tkinter shell, with its sound recipes in the constants block because it has
no `settings.py`) plus its copy of `audio.py`; it uses pygame-ce for the mixer
only and never opens a pygame window. Chess splits its engine further:
`chess_rules.py` (board, legal moves, FEN/SAN), `game.py` (`ChessGame`
turns, takebacks, saves), `engine.py` (the bot's search and evaluation),
`openings.py` (the named opening book), `bot.py` (background thinking, the
resign and draw rules, the shared Stockfish session), `review.py` (finished
games and their analysis), `stockfish.py` (the UCI adapter) and
`calibrate.py` (seeded strength matches, a dev tool). `lessons.py` and
`puzzles.py` hold the Learn screen's lessons and the tactic puzzles (plus
`PuzzleRun`, which checks the player's moves). `pieces.py` draws the pieces,
`review_screen.py` draws the two review screens, and `wording.py` names the
levels and endings. Chess, Ludo, Monopoly and The Long Grass each have a
`canvas.py`, which maps the page their layout is written for onto the real
screen. The Long Grass keeps its election and vote maths in a pure
`parliament.py`, its texts in `cards.py`, `debate.py`, `lobbies.py` and
`wording.py`, the seat chart's geometry in `hemicycle.py`, its dialogs in
`dialogs.py`, and fonts and text fitting in `lettering.py`.

## 4. Architecture pattern (all six games)

**UI-free engine + thin shell.** The rules engine (`game.py` /
`KlondikeGame`) never imports pygame/tkinter and is driven entirely through
methods; humans (clicks), AI (`ai.py`), tests, and simulations all call the
same engine API. The shell (`main.py`) owns the window, input routing, timers,
animation state, and persistence. Keep it that way:

- New rules go in the engine with tests; the shell only translates input.
- Engine state machines are explicit (`awaiting`/`phase` strings). The UI
  builds buttons from engine state each frame instead of caching decisions.
- Animation is presentation-only: engines update instantly; the shell's
  waypoint queues (token hops) merely ease pixels toward engine truth.
- Ludo specifics: `board.py` owns the authoritative track *indices*;
  `board_render.py`'s `DisplayLayout` owns every on-screen coordinate. The
  ordering of `DisplayLayout.track_positions` alone decides movement
  direction (clockwise). `tests/test_board_geometry.py` locks continuity,
  clockwise winding, and start/yard/home alignment — change geometry only
  with those tests green and a headless PNG render inspected. The shared lap
  is one cell shorter than the track (`layout.lap_length`: the classic 51
  cells for four players, 64 for five, 77 for six); saves carry `lap_version`
  (now 2), and `LudoGame.from_dict` migrates older saves.
- Monopoly specifics: a human who cannot pay a debt enters the
  `"raise_funds"` state instead of going bankrupt at once. Debts queue
  first-in, first-out; the player sells or mortgages, then calls
  `pay_debts()` or `declare_bankruptcy()`, and play resumes through
  `_continue_after_landing()`. Debts are never saved.
- Chess specifics: the bot never thinks on the main thread. `bot.BotWorker`
  searches a copy of the position on a background thread and the shell polls
  `done` once per frame; only the main thread plays moves. Our engine is
  limited by a node budget (deterministic in tests), never by the clock.
  Levels 6-11 are Stockfish over UCI through one shared, lock-guarded
  `StockfishSession`; if no binary is found, or it fails, those levels fall
  back to our engine at full strength and the window says so. Stockfish is a
  separate GPL program the build bundles only when `engines/stockfish.exe`
  exists; never import or vendor its code. Level Elo labels come from
  `calibrate.py`; re-run it after changing the engine or a level's knobs,
  and run its Stockfish matches on an otherwise idle machine (Stockfish
  thinks for a fixed time, so a busy CPU weakens it and inflates our score).
- The Long Grass specifics: the engine works through an `agenda`, a list of
  steps; `_step_<name>` returns True when it has to wait for a decision, and
  whatever causes something else puts new steps at the front. `options()`
  lists every legal decision for tests and the AI (for a coalition only a few
  sensible ones; `proposal_error` judges the rest). Saves exist only at the
  start of a turn (`pre_roll`). The AI judges the options in months in power:
  every action it picks from `options()` needs a `judge_<action>` in `ai.Mind`.
  Judging uses the game's random numbers, so whoever only watches or advises
  does it inside `ai.only_looking(game)`. After changing a rule or a number, run
  `simulation.py --games 600 --jobs 3` and compare with the targets in its
  docstring.
- The Long Grass window: the engine is always ahead of the picture. Until the
  picture has caught up (a token walks, or the last vote of a term is shown),
  draw from `_shown_game()` and never from the live game, or the screen gives
  the result away. News comes from `drain_news()` and is told one headline after
  the other, each until it has been in sight for `NEWS_DELAY_MS`; a dialog hides
  it. New choices ignore the mouse and the keyboard for `PRESS_GUARD_MS`; tests
  press through `click` and `press` in `tests/window.py`, which wait for that
  like a person who looks first.
- The Long Grass is satire with real party names, so it has to stay fair: no
  card, bill, question or lobby names a party or a politician, none touches
  religion, caste or tragedy, no scandal refers to a real case, and every
  party starts equally strong. `tests/test_content.py` and
  `test_board_data.py` hold the parts a machine can check.
- Chess, Ludo, Monopoly and The Long Grass drawing: everything goes through
  `canvas.Canvas`, in page coordinates (1280x900; Monopoly and The Long Grass
  1280x880); it draws at the screen's real resolution, windowed or fullscreen.
  Never draw on the display surface directly, and never measure text with a raw
  `pygame.font.Font`: use `ScaledFont`, whose sizes are page pixels. The
  background and the empty board are drawn once per window size and copied each
  frame.
- Fullscreen: every game switches with F11, Alt+Enter and a button, saves the
  choice beside the sound setting, and falls back to its window if the display
  refuses. In the pygame games `_open_display` is the only place that opens a
  window; whatever is cached for one screen size must be dropped there, or
  carry that size in its key. Orbital Orchard
  still draws a fixed 1024x1280 canvas and scales it in `_present`;
  `AssetLibrary.build_side_sky` continues the sky beside it, so a change to
  the background must work outside the page too. Solitaire draws in layout
  pixels and then enlarges the canvas items (`place_on_canvas`); font sizes,
  line widths and dashes must go through `font`, `line` and `dashes`, and
  mouse positions through `layout_point`.
- Windows display scaling: each game asks for real pixels before its first
  window opens and multiplies its window size by `_display_scale()`, but never
  beyond what fits on the desktop without the taskbar.
- Chess resigning and draws: `bot.should_resign`, `accepts_draw` and
  `should_offer_draw` are pure rules over the bot's own scores (centipawns,
  the bot's view; None for a move it did not have to think about). Neither
  runs when two bots play each other. The resign limits in `settings.py` were
  measured on 280 games played on to the end; measure again before lowering
  one.
- Chess reviews: `history.json` holds the last five finished games. The
  result is stored beside the moves, because moves cannot show a resignation
  or an agreed draw. Analysis runs in `review.AnalysisWorker`, which only
  reads the record; the window copies its results in, and must close it
  whenever the review is left.
- Audio: every game plays procedural sound effects and a looping track
  through its `audio.py`. The Ludo, Monopoly, Chess and Long Grass engines
  push event names (`roll`, `capture`, `go_salary`, ...) onto an unsaved
  `events` queue; the shell drains it once per frame and maps events to
  sounds, so AI turns are heard too. (The Long Grass's effects have the names
  of its events, so a new event needs a recipe of the same name.) Ctrl+M
  toggles sound in every game, and the choice is saved (Ludo and Chess
  `stats.json`, Monopoly and The Long Grass `options.json`, Orbital
  `save_data.json`, Solitaire's score file); `persist=False` never writes it,
  and always opens a window.

## 5. Coding conventions

- Python 3.12+; `from __future__ import annotations`; modern typing
  (`X | None`, pep585 builtins). Line length 120 (ruff enforces).
- **Self-contained games.** Never import across game folders and never
  create a shared package. Small helpers (`_atomic_write`, `_log_error`,
  `_resource_path`, window scaling, `canvas.py`) are deliberately duplicated
  per game so each folder builds into a standalone exe; keep the copies
  textually consistent when you touch one. (Solitaire's `_log_error(error, save_dir)`
  takes its folder as a parameter, because `KlondikeGame`'s save path is
  injectable; otherwise it matches the others.) The block between
  `# ---- shared audio core ----` and `# ---- end shared audio core ----` in
  each `audio.py` must stay byte-identical across all six games; recipes
  and tuning live in each game's `settings.py` (Solitaire: `solitaire.py`).
- The folder names contain spaces — always quote paths in commands, specs,
  and CI.
- Flat module layout: game code does `from game import ...`; tests insert
  the game folder into `sys.path` first (the shim at the top of every test
  file). Because all six games share module names (`main`, `game`,
  `settings`, ...), tools that build one module graph (mypy, pytest) must be
  run per game folder — never across the whole repo at once.
- `settings.py` owns every tuning knob, named and commented with the "why".
  No bare magic numbers in logic code.
- Docstring style: every module and def carries a docstring; beginner-facing
  explanations use full-sentence prose, with "Beginner note:" blocks for
  concepts a newcomer would trip on. Match this in new code.
- Persistence: saves live under `%APPDATA%\<Game>\` (never next to the
  source — PyInstaller one-file builds unpack to a temp dir), written via
  the atomic temp-file + `os.replace` pattern, with failures logged to
  `error.log` rather than crashing the game.
- Type-narrowing `assert`s are the house pattern for Optional state whose
  invariant the UI guarantees (e.g. Monopoly's `_require_game()`); bandit's
  B101 is skipped for this reason. Do not use asserts for input validation.
- Randomness always flows through each game's seeded `random.Random` (or
  `random` for cosmetics only) — that is what makes simulations and tests
  reproducible. B311 is skipped: dice are not cryptography.

## 6. Quality gates (run before claiming done)

Install once: `pip install -r requirements-dev.txt` plus
`pip install -r "Python Ludo Game/requirements.txt"` (any one game's
requirements file provides pygame-ce for all six; Solitaire uses it for
audio only). Optionally install Stockfish (`apt install stockfish`, or put a
binary on the `PATH`) so Chess's real-engine test runs instead of skipping;
CI installs it.

From the repo root, all of these must pass — CI runs them on Python 3.12, 3.13
and 3.14, and adds the five autotests (§8), `pre-commit validate-config` and
`pip-audit`:

```powershell
# Headless env for the pygame games (PowerShell syntax)
$env:SDL_VIDEODRIVER = 'dummy'; $env:SDL_AUDIODRIVER = 'dummy'

# Tests with coverage floors, run FROM INSIDE each game folder
cd "Python Ludo Game";     python -m pytest tests -q --cov=game --cov=board --cov=ai --cov=models --cov-fail-under=95; cd ..
cd "Python Monopoly Game"; python -m pytest tests -q --cov=game --cov=ai --cov=cards --cov=board_data --cov=player --cov-fail-under=95; cd ..
cd "Python Sputnika Game"; python -m pytest tests -q --cov=merge_logic --cov=physics --cov=rules --cov-fail-under=97; cd ..
cd "Python Solitaire Game"; python -m pytest tests -q --cov=solitaire --cov-fail-under=88; cd ..
cd "Python Chess Game";    python -m pytest tests -q --cov=chess_rules --cov=game --cov=engine --cov=openings --cov=stockfish --cov=bot --cov=review --cov-fail-under=98; cd ..
cd "Python Long Grass Game"; python -m pytest tests -q --cov=game --cov=parliament --cov=ai --cov=lobbies --cov=cards --cov=debate --cov=board_data --cov=models --cov-fail-under=98; cd ..

# Static gates (repo root)
python -m compileall -q .
python -m ruff check .
python -m mypy "Python Ludo Game"
python -m mypy "Python Monopoly Game"
python -m mypy "Python Sputnika Game"
python -m mypy "Python Solitaire Game"
python -m mypy "Python Chess Game"
python -m mypy "Python Long Grass Game"
python -m bandit -c pyproject.toml -r . -q
```

Hard rules:
- Coverage floors may be raised as coverage grows; **never lower one** to
  make a failing change pass.
- If you change a CI command, change the identical command here in §6 in the
  same commit.
- Tool versions are pinned in `requirements-dev.txt` and mirrored in
  `.pre-commit-config.yaml` (the ruff rev) — bump them together. Dependabot's
  `dev-toolchain` multi-ecosystem group already does this in one PR; keep
  both entries in that group if you edit `.github/dependabot.yaml`.
- Pre-commit hooks are check-only; never add hooks that rewrite files.

## 7. Windows / PowerShell gotchas

The owner develops on Windows 11 with PowerShell 5.1:

- No `&&` / `||` chaining in PowerShell 5.1 — use `;` or `if ($?) { ... }`.
- `Out-File`/`Set-Content` default to UTF-16; pass `-Encoding utf8` (and
  note PS 5.1 writes a BOM — for files other tools parse, prefer
  `[System.IO.File]::WriteAllText(...)`, which writes BOM-free UTF-8).
  Multi-line commit messages: write to a temp file, then `git commit -F`.
- Always quote the space-containing game folder paths.
- Headless runs need `SDL_VIDEODRIVER=dummy` (and `SDL_AUDIODRIVER=dummy`);
  in CI these are job-level env vars.

## 8. Testing conventions

- Framework: `unittest`-style classes, run via pytest (CI) or
  `python -m unittest discover -s tests` (both work). Every test module,
  class, and test carries a docstring stating the behaviour under test.
- Tests are engine-first and fully headless: pygame under the SDL dummy
  driver. Solitaire tests never instantiate `Tk()`: they test `KlondikeGame`
  directly, and build `SolitaireApp` with `object.__new__` and a mocked
  root, canvas and messagebox to test its handlers and drawing.
- Audio tests set `SDL_AUDIODRIVER=dummy` (as well as the video driver)
  before importing pygame, and assert on requested sound names and
  rendered buffers, never on audible output.
- Full-app smoke tests: `LUDO_AUTOTEST=1`, `MONOPOLY_AUTOTEST=1`,
  `ORBITAL_ORCHARD_AUTOTEST=1`, `CHESS_AUTOTEST=1` and `LONG_GRASS_AUTOTEST=1`
  each play a short hidden-window session of `main.py` and exit 0. They run the
  app with `persist=False`, so existing saves are read but never written.
- Layout and text-fit tests must hold under other fonts too: CI runners
  resolve font names differently (DejaVu Sans, Liberation Sans, or pygame's
  default). Leave real margin instead of asserting a 1-px fit, and check
  colour contrast on the chosen colours, never on antialiased pixels.
- Visual changes to the Ludo board: render each mode headless to a PNG and
  inspect it (create a small scratch script that calls
  `BoardRenderer.draw`/`draw_static` and `pygame.image.save`), in addition
  to keeping `tests/test_board_geometry.py` green.
- Determinism: seed every game/simulation in tests; never sleep or rely on
  wall-clock time.

## 9. Building the executables

From inside a game's folder:

```powershell
pip install pyinstaller
pyinstaller "Ludo Game.spec"   # or the matching spec in that folder
```

Output lands in `dist\`. The specs produce single-file, windowed exes.
Bundled read-only resources (window icons) are declared in the spec's
`datas` and resolved at runtime through that game's `_resource_path()`
(which handles `sys._MEIPASS`). Save data is NOT bundled — it lives in
`%APPDATA%` so it survives rebuilds and moves.

Chess also bundles `engines/stockfish.exe` when it exists (download the
official build first; see `Python Chess Game/engines/README.md`), with its
GPL licence text and `THIRD_PARTY_NOTICES.md`. Without it the exe still
builds and levels 6-11 use our own engine.

## 10. Git and PR conventions

- Branch names: `claude/<topic>` or `codex/<topic>` by agent, kebab-case.
- Commits: imperative, single-purpose subject; body explains what and why.
  Stage related work into separate commits rather than one mega-commit.
- Never commit generated output: `build/`, `dist/`, `*.exe`, `__pycache__`
  (all gitignored) or save-data JSON (saves live in `%APPDATA%`; `.gitignore`
  only catches the two oldest file names, so look before you add).
- PRs target `main`, one topic per PR, imperative title, body summarising
  the change plus how it was verified. All §6 gates must be green locally
  before pushing; the `Quality & Security` workflow must be green before
  merging.
- Do not amend or force-push shared history; add follow-up commits instead.
- **Final review on completion.** When a job is done, before the final
  report or PR hand-off, run `/code-review` and `/security-review` one final
  time over the job's whole diff (for a stacked PR, against its base
  branch). Verify each finding: fix real bugs test-first in follow-up
  commits with the §6 gates green, and report intentional behaviour,
  out-of-scope items and anything left unfixed to the owner instead of
  silently dropping it.

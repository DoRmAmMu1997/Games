# Chess

A desktop **Chess** game built in Python with `pygame-ce`. Play against a bot
with ten levels, from about 800 Elo (a beginner who leaves pieces hanging) to
about 1800 (a strong club player), with every rule of chess: castling, en
passant, promotion, check, checkmate, stalemate and all the automatic draws.
Win at Level 10 without a takeback and a hidden eleventh level wakes up:
**The Final Boss**.

Between games, **Learn** teaches chess from how the pieces move to rook
endgames in 24 short illustrated lessons, and **Puzzles** sets tactics to
solve: mates in one to three and winning combinations.

After a game, **Review** replays it with a coach's eye: an evaluation bar,
your mistakes marked, and the better move shown as an arrow. The bot knows
when to resign, and either of you can offer a draw. Press **F11** to play
fullscreen.

Everything you see and hear is made in code: the pieces are drawn from
shapes, and the sound effects and the calm waltz playing in the background
are synthesised when the game starts.

## Project Structure

- `main.py` - Pygame window, menus, input, bot pacing and persistence.
- `settings.py` - level table, evaluation and search knobs, colours, layout,
  timing, save paths, and the sound recipes and music score.
- `chess_rules.py` - UI-free rules: board, legal moves, check, mate, draws,
  FEN and SAN notation.
- `game.py` - one game's state: turns, takebacks, resigning, draw offers,
  results, saves.
- `engine.py` - the bot: alpha-beta search and evaluation, with per-level
  weakening.
- `openings.py` - 179 named opening lines the bot plays from and the window
  names.
- `bot.py` - runs the bot's thinking on a background thread, decides when it
  resigns or wants a draw, and holds the shared Stockfish session.
- `review.py`, `review_screen.py` - the last five games: saving, analysing
  and replaying them, and the two screens that show them.
- `lessons.py`, `puzzles.py` - the Learn screen's lessons and the tactic
  puzzles (with `PuzzleRun`, which checks your moves and plays the replies).
- `stockfish.py` - talks to a Stockfish engine over UCI (levels 6-11 and
  `calibrate.py`).
- `pieces.py`, `board_render.py`, `ui.py` - procedural pieces, the board,
  buttons and text; `wording.py` - the names of the levels and endings.
- `canvas.py` - draws the 1280x900 layout at the screen's real resolution, so
  it stays sharp at every size.
- `audio.py` - the procedural synthesizer, sound-effect bank, and music looper
  (its core is shared word for word with the other games in this repository).
- `calibrate.py` - measures each level's strength (a development tool).
- `tests/` - perft move-generation counts, rules, game state, engine, opening
  book, UCI adapter, reviews, sound and headless window coverage.
- `requirements.txt`, `Chess.spec` - dependency and PyInstaller recipe.
- `chess_icon.ico`, `chess_icon.png` - the `.exe` icon, and the window icon
  (the 256px image from inside the `.ico`, which pygame cannot decode).
- `engines/` - where the Stockfish binary goes for a build (only its README
  is committed); `licenses/` and `THIRD_PARTY_NOTICES.md` - Stockfish's GPL
  licence text and how it is bundled.

## Requirements

- Python 3.12 or newer.
- `pygame-ce`.

```bash
pip install -r requirements.txt
```

## Run

```bash
python main.py
```

## How to Play

From the menu, choose **Play**, pick your colour (White, Black or Random) and
a level, then **Start Game**. Your last choices are remembered.

- **Move:** click a piece, then a highlighted square, or drag it there. Dots
  mark empty squares it can reach; rings mark captures.
- **Promotion:** a picker offers queen, rook, bishop or knight (or press `Q`,
  `R`, `B`, `N`).
- **Takeback** (`Ctrl+Z`) undoes your last move and the bot's reply.
- **Resign** asks for a second click to confirm.
- **Offer Draw** asks the bot, which looks at the position and answers at
  once. It agrees when it is worse, or when the game is level and at least 30
  moves old. After a "no" you can ask again five moves later. When the bot
  offers one itself, the button turns gold and reads **Accept**; making a
  move declines.
- **Flip** (`F`) turns the board around.
- **F11** (or `Alt+Enter`, or **Fullscreen** on the menu) switches between
  the window and the whole screen. The choice is remembered.
- **Esc** drops a picked-up piece, or saves and returns to the menu.
- **Ctrl+M** switches all sound off and on, on every screen.

The game ends automatically on checkmate, stalemate, insufficient material,
the fifty-move rule or threefold repetition. It also ends when the bot
resigns, which counts as a full win: it gives up once it has been hopelessly
behind for three of its turns in a row. The panel shows the opening
being played, the move list and the pieces each side has captured.

## Review Your Games

The last five games you finished are kept. Open them with **Review Games** on
the menu, or **Review** right after a game.

- **Step through:** the four arrow buttons, the arrow keys, `Home` and `End`,
  or click any move in the list. **Flip** (`F`) turns the board.
- **Analysis:** it starts by itself and fills in while you look around, about
  25 seconds for a long game. The bar beside the board shows who is winning.
  `?!` marks an inaccuracy, `?` a mistake and `??` a blunder, and an arrow
  shows what was better. **Next Mistake** (`N`) walks through your own
  mistakes and blunders.
- A move is judged by the winning chance it gave away, so the same slip
  weighs less in a game that is already won. Opening-book moves are never
  marked.

Stockfish does the analysis when it is there. Without it our own engine does:
slower, and it misses subtler mistakes. Each game is analysed only once.

## Learn and Puzzles

- **Learn:** pick a tier (Beginner, Intermediate, Advanced) and a lesson.
  Each page shows a position with arrows and ringed squares; `<` / `>` (or
  the arrow keys) turn the pages, and finishing a lesson ticks it off.
- **Puzzles:** find the best move for the side to move. Wrong moves are
  refused (try again), right ones are answered at once, and any checkmate
  counts. **Hint** rings the piece to move; **Retry** starts over. Solved
  puzzles are remembered, and the menu's Puzzles button opens the first one
  you have not solved yet.

The puzzle positions come from games the bot played against itself. Each was
kept only when Stockfish found one clearly best move (a forced mate, or a
win of at least two and a half pawns from a level position).

## The Levels

| Level | Strength | Played by |
|---|---|---|
| 1-5 | about 800, 910, 1020, 1130, 1240 Elo | this game's own engine (`engine.py`) |
| 6-10 | 1360, 1470, 1580, 1690, 1800 Elo | Stockfish, limited to that rating |
| 11, The Final Boss | about 2850 Elo | Stockfish |

Every rating sits on one scale: Stockfish's own limited-strength setting
(`UCI_LimitStrength` / `UCI_Elo`). Levels 6-10 are simply Stockfish set to
that number. Levels 1-5 were measured with `calibrate.py`: Level 5 scored
39% against Stockfish held to 1360 (Level 6), and each lower level was
placed by matches against the levels around it. These are engine-scale
ratings; how they compare with your online or club rating is only
approximate, which is why the game says "about".

**The Final Boss** stays locked until you win a game at Level 10 without
using a takeback.

Without a Stockfish binary (see below) the game still runs: levels 6-11 are
then played by our own engine at full strength (stronger than Level 5, though
short of Level 10), and the game says so on screen.

## Sound

- **Effects:** a woody knock for every move, a heavier double knock for a
  capture, two knocks for castling, a rising sparkle for promotion, a clear
  two-note warning for check, and a soft "nope" for a square the piece cannot
  reach.
- **Music:** a calm 30-second waltz in A minor. It renders in a background
  thread, so startup stays quick.
- **Draw offer:** a short, friendly question of two notes.
- **Game over:** a rising fanfare when you win, a gentle falling phrase when
  you lose, two calm notes for a draw, and an ominous rumble when the Final
  Boss wakes.
- **Mute:** `Ctrl+M` or a `Sound` button. The choice is saved as `"sound"` in
  `stats.json`.

## Save Data

```text
%APPDATA%\Chess\
    stats.json       results per level, the Final Boss unlock, your last
                     colour and level, lessons read, puzzles solved, and
                     the sound and fullscreen settings
    savegame.json    the in-progress game (saved after every move)
    history.json     your last five finished games and their analysis
```

The path is the same from source and from a packaged `.exe`. A save or
history file that turns out to be damaged is renamed (to `savegame.bad.json`
or `history.bad.json`), and the reason is noted in `error.log` in the same
folder.

## Test

From this folder:

```bash
python -m pytest tests -q
```

For a headless smoke test in PowerShell (a short seeded bot-against-bot game
in a hidden window that never writes your saves):

```powershell
$env:SDL_VIDEODRIVER='dummy'
$env:SDL_AUDIODRIVER='dummy'
$env:CHESS_AUTOTEST='1'
python main.py
```

## Stockfish

Levels 6 to 11 are played by [Stockfish](https://stockfishchess.org/), a free
(GPL-3.0) chess engine that runs as a separate program. When running from
source, the game finds `engines/stockfish.exe` (or `engines/stockfish`), then
a `stockfish` on the `PATH` or in `/usr/games`. Follow `engines/README.md` to
download the official build. See `THIRD_PARTY_NOTICES.md` for the licence.

## Build a Standalone .exe

```bash
pip install pyinstaller
pyinstaller Chess.spec
```

The finished executable is written to `dist\Chess.exe`. If
`engines/stockfish.exe` exists it is bundled inside, with its licence text;
otherwise levels 6-11 use our own engine.

## License

Part of this repository, released under the MIT License — see [LICENSE](../LICENSE).

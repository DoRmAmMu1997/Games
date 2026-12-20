# Chess

A desktop **Chess** game built in Python with `pygame-ce`. Play against a bot
with ten levels, from a beginner who leaves pieces hanging up to a solid club
player, with every rule of chess: castling, en passant, promotion, check,
checkmate, stalemate and all the automatic draws. Win at Level 10 without a
takeback and a hidden eleventh level wakes up: **The Final Boss**.

Everything you see and hear is made in code: the pieces are drawn from
shapes, and the sound effects and the calm waltz playing in the background
are synthesised when the game starts.

## Project Structure

- `main.py` - Pygame window, menus, input, bot pacing and persistence.
- `settings.py` - level table, evaluation and search knobs, colours, layout,
  timing, save paths, and the sound recipes and music score.
- `chess_rules.py` - UI-free rules: board, legal moves, check, mate, draws,
  FEN and SAN notation.
- `game.py` - one game's state: turns, takebacks, resigning, results, saves.
- `engine.py` - the bot: alpha-beta search and evaluation, with per-level
  weakening.
- `openings.py` - 179 named opening lines the bot plays from and the window
  names.
- `bot.py` - runs the bot's thinking on a background thread.
- `stockfish.py` - talks to a Stockfish engine over UCI (used by
  `calibrate.py`).
- `pieces.py`, `board_render.py`, `ui.py` - procedural pieces, the board,
  buttons and text.
- `audio.py` - the procedural synthesizer, sound-effect bank, and music looper
  (its core is shared word for word with the other games in this repository).
- `calibrate.py` - measures each level's strength (a development tool).
- `tests/` - perft move-generation counts, rules, game state, engine, opening
  book, UCI adapter, sound and headless window coverage.
- `requirements.txt`, `Chess.spec` - dependency and PyInstaller recipe.
- `chess_icon.ico`, `chess_icon.png` - the `.exe` icon, and the window icon
  (the 256px image from inside the `.ico`, which pygame cannot decode).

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
- **Flip** (`F`) turns the board around.
- **Esc** drops a picked-up piece, or saves and returns to the menu.
- **Ctrl+M** switches all sound off and on, on every screen.

The game ends automatically on checkmate, stalemate, insufficient material,
the fifty-move rule or threefold repetition. The panel shows the opening
being played, the move list and the pieces each side has captured.

## The Levels

Each level looks further ahead than the one before, makes fewer random
mistakes, and uses more of the opening book. The Elo shown for each level is
an estimate measured with `calibrate.py`, so read "about 1240 Elo" as "about".

**The Final Boss** stays locked until you win a game at Level 10 without
using a takeback.

## Sound

- **Effects:** a woody knock for every move, a heavier double knock for a
  capture, two knocks for castling, a rising sparkle for promotion, a clear
  two-note warning for check, and a soft "nope" for a square the piece cannot
  reach.
- **Music:** a calm 30-second waltz in A minor. It renders in a background
  thread, so startup stays quick.
- **Game over:** a rising fanfare when you win, a gentle falling phrase when
  you lose, two calm notes for a draw, and an ominous rumble when the Final
  Boss wakes.
- **Mute:** `Ctrl+M` or a `Sound` button. The choice is saved as `"sound"` in
  `stats.json`.

## Save Data

```text
%APPDATA%\Chess\
    stats.json       results per level, the Final Boss unlock, your last
                     colour and level, and the sound on/off setting
    savegame.json    the in-progress game (saved after every move)
```

The path is the same from source and from a packaged `.exe`.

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

## Build a Standalone .exe

```bash
pip install pyinstaller
pyinstaller Chess.spec
```

The finished executable is written to `dist\Chess.exe`.

## License

Part of this repository, released under the MIT License — see [LICENSE](../LICENSE).

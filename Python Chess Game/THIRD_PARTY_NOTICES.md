# Third-party notices

## Stockfish

Levels 6 to 11 of this game are played by [Stockfish](https://stockfishchess.org/),
a free chess engine by the Stockfish developers (see the AUTHORS file in its
source). Stockfish is licensed under the **GNU General Public License,
version 3** — the full text is in [`licenses/Stockfish-COPYING.txt`](licenses/Stockfish-COPYING.txt).

- **Not part of this repository.** No Stockfish code or binary is committed
  here. When you build the `.exe`, you download the official Windows build
  yourself and place it in `engines/` (see `engines/README.md`); the build
  then bundles it, unchanged, together with the licence text and this notice.
- **A separate program.** The game starts Stockfish as its own process and
  talks to it over the UCI text protocol (`stockfish.py`); it never links to
  or imports Stockfish. That is why this game's own code stays under the MIT
  licence while the bundled engine stays under the GPL.
- **Source code.** Stockfish's complete source for every release is
  published at <https://github.com/official-stockfish/Stockfish> (the
  release tag matching the bundled build, for example `sf_17.1`). Anyone who
  receives the `.exe` may get that source from there, under the GPL.

Without a Stockfish binary the game still runs: levels 6 to 11 are then
played by this game's own engine at full strength, and the game says so on
screen.

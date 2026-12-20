# engines/

Put the Stockfish binary here before building the `.exe` (or to play levels
6-11 against Stockfish when running from source). Nothing in this folder
except this file is committed.

1. Download an official Windows build from
   <https://github.com/official-stockfish/Stockfish/releases> (for example the
   `sf_17.1` release). The plain `x86-64` build runs on any 64-bit PC; the
   `avx2` build is faster on CPUs from roughly 2015 on.
2. Check the download's SHA-256 against the one shown on the release page.
3. Unzip it, rename the `.exe` inside to `stockfish.exe`, and put it here, as
   `engines/stockfish.exe`.

On Linux and macOS a `stockfish` program on the `PATH` (or in `/usr/games`,
where Debian and Ubuntu's `apt install stockfish` puts it) is found
automatically, so nothing needs to go here.

Stockfish is GPL-3.0 software; see `../THIRD_PARTY_NOTICES.md`.

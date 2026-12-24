"""A tiny stand-in for a UCI chess engine, used by ``test_stockfish``.

It speaks just enough of the UCI protocol for the adapter tests. Its first
command-line argument picks a behaviour, so the tests can check what the
adapter does when an engine misbehaves:

- ``good``: answers every command; ``go`` replies ``bestmove e2e4`` (or the
  move named by a ``setoption name FakeMove value ...`` command). It reports
  a score of 20 centipawns, or the one named by ``setoption name FakeScore
  value cp.-950`` (or ``mate.-3``, or ``none`` for no score at all).
- ``silent``: never answers ``go`` (the adapter must time out).
- ``crash``: exits as soon as it is asked to think.
- ``garbage``: answers ``go`` with a best move that is not UCI text.
- ``no_uciok``: never finishes the handshake.
- ``stubborn``: ignores ``quit`` (the adapter must stop it).

It writes every command it received to the file named by its second
argument, so tests can inspect exactly what was sent.
"""

from __future__ import annotations

import sys


def main() -> int:
    """Read UCI commands from stdin until ``quit`` and answer them as the chosen behaviour."""

    mode = sys.argv[1]
    log_path = sys.argv[2]
    best, score = "e2e4", "cp.20"
    with open(log_path, "a", encoding="utf-8") as log:
        for raw in sys.stdin:
            line = raw.strip()
            log.write(line + "\n")
            log.flush()
            if line == "uci":
                if mode == "no_uciok":
                    continue
                print("id name FakeFish", flush=True)
                print("option name UCI_Elo type spin default 1320 min 1320 max 3190", flush=True)
                print("uciok", flush=True)
            elif line == "isready":
                print("readyok", flush=True)
            elif line.startswith("setoption name FakeMove value "):
                best = line.rsplit(" ", 1)[1]
            elif line.startswith("setoption name FakeScore value "):
                score = line.rsplit(" ", 1)[1]
            elif line.startswith("go"):
                if mode == "silent":
                    continue
                if mode == "crash":
                    return 3
                if score != "none":
                    print("info depth 1 seldepth 1 score cp 5 nodes 20 pv " + best, flush=True)
                    print(f"info depth 2 score {score.replace('.', ' ')} nodes 40 pv " + best, flush=True)
                    # A real engine also reports unfinished scores like this one; they must be ignored.
                    print("info depth 3 score cp 9999 lowerbound nodes 60 pv " + best, flush=True)
                print("bestmove " + ("??" if mode == "garbage" else best), flush=True)
            elif line == "quit" and mode != "stubborn":
                return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Games without a window: hundreds of all-AI matches to check the balance.

Every seat is played by the computer. Each game has a seed, which also picks
its four parties, so the same seed always plays the same game and a batch is
a fair before-and-after comparison when a rule changes.

Usage, from this folder:

    python simulation.py --games 600 --jobs 3

prints a JSON summary. The numbers to look at, and what they should be:

- ``finished``: all games.
- ``wins_by_party``: 0.19 to 0.31 of the games that party played. With four
  players 0.25 is perfectly fair.
- ``wins_by_seat``: the same, because the order of play should not matter.
- ``wins_by_lobby``: below 0.35 for whoever picked that lobby at the start.
- ``first_pm_wins``: below 0.5, so a bad first election can be made up for.
- ``falls_per_game``: 0.5 to 2 governments that do not last their term.
- ``games_with_a_turned_vote``: above 0.5. In most games a lobby should make
  somebody vote against their own interest.
- ``actions`` and ``scandal_answers``: no choice that nobody ever makes.
"""

from __future__ import annotations

import argparse
import json
import random
from collections import Counter
from collections.abc import Iterable
from concurrent.futures import ProcessPoolExecutor
from itertools import repeat

import ai
from board_data import PARTIES
from cards import BILLS
from game import VOTES, LongGrassGame
from settings import TOTAL_PLAYERS

# A game takes about 360 decisions. This many mean that it is stuck.
PATIENCE = 5000


def turned_by_a_lobby(game: LongGrassGame) -> bool:
    """True if the player about to vote on a bill would vote differently without its lobby.

    This measures whether lobbies matter. An observer with perfect judgement
    rates all three votes twice, with and without the lobby's wish. If the
    favourite changes, the lobby has turned the vote. The observer leaves no
    trace: the game goes on as if nobody had watched.
    """

    vote = game.vote
    if vote is None or vote.bill is None:
        return False
    mind = ai.Mind(game, ai.Profile("Observer", wit=0.0, noise=0.0))
    kind = BILLS[vote.bill].kind
    with ai.only_looking(game):
        with_lobby = {choice: mind.judge_cast_vote(choice) for choice in VOTES}
        without = {choice: worth - mind.lobby_pull(kind, choice) for choice, worth in with_lobby.items()}
    # The favourite is the choice with the highest worth. ``max`` over a dict
    # goes through its keys, and ``key`` tells it to compare their values.
    return max(with_lobby, key=with_lobby.__getitem__) != max(without, key=without.__getitem__)


def run_game(seed: int, level: str) -> dict:
    """Play one seeded game and return what is worth counting.

    ``level`` is a key of ``ai.PROFILES``, and all four players have it. The
    result holds only plain numbers and texts, because a batch may send it from
    one process to another.
    """

    parties = random.Random(seed).sample(sorted(PARTIES), TOTAL_PLAYERS)
    game = LongGrassGame([(f"AI {seat + 1}", False, party) for seat, party in enumerate(parties)], seed, level)
    events: Counter[str] = Counter()
    actions: Counter[str] = Counter()
    answers: Counter[str] = Counter()
    lobbies: list[str] = []
    turned = decisions = 0
    # One decision at a time, until the game is over. The limit is there in
    # case a new rule makes games go round in circles.
    while game.phase == "playing" and decisions < PATIENCE:
        # What was decided, noted before the decision changes it.
        state = game.awaiting
        # True counts as 1 and False as 0, so this counts the turned votes.
        turned += state == "vote" and turned_by_a_lobby(game)
        ai.take_action(game)
        decisions += 1
        for event in game.drain_events():
            events[event] += 1
            if state == "action":
                actions[event] += 1
            elif state == "scandal":
                answers[event] += 1
        # The draft has just ended: remember who started with which lobby.
        if state == "draft" and game.awaiting != "draft":
            lobbies = [player.lobbies[0].key for player in game.players]
    return {
        "seed": seed,
        "finished": game.phase == "game_over",
        "decisions": decisions,
        "parties": parties,
        "lobbies": lobbies,
        "winner": game.standings()[0].index,
        "first_pm": game.past_pms[0] if game.past_pms else None,
        "months": [player.months for player in game.players],
        "turned_votes": turned,
        "events": dict(events),
        "actions": {name: actions[name] for name in ACTION_EVENTS if actions[name]},
        "scandal_answers": {name: answers[name] for name in ANSWER_EVENTS if answers[name]},
    }


# The events that show what a party did with its turn (a bill comes before the
# action and does not end the turn), and how a scandal was answered.
ACTION_EVENTS = ("campaign", "court", "funds", "bill", "water", "motion")
ANSWER_EVENTS = ("admit", "deny_ok", "deny_fail", "blame", "kick")


def _shares(wins: Counter[str], played: Counter[str]) -> dict[str, float]:
    """Return how often each name won, as a share of the games it took part in.

    A party sits at only half of the tables, so its wins have to be compared
    with its own games and not with all of them.
    """

    return {name: round(wins[name] / played[name], 3) for name in sorted(played)}


def _summarize(results: list[dict], level: str) -> dict:
    """Turn single results into the averages that the module's docstring explains."""

    games = len(results)

    def per_game(values: Iterable[float]) -> float:
        """Return an average over all games."""

        return round(sum(values) / games, 3)

    # How many games each party and each lobby took part in, and how many of them it won.
    played: dict[str, Counter[str]] = {"parties": Counter(), "lobbies": Counter()}
    won: dict[str, Counter[str]] = {"parties": Counter(), "lobbies": Counter()}
    for result in results:
        for kind in played:
            played[kind].update(result[kind])
            # The winner's party, or lobby, as a list of one. ``update`` counts
            # the items of a list; a bare text would be counted letter by
            # letter.
            won[kind].update(result[kind][result["winner"]:result["winner"] + 1])
    # All events of all games together.
    totals: dict[str, Counter[str]] = {kind: Counter() for kind in ("actions", "scandal_answers", "events")}
    for result in results:
        for kind, counter in totals.items():
            counter.update(result[kind])
    # Everybody's months from the winner's down, to see how close the games were.
    ranked = [sorted(result["months"], reverse=True) for result in results]
    return {
        "games": games,
        "level": level,
        "finished": sum(result["finished"] for result in results),
        "decisions_per_game": per_game(result["decisions"] for result in results),
        "wins_by_party": _shares(won["parties"], played["parties"]),
        "wins_by_seat": [per_game(result["winner"] == seat for result in results) for seat in range(TOTAL_PLAYERS)],
        "wins_by_lobby": _shares(won["lobbies"], played["lobbies"]),
        "first_pm_wins": per_game(result["winner"] == result["first_pm"] for result in results),
        "falls_per_game": round(totals["events"]["fall"] / games, 3),
        "elections_per_game": round(totals["events"]["election"] / games, 3),
        "games_with_a_turned_vote": per_game(result["turned_votes"] > 0 for result in results),
        "winning_months": per_game(months[0] for months in ranked),
        "winning_margin": per_game(months[0] - months[1] for months in ranked),
        "actions": {name: round(count / games, 2) for name, count in totals["actions"].most_common()},
        "scandal_answers": {name: round(count / games, 2) for name, count in totals["scandal_answers"].most_common()},
        "lobby_events": {name: round(totals["events"][name] / games, 2)
                         for name in ("lobby", "lobby_upset", "lobby_walkout")},
    }


def run_batch(games: int, level: str, start_seed: int = 1, jobs: int = 1) -> dict:
    """Play games with the seeds ``start_seed``, ``start_seed + 1`` and so on, and return the summary.

    ``jobs`` is how many games run at the same time. The result does not depend
    on it: every game has its own seed, and the results come back in order.

    Beginner note: Python runs one piece of code at a time in a process, so a
    second *thread* would not make this any faster. A process pool starts
    several copies of Python instead and hands each of them some of the seeds.
    """

    seeds = range(start_seed, start_seed + games)
    if jobs == 1:
        return _summarize([run_game(seed, level) for seed in seeds], level)
    # Ten games at a time go to a process, because sending each one on its own
    # would cost time as well.
    with ProcessPoolExecutor(jobs) as pool:
        return _summarize(list(pool.map(run_game, seeds, repeat(level), chunksize=10)), level)


def main() -> None:
    """Read the command line, play the batch and print its summary as JSON."""

    parser = argparse.ArgumentParser(description="Play all-AI games of The Long Grass and summarise them.")
    parser.add_argument("--games", type=int, default=20)
    parser.add_argument("--level", choices=tuple(ai.PROFILES), default="minister")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--jobs", type=int, default=1, help="how many games to play at the same time")
    options = parser.parse_args()
    print(json.dumps(run_batch(options.games, options.level, options.seed, options.jobs), indent=2))


# Only when this file is started as a program, not when a test imports it. The
# worker processes of a batch import it too, and must not start batches of
# their own.
if __name__ == "__main__":
    main()

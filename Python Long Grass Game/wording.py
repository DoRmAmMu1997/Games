"""What the window says: short explanations, built from the same numbers as the rules.

Nothing here draws or decides anything. Every sentence that mentions a number
takes it from ``settings.py``, so the texts stay true when a rule is tuned. The
window asks for a text and puts it where it belongs: tips under the mouse,
lines in a dialog, and the help page.

Beginner note: an *f-string* such as ``f"Rs {amount} cr"`` is a text with
blanks in it. Python fills in whatever stands between the braces.
"""

from __future__ import annotations

from board_data import MAJORITY, SPACES, TOTAL_SEATS, Space, region_place
from cards import SCANDALS, BillCard
from game import LongGrassGame
from lobbies import LOBBIES
from settings import (
    BILL_GRUDGE,
    DEBATE_QUESTIONS,
    DEBATE_REFUSAL_LOSS,
    INQUIRY_LOSS,
    LOBBY_TEA,
    LOST_BILL_LOSS,
    MAX_ECONOMY,
    MONEY_BILL_PARTNER,
    MONEY_BILL_PM,
    MONTHS_PARTNER,
    MONTHS_PM,
    PARLIAMENT_ALLOWANCE,
    POACH_COST,
    POPULIST_AYE,
    POPULIST_ECONOMY,
    POPULIST_MOVER,
    POPULIST_NO,
    RALLY_COST,
    REFORM_ECONOMY,
    SELL_OFF_FUNDS,
    TERMS,
    TOTAL_YEARS,
    YEARS_PER_TERM,
)

DISCLAIMER = ("This is satire, and all of it is made up except the names of the parties. The scandals, bills, lobbies "
              "and leaders are invented, every party plays by the same rules, and none of them is connected with this "
              "game or endorses it.")
TAGLINE = "A board game about staying in power. Governing is optional."

# The invented leaders of the parties that nobody plays. In Hindi their names
# hint at tomorrow or the day after, assurances, promises and slogans.
LEADERS = ("Kal Parson", "Asha Vasan", "Vaada Kumar", "Naira Bazi")

# How a finished game ends for everybody, from first to last.
EPILOGUES = (
    "Writes a memoir, and wins an award for it. The jury was related.",
    "Stays on as Leader of the Opposition, and on every panel at nine.",
    "Is made governor of somewhere far away, for services to somebody else.",
    "Retires to a lakeside resort, where the phones are kept at reception.",
)


def crores(amount: int) -> str:
    """Return an amount of money, such as "Rs 8 cr".

    It says "Rs" because not every font has the sign for the rupee.
    """

    return f"Rs {amount} cr"


def count(number: int, noun: str) -> str:
    """Return a number with its noun, such as "1 seat" or "3 seats"."""

    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def listing(names: list[str]) -> str:
    """Return names as they are read out: "A", "A and B", "A, B and C"."""

    # All names but the last are joined with commas, and the last with an
    # "and". A single name, or none at all, is returned as it is.
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def role(game: LongGrassGame, seat: int) -> str:
    """Return what a party is at the moment, such as "Prime Minister, 8 posts" or "Opposition"."""

    if game.government is None:
        return "Waiting for a government"
    if not game.in_office(seat):
        return "Opposition"
    posts = count(game.posts_of(seat), "post")
    return f"Prime Minister, {posts}" if game.government.pm == seat else f"In government, {posts}"


def calendar(game: LongGrassGame) -> tuple[str, str]:
    """Return the year and what it is a part of, such as ("Year 3 of 15", "3 years to the election").

    The engine counts years from 0 and people count from 1, hence the + 1. At
    the end of a term the new year begins just before the election. Support has
    never been worth more than at that moment, so the calendar says what comes
    next.
    """

    # Once the game is over the engine's year is one past the last.
    year = min(game.year, TOTAL_YEARS - 1)
    left = YEARS_PER_TERM - year % YEARS_PER_TERM
    after = "the end" if year // YEARS_PER_TERM == TERMS - 1 else "the election"
    until = "the election comes first" if game.election_ahead() else f"{count(left, 'year')} to {after}"
    return f"Year {year + 1} of {TOTAL_YEARS}", until


def is_last_term(game: LongGrassGame) -> bool:
    """True once the last regular election has been held."""

    return game.year >= TOTAL_YEARS - YEARS_PER_TERM and not game.election_ahead()


def worth_of_support(game: LongGrassGame) -> str:
    """Return what support is good for at this point of the game."""

    if not is_last_term(game):
        return "Support turns into seats at the next election."
    if game.snap_used:
        return "No election is left, so support counts for nothing any more."
    return "No regular election is left. Support would only count in a snap election."


def space_help(space: Space) -> str:
    """Return what happens on a space of the board, for the tip under the mouse and the choice between two dice."""

    if space.region is not None:
        return (f"Win support in {region_place(space.region)}. A small rally is free, "
                f"a big one costs {crores(RALLY_COST)} and wins more.")
    return SPACE_HELP[space.kind]


# The same for every kind of space but the rallies, which depend on their region.
SPACE_HELP = {
    "parliament": f"Collect {crores(PARLIAMENT_ALLOWANCE)} whenever you reach or pass this corner.",
    "headline": "Something happens. It is rarely your fault.",
    "lobby": f"Sign a lobby that is on offer or unhappy with a rival. If there is none, take {crores(LOBBY_TEA)}.",
    "scandal": "Something about your party has come out.",
    "debate": (f"{DEBATE_QUESTIONS} questions on live television. Win support by not answering them, "
               f"or stay away and lose {DEBATE_REFUSAL_LOSS}."),
    "session": "Table a bill, whether you are in government or not. Only the PM can bring a money bill.",
    "inquiry": (f"Investigate a rival. A file they buried comes to light. If there is none, "
                f"they lose {INQUIRY_LOSS} support."),
    "long_grass": "You trip over one of the buried files. It may be anybody's, and its owner has to face it.",
    "resort": f"Invite members of another party to stay for {crores(POACH_COST)}. Some may change sides.",
    "commission": "Earn the right to demand another recount after an election.",
}


def space_of(position: int) -> Space:
    """Return the space at a position of the board."""

    return SPACES[position]


def scandal_title(card: int) -> str:
    """Return the headline of a scandal card."""

    return SCANDALS[card].title


def bill_effect(card: BillCard) -> str:
    """Return what a bill does if it passes, as its mover sees it."""

    if card.kind == "money":
        return (f"{crores(MONEY_BILL_PM)} for the PM and {crores(MONEY_BILL_PARTNER)} for each partner. "
                f"If it is lost, the government falls.")
    places = listing([region_place(region) for region in card.regions])
    if card.kind == "populist":
        return (f"Support in {places}: +{POPULIST_MOVER} for the mover, +{POPULIST_AYE} for every other aye, "
                f"{POPULIST_NO} for a no. The economy loses {-POPULIST_ECONOMY}.")
    if card.kind == "reform":
        return (f"The economy gains {REFORM_ECONOMY}, but not above {MAX_ECONOMY}. "
                f"The mover loses {BILL_GRUDGE} support in {places}.")
    return (f"{crores(SELL_OFF_FUNDS)} for the mover, and one public asset less for ministries to live on. "
            f"The mover loses {BILL_GRUDGE} support in {places}.")


def lobby_mood(game: LongGrassGame, seat: int, key: str) -> str:
    """Return how a lobby feels about the party that signed it: happy, one mistake from leaving, or upset."""

    deal = next(deal for deal in game.players[seat].lobbies if deal.key == key)
    name = game.label(seat)
    if deal.upset_until >= game.year:
        return f"It is upset with {name}: its help is suspended, and a rival could sign it."
    return f"One more broken promise and it leaves {name}." if deal.breaks else f"It is happy with {name}."


def wishes(game: LongGrassGame, kind: str) -> list[str]:
    """Return which lobbies want what from a vote on this kind of bill, one sentence for each.

    A bill's dialog shows them, so that nobody breaks a promise by accident,
    and everybody can see whose hands are tied.
    """

    return [f"{LOBBIES[key].name} expects {game.label(seat)} to vote {'aye' if vote == 'aye' else 'no, or not at all'}."
            for seat, (key, vote) in game.lobby_wishes(kind).items()]


# The help page: a heading and a few sentences each. The window sets it in two
# columns, in the largest font that fits.
HELP = (
    ("The goal",
     f"Spend more months in power than anybody else. A year as prime minister is worth {MONTHS_PM}, a year as a "
     f"partner in government {MONTHS_PARTNER}, and a year in opposition nothing. The game lasts {TOTAL_YEARS} years, "
     f"with an election every {YEARS_PER_TERM}."),
    ("Your turn",
     "Roll two dice and move by one of them. Deal with the space you land on, then take one action: campaign, court a "
     "bloc, raise funds, water the grass over a buried file, or move no confidence. The PM may also table a bill, "
     "once a year, before the action."),
    ("Elections",
     f"Support in each region turns into some of the {TOTAL_SEATS} seats, with a little luck. A good economy helps "
     "whoever is in government. If a region was unkind to you, a recount draws it again."),
    ("Governments",
     f"It takes {MAJORITY} seats. The largest party tries first. Blocs and rivals want cabinet posts for joining, and "
     "the posts you keep bring in money every year. Being in office costs support, because voters tire of everybody. "
     "After a government has fallen, whoever brought it down tries first, and if nobody succeeds there is a snap "
     "election, once a term."),
    ("Votes",
     "Players vote with all their seats. A bloc sides with those it likes more in total, so court the ones you need. "
     "It forgets a point of goodwill at the end of every term. A government that loses a money bill falls. Any other "
     f"lost bill costs its mover {LOST_BILL_LOSS} support."),
    ("Scandals",
     "Admit it, deny it, blame the party that governed before you, or kick the file into the long grass. There it "
     "grows until somebody finds it, and before every election somebody does. Water the grass to make a file smaller."),
    ("Lobbies",
     "Each one helps you and wants something in return. After one broken promise it stops helping for a while. After "
     "a second it joins a rival. Every lobby after the first makes your new scandals worse."),
    ("Debates",
     "One line of the three says nothing at all. Pick that one. An honest answer costs you, and a gaffe costs more."),
    ("Keys",
     "1 to 9 pick a choice, 0 the last one, and Enter the first. Esc goes back, H opens this page, Ctrl+M switches "
     "the sound, and F11 or Alt+Enter the full screen. A click on the board skips the wait for a computer player."),
)

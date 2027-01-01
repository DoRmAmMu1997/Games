"""The three card decks: scandals, headlines and bills, and how a deck is drawn.

Ground rules for new cards (``tests/test_content.py`` checks the first two):

- Every card can hit any party, so none names one.
- No real politicians, and nothing about religion, caste or tragedy.
- Scandals are invented. If a card reminds you of a real case, change it.

To add a card, add a line to one of the tables below. The engine finds it by
its place in the table and never mentions a card by name, so nothing else has
to change. Texts have to fit their dialog; ``tests/test_layout.py`` checks that
they do.
"""

from __future__ import annotations

import random
from dataclasses import dataclass


@dataclass(frozen=True)
class ScandalCard:
    """An embarrassment.

    ``severity`` (1 to 3) is how bad it is when it breaks. Each step costs
    support when it is admitted, makes a denial harder to believe, and makes
    the file dearer to kick into the long grass.
    """

    title: str
    text: str
    severity: int


SCANDALS = (
    ScandalCard("The Repeat Pothole",
                "One pothole has been repaired nine times on paper. The pothole was never told.", 1),
    ScandalCard("Miscellaneous Dignity",
                "Your office ordered a chair. The invoice adds a carpet, two peacocks and 'miscellaneous dignity'.", 1),
    ScandalCard("The Frequent Ribbon", "You have opened the same footbridge six times. It has asked for royalties.", 1),
    ScandalCard("Page Twelve", "Page twelve of your manifesto thanks the wrong party.", 1),
    ScandalCard("Forty Missing Files", "Forty files have gone missing from the Department of Missing Files.", 2),
    ScandalCard("The Study Tour",
                "Your team flew abroad for two weeks to study tap water. The report says: 'It comes out.'", 1),
    ScandalCard("Talent Begins at Home",
                "A nationwide search for the best candidate has ended at your own dinner table.", 2),
    ScandalCard("The Umbrella Scheme", "Ten thousand umbrellas arrived in two halves, six months apart.", 2),
    ScandalCard("Hot Microphone", "A microphone was left on, and you were heard saying what you actually think.", 2),
    ScandalCard("Saving Time",
                "Your speech on saving time lasted five hours. One listener has applied for a pension.", 1),
    ScandalCard("The Golden Sandwich",
                "The canteen accounts list one sandwich at Rs 4 lakh. The chutney was extra.", 2),
    ScandalCard("Crowd on Hire", "Half of your rally was also at your rival's rally. They have a loyalty card.", 1),
    ScandalCard("The Consultant's Advice",
                "A consultant was paid Rs 9 crore to advise you not to hire consultants.", 2),
    ScandalCard("The Stationery Warehouse",
                "Your hill cottage is registered as a government stationery warehouse. It has a pool.", 3),
    ScandalCard("The Phantom Train", "You flagged off a train that has not been built. It is already running late.", 1),
    ScandalCard("The Award-Winning Memoir",
                "Your memoir has won an award. You own the award, the jury and the publisher.", 1),
    ScandalCard("Tender Feelings",
                "The contract went to the lowest bidder, who was the only one told about the bidding.", 3),
    ScandalCard("The Night Shift",
                "The ministry's night staff turns out to be a timer switch and a coat on a chair.", 2),
    ScandalCard("The Exclusive Interview",
                "It emerges that you wrote the questions, the answers and the applause.", 2),
    ScandalCard("The National Alarm Clock",
                "You bought one alarm clock for the whole country. It cost Rs 70 crore, and it is slow.", 3),
)


@dataclass(frozen=True)
class Effect:
    """One thing a headline changes: ``amount`` of ``what`` for ``who``.

    Attributes:

    - who: whom it touches, a key of ``TARGETS``.
    - what: "support", "funds", "economy" (one value for the whole country, so
      ``who`` does not matter) or "goodwill" (a random bloc likes the player
      more).
    - amount: how much is added; below 0 it is taken away.
    """

    who: str
    what: str
    amount: int


@dataclass(frozen=True)
class HeadlineCard:
    """News that changes something at once, for good or ill. A card can have several effects."""

    title: str
    text: str
    effects: tuple[Effect, ...]


# Whom a headline can touch, and what the news calls them. "you" is whoever has
# drawn the card, and the news says their party's name instead.
TARGETS = {
    "you": "you",
    "government": "Government",
    "opposition": "Opposition",
    "everyone": "Everyone",
    "leader": "The leader",
    "last": "Last place",
}


def describe(effect: Effect, party: str) -> str:
    """Return an effect in words, such as "Government +2 support" or "BJP -Rs 8 cr".

    ``party`` is the name of whoever has drawn the card, which the card calls
    "you".

    Beginner note: ``:+d`` in an f-string writes a whole number with its sign,
    so 2 becomes "+2".
    """

    whom = party if effect.who == "you" else TARGETS[effect.who]
    if effect.what == "economy":
        return f"Economy {effect.amount:+d}"
    if effect.what == "goodwill":
        return f"A bloc likes {whom} more"
    sign = "+" if effect.amount > 0 else "-"
    amount = f"{sign}Rs {abs(effect.amount)} cr" if effect.what == "funds" else f"{effect.amount:+d} support"
    return f"{whom} {amount}"


def headline_news(card: HeadlineCard, party: str) -> tuple[str, str]:
    """Return a headline and the text below it, as the news tells them after ``party`` has drawn the card.

    Everybody at the table reads the news. A card that says "you" therefore
    begins with the name of the party it means.
    """

    personal = any(effect.who == "you" for effect in card.effects)
    effects = ", ".join(describe(effect, party) for effect in card.effects)
    return f"{party}: {card.title}" if personal else card.title, f"{card.text} {effects}."


HEADLINES = (
    HeadlineCard("Monsoon arrives on time", "The government takes full credit.", (Effect("government", "support", 2),)),
    HeadlineCard("Monsoon arrives late", "The government blames the clouds, which decline to comment.",
                 (Effect("government", "support", -2),)),
    HeadlineCard("Onion prices rise", "So do the opposition's spirits.",
                 (Effect("opposition", "support", 1), Effect("everyone", "economy", -1))),
    HeadlineCard("The cricket team wins", "Every party says it believed in them all along.",
                 (Effect("everyone", "support", 1),)),
    HeadlineCard("Economists call the economy 'fine'", "They were reached at home, by the lake.",
                 (Effect("everyone", "economy", 1),)),
    HeadlineCard("Think tank praises think tanks", "It also recommends funding one. You receive a sample.",
                 (Effect("you", "funds", 10),)),
    HeadlineCard("Your speech is trending", "Mostly for the long pause in the middle.", (Effect("you", "support", 2),)),
    HeadlineCard("Poll predicts a wave", "Its margin of error is the size of the country.",
                 (Effect("leader", "support", -2),)),
    HeadlineCard("Group chats go quiet for a day", "National productivity doubles.",
                 (Effect("everyone", "economy", 1), Effect("everyone", "funds", 3))),
    HeadlineCard("Traffic jam enters its third day", "The tea stalls inside it open a second branch.",
                 (Effect("government", "support", -1), Effect("everyone", "economy", -1))),
    HeadlineCard("A donors' dinner goes well", "The speeches were long, but so were the cheques.",
                 (Effect("you", "funds", 12),)),
    HeadlineCard("Party worker waves the wrong flag", "It is four hours before anybody notices.",
                 (Effect("you", "support", -2),)),
    HeadlineCard("Posters are printed upside down", "Approval rises. Nobody can explain it.",
                 (Effect("last", "support", 2),)),
    HeadlineCard("Auditors call your accounts 'imaginative'", "They did not mean it kindly.",
                 (Effect("you", "funds", -8),)),
    HeadlineCard("Foreign magazine: 'One to watch'", "It does not say why.",
                 (Effect("government", "support", 1), Effect("everyone", "economy", 1))),
    HeadlineCard("Old promise found in perfect condition", "Experts say it was never used.",
                 (Effect("you", "support", -2),)),
    HeadlineCard("Weather app beats every party for trust", "It was wrong about Tuesday, too.",
                 (Effect("everyone", "support", -1),)),
    HeadlineCard("Bloc is open to talks, closed to talks and busy", "All three statements came from one spokesman.",
                 (Effect("you", "goodwill", 1),)),
    HeadlineCard("Long weekend declared", "The government has never been so popular.",
                 (Effect("government", "support", 2), Effect("everyone", "economy", -1))),
    HeadlineCard("Stock market falls", "It gets up and denies that it ever fell.",
                 (Effect("everyone", "economy", -1),)),
    HeadlineCard("Exit poll held at a cinema exit", "The villain is leading.", (Effect("last", "support", 3),)),
    HeadlineCard("Committee to ask why there are so many committees", "It will report to a committee.",
                 (Effect("everyone", "funds", -4),)),
    HeadlineCard("Spokesman denies a rumour", "Nobody had heard it. Everybody has now.",
                 (Effect("leader", "support", -1), Effect("you", "support", -1))),
    HeadlineCard("Mango season begins", "All parties agree on something for the first time.",
                 (Effect("everyone", "funds", 5),)),
)


@dataclass(frozen=True)
class BillCard:
    """A bill the House can vote on.

    Attributes:

    - title, text: what it is called, and what its supporters say about it.
    - kind: "populist", "reform", "sell_off" or "money". The kind decides what
      the bill does; the engine carries out a "reform" in its method
      ``_pass_reform``.
    - regions: for a populist bill the regions it pleases, and for a reform or
      a sell-off the one it upsets. A money bill has none.
    """

    title: str
    text: str
    kind: str
    regions: tuple[str, ...] = ()


BILLS = (
    BillCard("The Free Pressure Cooker Bill", "One for every kitchen. Lids will follow in the second phase.",
             "populist", ("heartland", "east")),
    BillCard("The Second Sunday Bill", "Every week shall have two Sundays. Monday was not consulted.",
             "populist", ("west", "south")),
    BillCard("The Right to Mangoes Bill", "Every citizen gets a mango. Ripeness remains a state subject.",
             "populist", ("south", "central", "northeast")),
    BillCard("The Exam Postponement Bill", "All exams are postponed until everybody feels ready.",
             "populist", ("north", "heartland")),
    BillCard("The One Form Bill", "Replaces six hundred forms with one form of six hundred pages.",
             "reform", ("heartland",)),
    BillCard("The Moving Files Bill", "No file may rest on a desk for longer than its officer does.",
             "reform", ("north",)),
    BillCard("The Queue Abolition Bill", "Queues are abolished. Please line up to register.", "reform", ("west",)),
    BillCard("The Office Hours Bill", "Offices shall be open during office hours.", "reform", ("east",)),
    BillCard("The Railway Platforms Bill", "The trains stay public. Standing next to them will not.",
             "sell_off", ("central",)),
    BillCard("The Lighthouse Disposal Bill", "The buyer promises to keep the light on, during business hours.",
             "sell_off", ("south",)),
    BillCard("The Government Guest House Bill", "The guests are requested to leave by noon.", "sell_off", ("north",)),
    BillCard("The Public Parks Bill", "Looking at the grass will remain free.", "sell_off", ("west",)),
    BillCard("The Budget", "Income is up, spending is up, and the two have never met.", "money"),
    BillCard("The Supplementary Budget", "For everything the first budget forgot to mention.", "money"),
    BillCard("The Appropriation Bill", "Approves money that has already gone.", "money"),
    BillCard("The Contingency Fund Bill", "For emergencies, such as Thursday.", "money"),
)


class Deck:
    """A shuffled pile of card numbers that is shuffled again when it runs out.

    It holds positions in one of the tuples above, not the cards themselves, so
    it can be saved as plain numbers. Drawing from a pile, and not picking a
    random card each time, means that no card comes twice before all the others
    have been seen.
    """

    def __init__(self, size: int, order: list[int] | None = None) -> None:
        """Make a deck of ``size`` cards; ``order`` restores a saved pile (its last card is drawn next)."""

        self.size = size
        self.order = list(order or [])

    def draw(self, rng: random.Random) -> int:
        """Take the top card, shuffling a new pile first if the old one is used up.

        ``rng`` is the game's own random generator, so the same seed always
        gives the same cards.
        """

        # An empty list counts as False.
        if not self.order:
            self.order = list(range(self.size))
            rng.shuffle(self.order)
        return self.order.pop()

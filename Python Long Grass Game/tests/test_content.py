"""Checks for the written content: cards, lobbies, debate questions and the help page.

The game uses real party names, so its jokes have to be fair. These tests hold
the content to the ground rules in README.md: no card, lobby or question names
a party or a politician, or jokes about religion, caste or tragedy.

They cannot read between the lines. Whether a card reminds somebody of a real
case is for people to judge.
"""

from __future__ import annotations

import re
import sys
import unittest
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

GAME_DIR = Path(__file__).resolve().parents[1]
if str(GAME_DIR) not in sys.path:
    sys.path.insert(0, str(GAME_DIR))

import cards
import debate
import wording
from board_data import BLOCS, PARTIES, REGION_KEYS, SPACES
from lobbies import LOBBIES, wanted_vote

# Words that must never appear, in lower case. The lists are not complete, but
# they catch the obvious slips when somebody adds a card.
POLITICIANS = ("modi", "gandhi", "nehru", "shah", "kejriwal", "banerjee", "mamata", "yadav", "akhilesh", "mulayam",
               "mayawati", "stalin", "karunanidhi", "jayalalithaa", "vajpayee", "advani", "yogi", "adityanath",
               "thackeray", "pawar", "nitish", "lalu", "naidu", "patnaik", "yechury", "vijayan", "kharge", "owaisi")
SENSITIVE = ("hindu", "muslim", "sikh", "christian", "buddhist", "jain", "temple", "mosque", "church", "gurdwara",
             "god", "prayer", "caste", "dalit", "brahmin", "tribal", "reservation", "cow", "beef", "riot", "communal",
             "terror", "war", "army", "soldier", "kashmir", "pakistan", "suicide", "killed", "died", "death", "dead",
             "flood", "famine", "drought", "stampede", "collapse", "collapsed", "disaster", "epidemic", "covid", "rape")


def written_content() -> Iterator[tuple[str, str]]:
    """Yield every line of written text with a name that says where it comes from."""

    # The cards, then the lobbies, the debates, the board, and the texts of the window.
    for deck in (cards.SCANDALS, cards.HEADLINES, cards.BILLS):
        for card in deck:
            yield card.title, f"{card.title}. {card.text}"
    for lobby in LOBBIES.values():
        yield lobby.name, f"{lobby.name}. {lobby.pitch} {lobby.perk} {lobby.string}"
    for question in (*debate.QUESTIONS, *debate.LOBBY_QUESTIONS.values()):
        yield question.text, " ".join((question.text, *question.lines.values()))
    for space in SPACES:
        yield space.name, space.name
    for title, text in (*wording.HELP, *wording.SPACE_HELP.items()):
        yield title, text
    for text in (*wording.EPILOGUES, *wording.LEADERS, wording.TAGLINE, wording.DISCLAIMER):
        yield text[:20], text


class SatireTests(unittest.TestCase):
    """The ground rules, applied to every line of text."""

    def words(self, text: str) -> set[str]:
        """Return the words of a text in lower case."""

        return set(re.findall(r"[a-z']+", text.lower()))

    def test_no_text_names_a_party(self) -> None:
        """A card can hit any party, so none may point at one."""

        names = [party.short for party in PARTIES.values()] + [party.name for party in PARTIES.values()]
        names += [bloc.name for key, bloc in BLOCS.items() if key != "ind"]
        for where, text in written_content():
            for name in names:
                with self.subTest(where=where, name=name):
                    self.assertIsNone(re.search(rf"\b{re.escape(name)}\b", text))

    def test_no_text_names_a_politician(self) -> None:
        """Everybody in the game is invented."""

        for where, text in written_content():
            with self.subTest(where=where):
                self.assertFalse(self.words(text) & set(POLITICIANS))

    def test_no_text_touches_religion_caste_or_tragedy(self) -> None:
        """There is plenty to laugh at without them."""

        for where, text in written_content():
            with self.subTest(where=where):
                self.assertFalse(self.words(text) & set(SENSITIVE))


class CardTests(unittest.TestCase):
    """The three decks."""

    def test_the_decks_are_big_enough_to_stay_fresh(self) -> None:
        """At least 18 scandals, 24 headlines and four bills of each kind. More are welcome."""

        self.assertGreaterEqual(len(cards.SCANDALS), 18)
        self.assertGreaterEqual(len(cards.HEADLINES), 24)
        kinds = Counter(bill.kind for bill in cards.BILLS)
        self.assertEqual(set(kinds), {"populist", "reform", "sell_off", "money"})
        self.assertGreaterEqual(min(kinds.values()), 4, kinds)

    def test_no_card_appears_twice(self) -> None:
        """Titles are unique across all three decks."""

        titles = [card.title for deck in (cards.SCANDALS, cards.HEADLINES, cards.BILLS) for card in deck]
        self.assertEqual(len(set(titles)), len(titles))

    def test_scandals_come_in_three_sizes(self) -> None:
        """Mostly small ones, and a few that hurt."""

        sizes = Counter(card.severity for card in cards.SCANDALS)
        self.assertEqual(set(sizes), {1, 2, 3})
        self.assertGreater(sizes[1], sizes[3])

    def test_bills_name_real_regions(self) -> None:
        """Populist bills please two or more regions, others upset one, and money bills are national."""

        for bill in cards.BILLS:
            with self.subTest(bill=bill.title):
                self.assertLessEqual(set(bill.regions), set(REGION_KEYS))
                expected = {"populist": bill.regions[:3], "money": ()}.get(bill.kind, bill.regions[:1])
                self.assertEqual(bill.regions, expected)
                self.assertGreaterEqual(len(bill.regions), {"populist": 2, "money": 0}.get(bill.kind, 1))

    def test_every_headline_does_something_the_engine_knows(self) -> None:
        """Each effect names a known target and a known thing, and never changes it by zero."""

        for card in cards.HEADLINES:
            with self.subTest(card=card.title):
                self.assertTrue(card.effects)
                for effect in card.effects:
                    self.assertIn(effect.who, cards.TARGETS)
                    self.assertIn(effect.what, ("support", "funds", "economy", "goodwill"))
                    self.assertNotEqual(effect.amount, 0)
                    self.assertTrue(cards.describe(effect, "BJP"))

    def test_effects_read_well(self) -> None:
        """The words under a headline say who gains or loses what. "BJP" has drawn the card here."""

        for effect, words in ((cards.Effect("government", "support", 2), "Government +2 support"),
                              (cards.Effect("you", "funds", -8), "BJP -Rs 8 cr"),
                              (cards.Effect("everyone", "economy", -1), "Economy -1"),
                              (cards.Effect("you", "goodwill", 1), "A bloc likes BJP more")):
            self.assertEqual(cards.describe(effect, "BJP"), words)


class LobbyTests(unittest.TestCase):
    """The eight lobbies."""

    def test_there_are_two_lobbies_for_each_player(self) -> None:
        """Every player is dealt two and keeps one."""

        self.assertEqual(len(LOBBIES), 8)

    def test_four_lobbies_pull_on_votes_one_for_each_kind_of_bill(self) -> None:
        """So every bill has exactly one lobby that cares."""

        kinds = [lobby.votes_on for lobby in LOBBIES.values() if lobby.votes_on]
        self.assertEqual(sorted(kinds), ["money", "populist", "reform", "sell_off"])
        self.assertEqual(wanted_vote("paperwork", "reform"), "no")
        self.assertEqual(wanted_vote("gifts", "populist"), "aye")
        self.assertIsNone(wanted_vote("gifts", "reform"))
        self.assertIsNone(wanted_vote("resort", "money"))

    def test_every_lobby_is_fully_described(self) -> None:
        """A pitch, a perk and a string, all short enough for a card."""

        for lobby in LOBBIES.values():
            with self.subTest(lobby=lobby.name):
                for text in (lobby.pitch, lobby.perk, lobby.string):
                    self.assertTrue(10 < len(text) <= 90, text)


class DebateTests(unittest.TestCase):
    """The questions."""

    def test_there_are_enough_questions(self) -> None:
        """Forty general ones, and one for each lobby."""

        self.assertGreaterEqual(len(debate.QUESTIONS), 40)
        self.assertEqual(set(debate.LOBBY_QUESTIONS), set(LOBBIES))

    def test_every_question_has_one_line_of_each_kind(self) -> None:
        """One that says nothing, one that answers and one gaffe, all different."""

        for question in (*debate.QUESTIONS, *debate.LOBBY_QUESTIONS.values()):
            with self.subTest(question=question.text):
                self.assertEqual(set(question.lines), set(debate.LINE_KINDS))
                self.assertEqual(len(set(question.lines.values())), 3)
                self.assertTrue(question.text.endswith("?"))
                self.assertLessEqual(max(len(line) for line in question.lines.values()), 90)
                self.assertLessEqual(len(question.text), 75)

    def test_no_question_is_asked_twice(self) -> None:
        """All texts are unique."""

        texts = [question.text for question in (*debate.QUESTIONS, *debate.LOBBY_QUESTIONS.values())]
        self.assertEqual(len(set(texts)), len(texts))


if __name__ == "__main__":
    unittest.main()

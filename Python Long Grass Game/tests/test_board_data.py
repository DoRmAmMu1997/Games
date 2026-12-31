"""Checks for the fixed tables: regions, parties, blocs and the 28 board spaces."""

from __future__ import annotations

import sys
import unittest
from collections import Counter
from pathlib import Path

GAME_DIR = Path(__file__).resolve().parents[1]
if str(GAME_DIR) not in sys.path:
    sys.path.insert(0, str(GAME_DIR))

from board_data import (
    BLOCS,
    CORNERS,
    MAJORITY,
    PARTIES,
    REGION_KEYS,
    REGIONS,
    SPACES,
    TOTAL_SEATS,
    region_name,
)
from settings import MAX_SUPPORT, TOTAL_PLAYERS


class RegionTests(unittest.TestCase):
    """The seven regions make up the real Lok Sabha."""

    def test_the_regions_add_up_to_the_house(self) -> None:
        """543 seats in all, so 272 is the smallest majority."""

        self.assertEqual(TOTAL_SEATS, 543)
        self.assertEqual(sum(region.seats for region in REGIONS), 543)
        self.assertEqual(MAJORITY, 272)

    def test_region_keys_are_unique_and_named(self) -> None:
        """Every key is used once and can be turned into a readable name."""

        self.assertEqual(len(set(REGION_KEYS)), 7)
        for region in REGIONS:
            self.assertEqual(region_name(region.key), region.name)
            self.assertTrue(region.states)


class PartyTests(unittest.TestCase):
    """Eight parties that differ only in where they start strong."""

    def test_there_are_enough_parties_for_every_seat(self) -> None:
        """Players choose from eight, and four of them play."""

        self.assertEqual(len(PARTIES), 8)
        self.assertGreater(len(PARTIES), TOTAL_PLAYERS)

    def test_every_party_starts_with_the_same_total_strength(self) -> None:
        """Support weighted by each region's seats is within 1% for all parties: nobody is favoured."""

        totals = {
            key: sum(party.support[region.key] * region.seats for region in REGIONS)
            for key, party in PARTIES.items()
        }
        average = sum(totals.values()) / len(totals)
        for key, total in totals.items():
            with self.subTest(party=key):
                self.assertAlmostEqual(total / average, 1.0, delta=0.01)

    def test_support_is_given_for_every_region_and_in_range(self) -> None:
        """Each party has a value from 0 to the maximum in all seven regions."""

        for key, party in PARTIES.items():
            with self.subTest(party=key):
                self.assertEqual(set(party.support), set(REGION_KEYS))
                for value in party.support.values():
                    self.assertTrue(0 <= value <= MAX_SUPPORT)

    def test_party_labels_and_colours_are_distinct(self) -> None:
        """Two parties never share an abbreviation or a colour."""

        self.assertEqual(len({party.short for party in PARTIES.values()}), len(PARTIES))
        self.assertEqual(len({party.color for party in PARTIES.values()}), len(PARTIES))


class BlocTests(unittest.TestCase):
    """The regional blocs that sell their support."""

    def test_every_region_elects_somebody_besides_the_players(self) -> None:
        """A bloc runs everywhere, so a region where no player has support still fills its seats."""

        for region in REGION_KEYS:
            with self.subTest(region=region):
                self.assertGreater(sum(bloc.strength.get(region, 0) for bloc in BLOCS.values()), 0)

    def test_blocs_only_name_real_regions_and_no_playable_party(self) -> None:
        """A bloc's strength table uses known regions, and a bloc is never also a player's party."""

        for key, bloc in BLOCS.items():
            with self.subTest(bloc=key):
                self.assertLessEqual(set(bloc.strength), set(REGION_KEYS))
                self.assertNotIn(key, PARTIES)


class SpaceTests(unittest.TestCase):
    """The board: 28 spaces, seven to a side."""

    def test_the_board_has_the_planned_mix_of_spaces(self) -> None:
        """Seven rallies, four headlines, three each of the busy spaces, one resort and four corners."""

        self.assertEqual(
            Counter(space.kind for space in SPACES),
            Counter(rally=7, headline=4, scandal=3, debate=3, lobby=3, session=3, resort=1,
                    parliament=1, inquiry=1, long_grass=1, commission=1),
        )
        self.assertEqual([space.position for space in SPACES], list(range(28)))

    def test_the_corners_are_the_four_special_spaces(self) -> None:
        """Parliament, the Inquiry Committee, the Long Grass and the Election Commission."""

        self.assertEqual(CORNERS, (0, 7, 14, 21))
        self.assertEqual([SPACES[corner].kind for corner in CORNERS],
                         ["parliament", "inquiry", "long_grass", "commission"])

    def test_each_region_has_exactly_one_rally(self) -> None:
        """Only rally spaces name a region, and every region has its own."""

        self.assertEqual(Counter(space.region for space in SPACES if space.region), Counter(REGION_KEYS))
        for space in SPACES:
            self.assertEqual(space.region is not None, space.kind == "rally")

    def test_no_two_neighbours_are_the_same_kind(self) -> None:
        """The two dice always offer a real choice next door."""

        for space in SPACES:
            follower = SPACES[(space.position + 1) % len(SPACES)]
            with self.subTest(position=space.position):
                self.assertNotEqual(space.kind, follower.kind)


if __name__ == "__main__":
    unittest.main()
